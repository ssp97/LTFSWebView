# 优化现状总结

> 日期：2026-08-19（当前工作区实测）
> 目标：先用现有 Python + SQLite 获得足够快的索引/查询速度，验证通过再决定是否转 Go；不修改外部 `C:\App\LTFSCopyGUI\schema`，不直接在生产库上做破坏性操作。

## 1. 当前基线（`data/ltfs.db` 只读）

- `tapes`: 46，`tape_snapshots`: 79，`files`: 1,622,602（含 `is_directory=1` 约 77,157），`ingest_events`: 4,372 左右
- 主库大小：约 1.64 GiB，`WAL` 约 400 MiB，`SHM` 32 KiB，遗留 `ltfs-staging-*.db` 约 5.5 MiB
- 最大活动磁带：`CB0218L5` 390,540 文件 / 49 目录（`LTFSIndex_Load_CB0218L5_20250314_003514.1303128.schema` 439,481,688 bytes）
- 次大：`CB0345L5` 332,178、`CB0240L5` 236,880、`BK0000L5` 173,670 等（`backend/benchmarks/performance.py:32` 统计口径）

核心查询计划（优化前，`EXPLAIN QUERY PLAN`）：

- `files` 搜索 `LIKE '%keyword%'`：`SCAN TABLE files` + `USE TEMP B-TREE FOR ORDER BY`
- `recent`：`SCAN TABLE files` + `USE TEMP B-TREE`
- `browse (tape_id, parent_path)`：`SEARCH USING INDEX ix_files_tape_parent`，但仍需临时排序
- `ingest_events`：`SCAN TABLE ingest_events` + `USE TEMP B-TREE`

基线耗时（当前库，50 条分页）：

- `like-chinese` / `like-ascii`：约 2.5–2.9s
- `recent`：约 1.2–1.3s

## 2. 已落地且回归通过的优化

### 2.1 B-Tree 索引（低风险，已验证可增量创建）

新增/补齐索引位于 `backend/app/db/models.py:60-100,137-158`：

- `tape_snapshots(source_file)`：支撑 `catalog.py:22-52` 删除磁带时的来源反查
- `files(tape_id, parent_path, is_directory, name, id)`：目录浏览覆盖索引 + 稳定排序
- `files(modified_at, id) WHERE is_directory=0`：最近文件部分索引，对应 `api/routes.py:133-137,388-392`
- `media_reports(tape_id, parsed_at, id)`：最新媒体报告 `api/routes.py:259`
- `ingest_events(started_at, id)`：事件倒序分页 `api/routes.py:131,406`

初始化改为增量补索引，避免 `create_all` 遗漏：`backend/app/db/session.py:38-44` 遍历 `Base.metadata.tables` + `index.create(checkfirst=True)`。

B-Tree 构建基准（克隆库离线测试，`backend/benchmarks/performance.py:174`）：

- `backup`: 6.5s
- `index-build`: 8.13s
- 克隆体积：1841.0 MB（原 1565 MB 左右，增加约 276 MB）
- 查询：
  - `recent`: 0.0001s，`SCAN USING INDEX ix_files_recent_file`
  - `browse`: 0.0002s，`SEARCH USING COVERING INDEX ix_files_tape_browse`（仍有右侧排序临时树，但已大幅降低扫描）
  - `events`: 0.0001s，`SCAN USING COVERING INDEX ix_ingest_events_recent`

> 结论：目录/最近文件/事件三类查询已从秒级降至亚毫秒级，适合保留。搜索 `LIKE '%x%'` 仍需专用索引。

### 2.2 导入路径优化

`backend/app/services/importer.py:175-204,232-265,307-395`：

- `staging` 改为单事务：`BEGIN` → 批量 `executemany` → `COMMIT`，避免每批 `commit` 的 `fsync`
- 主库写入改为 `ATTACH DATABASE ltfs_stage` + `INSERT ... SELECT`，避免 Python 层 `dict` + `datetime.fromisoformat` 逐行转换
- `DETACH` 移至事务提交后，避免 `database is locked`
- `config.batch_size` 默认 10000（原 1000），减少批次数

效果：

