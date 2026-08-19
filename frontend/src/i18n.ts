import { computed, ref } from 'vue'

export type Locale = 'zh-CN' | 'en-US'

const storedLocale = localStorage.getItem('ltfs-locale')
const locale = ref<Locale>(storedLocale === 'en-US' || storedLocale === 'zh-CN' ? storedLocale : 'zh-CN')

const messages = {
  'zh-CN': {
    brandSubtitle: '归档索引', navLabel: '主导航', dashboard: '仪表盘', fileSearch: '文件搜索', tapeCatalog: '磁带目录', ingestActivity: '导入活动', settings: '设置', localLanService: '本地局域网服务', indexOperations: '索引管理', localIndex: '本地索引', language: '语言', chinese: '简体中文', english: 'English',
    operationsOverview: '操作 / 概览', catalogOverview: '目录概览', searchableView: '在已索引的 LTO 快照中统一搜索。', starting: '正在启动...', scanSource: '扫描源目录', indexedTapes: '已索引磁带', activeSnapshots: '个有效快照', indexedFiles: '已索引文件', filesAcrossAllTapes: '所有磁带中的文件', usedCapacity: '已用容量', fromMediaReports: '来自可用的介质报告', freeCapacity: '可用容量', reportedTapeCapacity: '报告中的磁带容量', loadingCatalogMetrics: '正在加载目录统计...', loadingSettings: '正在加载设置...', sourceHealth: '源目录状态', checking: '检查中', source: '源目录', service: '服务', database: '数据库', ltfscopygui: 'LTFSCopyGUI', ingestQueue: '导入队列', lastActivity: '最近活动', recentImportActivity: '最近导入活动', viewAll: '查看全部', noImports: '尚未记录导入任务。', tapeUsage: '磁带使用情况', openCatalog: '打开目录', barcode: '条码', lto: 'LTO', generation: '代数', files: '文件数', used: '已用', free: '可用', unlabelled: '未标记', noValidSnapshots: '尚未导入有效的磁带快照。', recentFiles: '最近文件', searchCatalog: '搜索目录', name: '名称', tape: '磁带', size: '大小', modified: '修改时间', noRecentFiles: '尚未索引最近文件。', backendUnavailable: '后端服务不可用', couldNotStartScan: '无法启动扫描',
    catalogLookup: '目录 / 查找', findWithoutMounting: '无需挂载实体磁带即可查找文件。', matches: '个匹配项', searchNamesPaths: '搜索名称或路径...', extension: '扩展名', allTapes: '所有磁带', search: '搜索', results: '结果', path: '路径', searchingIndex: '正在搜索索引...', noMatchingFiles: '没有匹配的文件，请尝试更宽泛的路径或名称。', previous: '上一页', pageOf: '第 {page} 页，共 {pages} 页', next: '下一页', searchFailed: '搜索失败', couldNotLoadTapes: '无法加载磁带列表', dirShort: '目录', fileShort: '文件',
    catalogInventory: '目录 / 清单', currentSnapshot: '每个已知磁带当前有效的快照。', filterBarcodeUuid: '筛选条码或 UUID', refresh: '刷新', tapes: '盘磁带', status: '状态', unlabelledTape: '未标记磁带', noVolumeUuid: '无卷 UUID', noTapes: '尚未索引磁带。', indexed: '索引于', couldNotLoadTape: '无法加载磁带', catalogTapeDetail: '目录 / 磁带详情', backToCatalog: '返回目录', noUpdateTime: '无更新时间', directories: '个目录', capacity: '容量', notReported: '未报告', mediaFormatUnknown: '未知介质格式', indexBrowser: '索引浏览器', root: '根目录', directChildren: '个直接子项', loadingIndex: '正在加载索引...', type: '类型', uid: 'UID', directory: '目录', file: '文件', emptyDirectory: '此目录为空。', snapshotSource: '快照来源', schemaFile: 'Schema 文件', partition: '分区', block: '块', mediaSerial: '介质序列号', loadingTapeDetail: '正在加载磁带详情...',
    operationsIngestion: '操作 / 导入', sourceChanges: '源目录变化会合并处理，并通过单一数据库写入器导入。', scanRunning: '扫描进行中', discovered: '已发现', processed: '已处理', successful: '成功', skipped: '已跳过', failed: '失败', noActiveSource: '没有活动源文件', noRecentErrors: '没有最近错误', importEvents: '导入事件', total: '共计', eventSource: '源文件', items: '项目数', duration: '耗时', started: '开始时间', error: '错误', noImportEvents: '尚无导入事件。', couldNotLoadIngest: '无法加载导入状态',
    operationsConfiguration: '操作 / 配置', changeWatcher: '无需编辑数据库或服务代码即可更改源目录监视器。', saving: '正在保存...', saveSettings: '保存设置', settingsSaved: '设置已保存，监视器配置已重新加载。', sourceSettings: '源目录设置', schemaDirectory: 'Schema 目录', directoryAvailable: '目录可用', directoryMissing: '目录不存在', batchSize: '批处理大小', stabilityChecks: '稳定性检查次数', stabilityDelay: '检查间隔', watcher: '监视器', watchSourceDirectory: '监视源目录', debounceSeconds: '防抖秒数', periodicScanSeconds: '周期扫描秒数', disableFallback: '设为 0 可禁用备用扫描。', scanStartup: '服务启动时扫描', watcherHelp: '监视器回调只负责将路径加入队列，大型 XML 解析仍在单一后台导入线程中执行。', couldNotLoadSettings: '无法加载设置', couldNotSaveSettings: '无法保存设置',
    idle: '空闲', running: '运行中', completed: '已完成', success: '成功', duplicate: '重复', stale: '过期', missing: '缺失', valid: '有效', imported: '已导入', queued: '排队中', ok: '正常', active: '活动', media_report: '介质报告', file_length_sum: '文件长度合计', unknown: '未知',
  },
  'en-US': {
    brandSubtitle: 'Archive index', navLabel: 'Main navigation', dashboard: 'Dashboard', fileSearch: 'File search', tapeCatalog: 'Tape catalog', ingestActivity: 'Ingest activity', settings: 'Settings', localLanService: 'Local LAN service', indexOperations: 'Index operations', localIndex: 'Local index', language: 'Language', chinese: '简体中文', english: 'English',
    operationsOverview: 'Operations / overview', catalogOverview: 'Catalog overview', searchableView: 'One searchable view across the indexed LTO snapshots.', starting: 'Starting...', scanSource: 'Scan source', indexedTapes: 'Indexed tapes', activeSnapshots: 'active snapshots', indexedFiles: 'Indexed files', filesAcrossAllTapes: 'files across all tapes', usedCapacity: 'Used capacity', fromMediaReports: 'from media reports where available', freeCapacity: 'Free capacity', reportedTapeCapacity: 'reported tape capacity', loadingCatalogMetrics: 'Loading catalog metrics...', loadingSettings: 'Loading settings...', sourceHealth: 'Source health', checking: 'checking', source: 'Source', service: 'Service', database: 'Database', ltfscopygui: 'LTFSCopyGUI', ingestQueue: 'Ingest queue', lastActivity: 'Last activity', recentImportActivity: 'Recent import activity', viewAll: 'View all', noImports: 'No imports recorded yet.', tapeUsage: 'Tape usage', openCatalog: 'Open catalog', barcode: 'Barcode', lto: 'LTO', generation: 'Generation', files: 'Files', used: 'Used', free: 'Free', unlabelled: 'unlabelled', noValidSnapshots: 'No valid tape snapshots have been imported.', recentFiles: 'Recent files', searchCatalog: 'Search catalog', name: 'Name', tape: 'Tape', size: 'Size', modified: 'Modified', noRecentFiles: 'No recent files indexed.', backendUnavailable: 'Backend unavailable', couldNotStartScan: 'Could not start scan',
    catalogLookup: 'Catalog / lookup', findWithoutMounting: 'Find a file without mounting the physical tape.', matches: 'matches', searchNamesPaths: 'Search names or paths...', extension: 'Extension', allTapes: 'All tapes', search: 'Search', results: 'Results', path: 'Path', searchingIndex: 'Searching the index...', noMatchingFiles: 'No matching files. Try a broader path or name.', previous: 'Previous', pageOf: 'Page {page} of {pages}', next: 'Next', searchFailed: 'Search failed', couldNotLoadTapes: 'Could not load tapes', dirShort: 'DIR', fileShort: 'FILE',
    catalogInventory: 'Catalog / inventory', currentSnapshot: 'Current valid snapshot for every known tape.', filterBarcodeUuid: 'Filter barcode or UUID', refresh: 'Refresh', tapes: 'tapes', status: 'Status', unlabelledTape: 'Unlabelled tape', noVolumeUuid: 'No volume UUID', noTapes: 'No tapes indexed yet.', indexed: 'Indexed', couldNotLoadTape: 'Could not load tape', catalogTapeDetail: 'Catalog / tape detail', backToCatalog: 'Back to catalog', noUpdateTime: 'No update time', directories: 'directories', capacity: 'Capacity', notReported: 'not reported', mediaFormatUnknown: 'Media format unknown', indexBrowser: 'Index browser', root: 'Root', directChildren: 'direct children', loadingIndex: 'Loading index...', type: 'Type', uid: 'UID', directory: 'Directory', file: 'File', emptyDirectory: 'This directory is empty.', snapshotSource: 'Snapshot source', schemaFile: 'Schema file', partition: 'Partition', block: 'block', mediaSerial: 'Media serial', loadingTapeDetail: 'Loading tape detail...',
    operationsIngestion: 'Operations / ingestion', sourceChanges: 'Source changes are debounced and imported through one database writer.', scanRunning: 'Scan running', discovered: 'Discovered', processed: 'processed', successful: 'Successful', skipped: 'skipped', failed: 'Failed', noActiveSource: 'No active source', noRecentErrors: 'No recent errors', importEvents: 'Import events', total: 'total', eventSource: 'Source', items: 'Items', duration: 'Duration', started: 'Started', error: 'Error', noImportEvents: 'No import events yet.', couldNotLoadIngest: 'Could not load ingest state',
    operationsConfiguration: 'Operations / configuration', changeWatcher: 'Change the source watcher without editing the database or service code.', saving: 'Saving...', saveSettings: 'Save settings', settingsSaved: 'Settings saved. Watcher configuration was reloaded.', sourceSettings: 'Source', schemaDirectory: 'Schema directory', directoryAvailable: 'Directory is available', directoryMissing: 'Directory does not exist', batchSize: 'Batch size', stabilityChecks: 'Stability checks', stabilityDelay: 'Delay between checks', watcher: 'Watcher', watchSourceDirectory: 'Watch source directory', debounceSeconds: 'Debounce seconds', periodicScanSeconds: 'Periodic scan seconds', disableFallback: 'Set to 0 to disable fallback scans.', scanStartup: 'Scan at service startup', watcherHelp: 'Watchdog callbacks only enqueue paths. Large XML parsing remains in the single background ingest worker.', couldNotLoadSettings: 'Could not load settings', couldNotSaveSettings: 'Could not save settings',
    idle: 'idle', running: 'running', completed: 'completed', success: 'success', duplicate: 'duplicate', stale: 'stale', missing: 'missing', valid: 'valid', imported: 'imported', queued: 'queued', ok: 'ok', active: 'active', media_report: 'media report', file_length_sum: 'file length sum', unknown: 'unknown',
  },
} as const

export type MessageKey = keyof typeof messages['zh-CN']

export function useI18n() {
  const t = (key: MessageKey, values?: Record<string, string | number>) => {
    let message = messages[locale.value][key] as string
    for (const [name, value] of Object.entries(values ?? {})) message = message.replace(`{${name}}`, String(value))
    return message
  }

  function setLocale(next: Locale) {
    locale.value = next
    localStorage.setItem('ltfs-locale', next)
    document.documentElement.lang = next
  }

  return { locale, t, setLocale, isChinese: computed(() => locale.value === 'zh-CN') }
}

export function translateStatus(status: string | null | undefined, t: ReturnType<typeof useI18n>['t']) {
  if (!status) return '--'
  const key = status as MessageKey
  return key in messages['zh-CN'] ? t(key) : status
}

document.documentElement.lang = locale.value
