export interface HealthResponse {
  status: string
  service: string
  version: string
  database: string
}

export interface Tape {
  id: number
  barcode: string | null
  volume_uuid: string | null
  label: string | null
  name: string | null
  notes: string | null
  generation: number | null
  capacity_bytes: number | null
  used_bytes: number | null
  free_bytes: number | null
  capacity_source: string | null
  lto_generation: number | null
  status: string
  file_count: number
  directory_count: number
  active_snapshot_id: number | null
  last_seen_at: string | null
  last_indexed_at: string | null
  report: MediaReport | null
}

export interface MediaReport {
  source_file: string
  format: string | null
  serial_number: string | null
  capacity_loss_bytes: number | null
  load_count: number | null
}

export interface FileRecord {
  id: number
  tape_id: number
  tape_barcode: string | null
  tape_name: string | null
  snapshot_id: number
  path: string
  parent_path: string
  name: string
  extension: string | null
  size_bytes: number | null
  created_at_source: string | null
  modified_at: string | null
  accessed_at: string | null
  checksum: string | null
  file_uid: number | null
  is_directory: boolean
}

export interface Page<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface DashboardData {
  source_path: string
  source_path_exists: boolean
  ltfscopygui: string
  tape_count: number
  total_capacity_bytes: number
  total_used_bytes: number
  total_free_bytes: number
  file_count: number
  tapes: Tape[]
  recent_ingest: IngestEvent[]
  recent_files: FileRecord[]
}

export interface IngestEvent {
  id: number
  source_file: string
  event_type: string
  status: string
  started_at: string | null
  finished_at: string | null
  items_added: number
  items_updated: number
  items_deleted: number
  error_message: string | null
  duration_ms: number | null
}

export interface IngestState {
  status: string
  root_path: string | null
  started_at: string | null
  finished_at: string | null
  discovered: number
  processed: number
  succeeded: number
  skipped: number
  failed: number
  current_file: string | null
  last_error: string | null
  results: Array<{ status: string; source_file: string; error_message?: string | null }>
}

export interface Settings {
  source_path: string
  source_path_exists: boolean
  batch_size: number
  stability_checks: number
  stability_delay_seconds: number
  startup_scan: boolean
  watch_enabled: boolean
  watch_debounce_seconds: number
  periodic_scan_seconds: number
}

export interface TapeDetail extends Tape {
  snapshot: {
    id: number
    source_file: string
    source_size: number
    source_mtime: number
    generation: number | null
    update_time: string | null
    partition: string | null
    start_block: number | null
    status: string
  } | null
}
