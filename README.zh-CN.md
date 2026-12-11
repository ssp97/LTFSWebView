<div align="center">

# LTFS WebView

**面向 LTFSCopyGUI 的离线磁带索引检索与局域网 Web 管理服务**

无需挂载实体磁带，即可在浏览器中毫秒级搜索数百万归档文件、浏览目录树、查看 LTO 容量与导入状态。

[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Vue 3](https://img.shields.io/badge/Vue-3.5-4FC08D?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![SQLite](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/fts5.html)
[![Platform](https://img.shields.io/badge/Platform-Windows%20LAN-0078D6?logo=windows&logoColor=white)](#快速开始)

[English](README.md) | **简体中文**

[核心特性](#核心特性) · [界面预览](#界面预览) · [快速开始](#快速开始) · [搜索语法](#搜索语法) · [架构与性能](#架构与性能) · [打包发布](#打包为-windows-可执行文件)

<br />

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/dashboard-dark.png" />
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/dashboard-light.png" />
  <img src="docs/screenshots/dashboard-light.png" alt="LTFS WebView 仪表盘" width="92%" />
</picture>

</div>

---

## 项目简介

**LTFS WebView** 是一个轻量级 Windows 局域网 Web 服务，专门用于解析并索引 **LTFSCopyGUI** 生成的 LTFS XML 快照（`.schema`）与介质报告（`.cm`）。

它将分散在磁带库中的海量离线目录汇总为单一 SQLite 数据库，提供类 Everything 的即时搜索、目录浏览、容量统计与变更监控，同时严格保持**只读安全边界**——绝不修改 `LTFSCopyGUI` 源目录，也不涉及磁带读写或驱动器控制。

---

## 核心特性

- **流式大文件解析**：采用 `lxml` / `iterparse` 流式解析 LTFS 2.4.0 XML 索引与 `.cm` 介质报告，实测稳定处理 400MB+ 单文件快照，完整保留 Unicode / 中文超长嵌套路径。
- **毫秒级全文搜索**：内置 SQLite FTS5 双派生索引（Trigram 子串匹配 + CJK Bigram 中文双字检索），160 万+ 文件规模下搜索延迟低至毫秒级，并支持类 Everything 搜索语法与关键词高亮。
- **自动监听与原子快照**：内置 `watchdog` 目录防抖监听、周期扫描及网页端 `.schema` 手动上传；单事务原子替换快照，解析失败自动保留上一有效版本，防止索引损坏。
- **多源容量与 LTO 代数估算**：按 `介质报告 (.cm) > 用户自定义 > Schema 推导 > 文件求和 > LTO 1–10 代容量估算` 优先级自动展示已用与可用空间。
- **现代交互界面**：基于 Vue 3 + TypeScript 构建，支持**浅色 / 暗色主题**、**简体中文 / English 双语切换**，支持自定义磁带别名、LTO 代数与备注（重新导入快照时自动保留）。
- **单进程单端口部署**：FastAPI 同时托管 `/api/*` 与构建后的前端静态资源，仅依赖单一 SQLite 文件（默认端口 `27888`），支持打包为绿色单文件 `LTFSWebView.exe`。

---

## 界面预览

### 仪表盘（浅色 / 暗色主题）

| 浅色模式 | 暗色模式 |
| :---: | :---: |
| ![Dashboard Light](docs/screenshots/dashboard-light.png) | ![Dashboard Dark](docs/screenshots/dashboard-dark.png) |

### 全文搜索（类 Everything 体验与高亮）

![File Search](docs/screenshots/search.png)

### 磁带目录与详情浏览

| 磁带目录与容量概览 | 磁带详情与离线目录树 |
| :---: | :---: |
| ![Tape Catalog](docs/screenshots/tapes.png) | ![Tape Detail](docs/screenshots/tape-detail.png) |

---

## 快速开始

### 方式一：直接运行便携版 EXE（推荐）

从构建产物或 Release 获取 `LTFSWebView.exe` 后直接运行，目标机无需安装 Python 或 Node.js：

```powershell
.\LTFSWebView.exe
```

启动后访问：
- 本机：`http://localhost:27888`
- 局域网：`http://<本机局域网IP>:27888`
- 健康检查：`http://localhost:27888/api/health`

运行目录将自动生成并维护：
- `config.yaml`（配置文件，若缺失则使用内置默认配置）
- `data/ltfs.db`（SQLite 索引数据库）
- `logs/app.log`（运行日志）

### 方式二：从源码运行

**环境要求**：Python 3.12+、Node.js LTS（仅构建/开发前端时需要）

```powershell
# 1. 克隆仓库
git clone https://github.com/ssp97/LTFSWebView.git
cd LTFSWebView

# 2. 安装后端依赖
pip install -r backend/requirements.txt

# 3. 构建前端静态资源（生成 frontend/dist，由 FastAPI 自动托管）
cd frontend
npm install
npm run build
cd ..

# 4. 启动服务（默认监听 0.0.0.0:27888）
python backend/run.py
```

如需前后端分离热更新开发：

```powershell
# 终端 1：启动后端 API
python backend/run.py

# 终端 2：启动 Vite 开发服务器（自动代理 /api -> localhost:27888）
cd frontend
npm run dev
```

### 运行测试

```powershell
python -m pytest backend/tests -q
```

---

## 搜索语法

文件搜索页支持实时防抖查询、按磁带/类型/扩展名筛选，以及类 **Everything** 的自由查询语法：

| 语法示例 | 说明 |
| :--- | :--- |
| `4K ProRes` | 多关键词空格分隔（AND 匹配文件名与完整路径） |
| `"2025 纪录片"` | 引号包裹，保持短语连续匹配 |
| `ext:mp4;mov;mkv` | 按扩展名筛选，支持 `;` `,` `\|` 分隔多个后缀 |
| `path:2025_纪录片` | 按目录路径前缀筛选（同义前缀：`parent:` `infolder:` `p:`） |
| `Deliverables_Master/` | 以 `/` 或 `\` 结尾，直接按目录前缀过滤 |
| `4K ext:mp4 path:2025` | 支持任意组合上述条件 |

---

## 配置说明

服务默认读取根目录（或 EXE 同级目录）下的 `config.yaml`，大部分运行参数也可在 Web 界面 **设置（Settings）** 页面实时修改并持久化：

```yaml
source:
  path: 'C:\App\LTFSCopyGUI\schema'   # LTFSCopyGUI 快照目录（只读扫描）

database:
  path: data/ltfs.db

service:
  host: 0.0.0.0
  port: 27888

logging:
  path: logs/app.log
  level: INFO

search:
  slow_log_threshold_ms: 800           # 慢查询告警阈值（毫秒）

scan:
  batch_size: 1000
  stability_checks: 2                  # 文件写入稳定性检查次数
  stability_delay_seconds: 1.0
  startup_scan: false

watch:
  enabled: true                        # 自动监听源目录新增/更新的 .schema 文件
  debounce_seconds: 2.0
  periodic_scan_seconds: 300.0
```

---

## 打包为 Windows 可执行文件

项目内置 PyInstaller 配置，可将后端与 `frontend/dist` 打包为单一便携 EXE（约 30–60 MB）：

```powershell
# 方式 A：使用辅助脚本（自动检查并构建前端，随后打包）
python build_exe.py
# 强制重新构建前端后再打包：
python build_exe.py --frontend

# 方式 B：一键批处理
.\build.bat

# 方式 C：手动分步打包
cd frontend && npm run build && cd ..
python -m PyInstaller --noconfirm --clean LTFSWebView.spec
```

构建产物输出至 `dist/LTFSWebView.exe`。如需目录分发版（`onedir`），可参考 `python build_exe.py --onedir` 与 `LTFSWebView.spec`。

---

## 架构与性能

### 数据流架构

```mermaid
flowchart LR
    A[".schema / .cm 源目录<br/>(只读)"] --> B["Watcher / Scanner<br/>防抖去重队列"]
    B --> C["Streaming Parser<br/>lxml / iterparse"]
    C --> D["Staging + 单事务替换<br/>SQLite WAL"]
    D --> E["B-Tree 覆盖索引<br/>+ FTS5 双表索引"]
    E --> F["FastAPI REST API<br/>:27888"]
    F --> G["Vue 3 + TypeScript<br/>Web UI"]
```

### 实测性能指标

基于真实归档库实测（167 份 `.schema`、总计 ~4.49 GB、单文件最大 439 MB、索引规模 **1,622,602 条文件记录**）：

| 操作场景 | 实测耗时 | 技术实现 |
| :--- | :--- | :--- |
| 全文关键词搜索 | **~1.3 ms**（原 `LIKE` 3.2 s） | FTS5 `trigram` + CJK `bigram` 双派生表，缺失时自动回退 `LIKE` |
| 磁带目录浏览 | **~0.2 ms** | 覆盖 B-Tree 索引 `ix_files_tape_browse` |
| 最近文件列表 | **~1.8 ms** | 部分索引 `ix_files_recent_file` |
| 导入记录查询 | **~0.1 ms** | 索引 `ix_ingest_events_recent` |
| 单盘中等快照导入（13,774 文件） | **~1.8 s** | 流式解析 + Staging `ATTACH` 批量导入 + 增量 FTS 更新 |

> [!NOTE]
> **安全边界说明**：本服务定位为局域网只读索引与目录管理工具，不包含用户认证、磁带写入/恢复、LTFS 挂载、驱动器控制或远程操控 LTFSCopyGUI 等功能，请仅在受信任的本地或局域网环境中运行。

---

## API 概览

<details>
<summary>点击展开完整 REST API 列表（均支持 SQL 分页，默认 50 / 最大 200 条）</summary>

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/health` | 服务与数据库健康检查 |
| `GET` | `/api/status` | 源目录状态、磁带/文件统计及 LTFSCopyGUI 进程状态 |
| `GET` | `/api/dashboard` | 仪表盘聚合数据（总容量、磁带概览、最近导入与文件） |
| `GET` | `/api/tapes` | 分页获取磁带列表（支持关键词过滤） |
| `POST` | `/api/tapes/import` | 通过浏览器上传导入 `.schema` 文件 |
| `GET` | `/api/tapes/{id}` | 获取磁带详情、当前快照与介质报告信息 |
| `PUT` | `/api/tapes/{id}` | 更新磁带自定义名称、LTO 代数、容量与备注 |
| `DELETE` | `/api/tapes/{id}` | 删除磁带及其关联索引数据 |
| `GET` | `/api/tapes/{id}/files` | 按父目录浏览指定磁带下的文件与子目录 |
| `GET` | `/api/files/search` | 全文检索（支持类 Everything 语法与多维筛选） |
| `GET` | `/api/files/recent` | 获取最近修改的文件列表 |
| `GET` | `/api/ingest` | 分页查询导入历史事件 |
| `GET` | `/api/ingest/state` | 查询当前后台扫描/导入任务实时进度 |
| `POST` | `/api/ingest/scan` | 触发非阻塞源目录扫描 |
| `POST` | `/api/ingest/clear-schemas` | 清理已导入的源快照文件（按需显式调用） |
| `GET` / `PUT` | `/api/settings` | 读取或更新运行时配置 |

</details>

---

## 相关项目

- [LTFSCopyGUI](https://github.com/LCG-Dev-Group/LTFSCopyGUI) — Windows 平台 LTFS 磁带读写与快照生成工具