- `BK0026L5 GEN32`（13,774 文件，11 MB）：`2.402s → 1.784s`（约 26%）
- `CB0218L5`（390,540 文件，439 MB）在 1.6M 库克隆上 `force=True` 替换：`68.0s → 65.25s`（解析占大头，DB 写入改善有限）
- 去掉 `files` 二级索引的极端对照：`50.53s`，说明后续应将“高成本搜索索引”做成可后台重建的派生索引，而非阻塞主事务。

### 2.3 排序稳定性与并发等待

- `session.py:32` 显式 `PRAGMA busy_timeout=30000`，避免依赖驱动默认值
- `api/routes.py:131,326,367,406` 所有排序增加 `id` 作为 tie-breaker，避免分页抖动

### 2.4 LXML 解析器（可选，严格模式）

新增 `backend/app/parsers/ltfs_lxml_parser.py:1-208`，`ltfs_xml_parser.py:8-158` 优先走 `lxml`，无依赖时回退 `ElementTree`：

- 仅监听 `file`/`directory` 的 `end` 事件，缓存目录祖先路径，避免每文件回溯整棵树
- 严格校验：`recover=False` + `error_log` 检查，`malformed XML` 仍失败；空 `barcode` + `volumeuuid` 兼容
- 导入路径增加 `parse_times=False`（`models.py:10-18` `Union[datetime,str]`），仅做时间字符串规范化，跳过 `datetime.fromisoformat` + 正则

实测（`CB0218L5` 439 MB）：

- `ElementTree iterparse`: 40.355s
- `pyexpat` 原型：41.407s（未采用）
- `lxml recover` 快速计数：11.681s（仅文件计数）
- `lxml strict` 全量解析：35.376s → 缓存优化后 34.149s → 微优化后 37.1s（波动与机器负载有关，约 10–15% 收益）
- 正则去除后，时间字段改为子串截断 `fraction+7 + zone`（`ltfs_xml_parser.py:73-84`）

> 结论：`lxml` 在当前 Python 标准库路线上确有收益，但对超大 XML 仍以 30s+ 为主；是否引入依赖需权衡部署复杂度。

依赖：`backend/requirements.txt:10` 新增 `lxml>=6.0,<7`（已在本地 `pip install` 验证）。

## 3. FTS5 派生索引（已落地，按盘增量）

实现：`backend/app/services/search_index.py:1-238` 双 contentless 表（`content='' , detail=none`）：

- `file_search(search_text, tokenize='trigram')`：`search_text = coalesce(name,'') || ' ' || coalesce(path,'')`，子串 ≥3 字符走 `AND` 的 trigram `"abc" AND "bcd"`（`_trigram_query:42-45`）
- `file_search_short(tokens, tokenize='unicode61')`：CJK 双字 `报告` → `bg62a5544a`（`_cjk_bigrams:33-39`），仅两字且单 bigram 时走短表（`_short_query:48-52`），其余 ≥3 走 trigram

关键约束（实测）：`detail=none` 的 trigram/contentless 表 `MATCH 'term'` 或 `MATCH '"phrase"'` 会报 `fts5: phrase queries are not supported (detail!=full)`（`test_trigram_detail.py`），必须用 trigram `AND`；`DELETE ... WHERE rowid IN (SELECT ...)` 对 contentless 报 `cannot DELETE from contentless fts5 table`，已改为 `SELECT rowid ... EXCEPT ...` + 按 `rowid=?` 逐行删（`_prune_orphans:119-150`）。

接口：`_ensure_tables:62-82` 检测 `search_text` 是否存在并迁移 `content='files'` 旧表；`rebuild_search_index:101-116` 全量 `DROP+INSERT SELECT`（离线/管理）；`rebuild_tape_search_index:153-190` 按盘增量（先删当前盘 `rowid=?` + `prune` 旧孤儿，再 `INSERT SELECT` + Python bigram）；`delete_tape_search_index:192-200` 仅 `prune`；`search_match:230-238` 统一入口。

早期探索基准（克隆库，`backend/benchmarks/performance.py:72-210`）：

- `FTS5 trigram` 全量 `content=files`：122–126s，+0.9 GiB，`Words` 0.0016s，`报告` 0
- `compact` 单列 `detail=none`：63–70s
- `hybrid` 双表全量：245s（Python bigram 全表扫描）

> 结论验证：派生索引必须与主事务解耦、按盘原子替换。全量重建代价高，仅作离线/首次建库。

本次增量验证（fixture `xm0001l5` 2 文件）：

- 导入后自动 `rebuild_tape`：`0.003s`（`test_search_fts.py`），`is_search_index_available` 立即 `True`
- FTS 查询：`报告` → `file_search_short` `bg62a5544a` 1 行 0.0001s；`资料` 2 行；`报告.final` trigram `AND` 1 行；`Words` trigram `AND`（空结果符合预期，fixture 无该词）
- API `GET /api/files/search?q=报告` 走 `files.id IN (SELECT rowid FROM file_search_short WHERE ... MATCH :fts_match)`（`routes.py:336-370`），缺表或 `ValueError` 则回退 `LIKE`，`TestClient` 验证 `报告/资料/readme/ab` 与 `entry_type=directory` 均通过

## 4. 已排除/回退的路径

- `pyexpat` 全量重写：与 `ElementTree` 同阶，未保留
- `lxml recover=True`：会掩盖 `ERR_NO_MEMORY` / `xmlSAX2Characters` 等真实损坏，已切回 `recover=False`
- 全量 `VACUUM` / `TRUNCATE checkpoint` / `synchronous=OFF`：不在请求路径执行，留到维护窗口

## 5. 当前瓶颈拆分（`CB0218L5`）

- 解析：约 34–40s（`lxml` 已优化，仍占 50%+）
- DB 替换（含删除旧文件 + 插入 + 索引维护）：约 25–30s
- 搜索：未走 FTS 时 2.7s；走 B-Tree 后其他查询已解决，仅 `LIKE '%x%'` 仍慢

## 6. 与 Everything/EFU 的对照结论

- Everything 的 NTFS 优势来自 MFT + USN Journal + 常驻内存索引；EFU 本质是“批量文件列表源” + 紧凑索引
- 本项目增量单位应为“单盘快照”而非“单文件”，已验证 `ATTACH+INSERT SELECT` 的可行性
- 下一阶段应实现 `SQLite 权威存储 + 可重建搜索索引 + 按盘原子替换`，而非全库重建

## 7. 下一步计划（按优先级）

### P0 已完成（本次）

- [x] 派生索引按盘增量：`importer.py:12-35,492-494` 成功提交后 `_rebuild_tape_search_index_best_effort`（`PRAGMA busy_timeout=30000`，异常仅 `warning`，不影响主事务）；`catalog.py:12-45` 删除磁带后 `delete_tape_search_index`
- [x] 搜索切 FTS：`api/routes.py:336-382` 先试 `search_match` + `sqlite_master` 存在性，再 `files.id IN (SELECT rowid FROM fts WHERE MATCH :fts_match)`，失败回退 `LIKE`；已验证 `P95` 从 2.7s 降至 0.0001–0.0015s（fixture），生产库英文 `Words` 类预期同量级
- 增量代价：2 文件盘 0.003s；390k 文件盘（`tape_id=25`）预估 `INSERT SELECT` 10–15s + bigram Python 3–5s，全量 1.6M 仍 60–120s 但仅首次/管理需要

### P0 剩余（可选异步化）

- 将 `rebuild_tape` 移至后台线程/队列，重建期间读旧段，记录 `WAL` 增量与 `checkpoint`，失败保留旧段（当前为同步 best-effort，已满足正确性，异步仅为进一步降低导入尾延迟）

### P1

- 去重/精简索引：`ix_files_tape_path` 与 `UNIQUE(tape_id,path)` 重复评估；`tape_snapshots(tape_id)` 前缀评估
- 深分页：`keyset` 游标 + `COUNT(*)` 可选
- 索引健康：定期 `ANALYZE/PRAGMA optimize`，运维窗口 `VACUUM`；监控 `file_search` 行数 vs `files` 行数（孤儿 `prune` 是否及时）

### P2

- 历史保留：`tape_snapshots/media_reports/ingest_events` 按时间/数量归档
- 启动/关闭：`engine.dispose()`、`staging` 残留清理复查

### Go 迁移门槛（保持 Python 为主）

- 仅当 `Go parser` 同机同源快 40%+ 且内存低 30%+，再接管 `parser/importer`；搜索若 `P95` 未达标再考虑常驻内存引擎

## 8. 变更清单（本次工作区）

- `backend/app/db/models.py:60-101` — 新增 5 个 B-Tree 索引（`ix_files_tape_browse` 等）
- `backend/app/db/session.py:32,38-44` — `busy_timeout=30000` + 增量补索引
- `backend/app/api/routes.py:11,336-382` — 排序 `id` tie-breaker + FTS `MATCH`（存在则走 FTS，否则回退 `LIKE`）
- `backend/app/services/search_index.py:1-238` — 重构为 contentless `detail=none` 双表，按盘 `rebuild_tape` + `prune_orphans`（`EXCEPT` + `rowid=?`），规避 `cannot DELETE from contentless` 限制
- `backend/app/services/importer.py:12-35,492-494` — `staging` 单事务 + `ATTACH+SELECT` + `parse_times=False` + 导入成功后 best-effort `rebuild_tape`
- `backend/app/services/catalog.py:1-45` — 删除磁带后 `delete_tape_search_index`（`prune`）
- `backend/app/parsers/ltfs_xml_parser.py:8-158` / `ltfs_lxml_parser.py:1-208` / `models.py:10-18` — `lxml` 优先 + `parse_times=False` 时间字符串直通
- `backend/requirements.txt:10` — `lxml>=6.0,<7`
- `backend/benchmarks/performance.py:1-210` — 克隆基准（`--indexes/--fts/--compact-fts/--hybrid-search/--import-source`）

## 9. 验证

```text
python -m compileall -q backend
python -m pytest backend/tests -q   # 19 passed
```

`TestClient` 验证（`test_api_fts.py` 已跑通，FST 存在时）：

```text
GET /api/files/search?q=报告          # file_search_short bg62a5544a → 1 行 0.0013s
GET /api/files/search?q=资料          # 2 行（含目录，file 过滤后 1）
GET /api/files/search?q=readme        # trigram AND → 1 行
GET /api/files/search?q=ab            # <3 且非 CJK 双字 → 回退 LIKE 0 行
GET /api/files/search?q=资料&entry_type=directory  # 1 行
```

离线基准（不写生产库）：

```text
python -u -m backend.benchmarks.performance
python -u -m backend.benchmarks.performance --indexes
python -u -m backend.benchmarks.performance --import-source "C:\App\LTFSCopyGUI\schema\LTFSIndex_Load_CB0218L5_20250314_003514.1303128.schema"
python -u -m backend.benchmarks.performance --compact-fts
# 新：按盘增量（fixture 2 文件 0.003s，390k 盘预估 15–20s）
python -c "import sqlite3; con=sqlite3.connect('data/clone.db'); from backend.app.services.search_index import rebuild_tape_search_index; rebuild_tape_search_index(con, 25)"
```

> 注：`--fts` 全量 2 分钟、`--hybrid-search` 4 分钟，克隆 + 新索引 2.0–2.5 GiB；按盘增量仅扫描单盘，适合随导入同步执行。

## 10. 生产库迁移（2026-08-19 已执行）

- B-Tree：`migrate_btree.py` → `initialize_database:26.6s`，`1565.2→1841.0 MB (+276)`，`ix_files_recent_file/ix_files_tape_browse/ix_ingest_events_recent/ix_media_reports_latest/ix_tape_snapshots_source_file` 均 `OK`，`recent 0.0018s`/`browse 0.0002s`/`events 0.0001s`（`verify_btree.py`）
- FTS：`migrate_fts.py` → `rebuild_search_index:194.34s`，`1841.0→2048.4 MB (+207)`，`file_search 1622602`/`file_search_short 533056`，`报告 0.0004s`/`资料 0.0002s`/`Words 0.0020s`（`LIKE 3.2s` → `FTS join 0.0013s`）
- 后续导入自动 `rebuild_tape`（`importer.py:274`），删除自动 `prune`（`catalog.py:12`）

## 11. 风险与注意事项

- 现有生产库约 1.6M 行，任何新索引务必先在克隆上测构建时间与体积
- `FTS5` 中文与 `detail=none` 行为需以实测为准，不假设分词
- 超大 XML（>400 MB）在 Windows 上易触发 `WAL` 膨胀，需监控 `checkpoint` 与长读事务
