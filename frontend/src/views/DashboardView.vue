<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import { formatBytes, formatDate, formatNumber } from '../api/format'
import type { DashboardData, HealthResponse, IngestState } from '../types'

const dashboard = ref<DashboardData | null>(null)
const health = ref<HealthResponse | null>(null)
const ingest = ref<IngestState | null>(null)
const error = ref<string | null>(null)
const scanning = ref(false)

async function load() {
  try {
    const [summary, service, state] = await Promise.all([
      getJson<DashboardData>('/api/dashboard'),
      getJson<HealthResponse>('/api/health'),
      getJson<IngestState>('/api/ingest/state'),
    ])
    dashboard.value = summary
    health.value = service
    ingest.value = state
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Backend unavailable'
  }
}

async function scan() {
  scanning.value = true
  try {
    ingest.value = await sendJson<IngestState>('/api/ingest/scan', 'POST')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Could not start scan'
  } finally {
    scanning.value = false
    await load()
  }
}

onMounted(load)
</script>

<template>
  <section class="page">
    <div class="page-header">
      <div>
        <p class="eyebrow">Operations / overview</p>
        <h2>Catalog overview</h2>
        <p>One searchable view across the indexed LTO snapshots.</p>
      </div>
      <button class="button button-primary" :disabled="scanning" @click="scan">
        {{ scanning ? 'Starting...' : 'Scan source' }}
      </button>
    </div>

    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <div v-if="dashboard" class="metric-grid metric-grid-wide">
      <article class="metric-card"><span>Indexed tapes</span><strong>{{ formatNumber(dashboard.tape_count) }}</strong><small>active snapshots</small></article>
      <article class="metric-card"><span>Indexed files</span><strong>{{ formatNumber(dashboard.file_count) }}</strong><small>files across all tapes</small></article>
      <article class="metric-card"><span>Used capacity</span><strong>{{ formatBytes(dashboard.total_used_bytes) }}</strong><small>from media reports where available</small></article>
      <article class="metric-card"><span>Free capacity</span><strong>{{ formatBytes(dashboard.total_free_bytes) }}</strong><small>reported tape capacity</small></article>
    </div>
    <div v-else class="panel loading-panel">Loading catalog metrics...</div>

    <div class="split-grid">
      <article class="panel">
        <div class="panel-heading"><h3>Source health</h3><span class="badge badge-green">{{ health?.status || 'checking' }}</span></div>
        <dl class="details-list">
          <div><dt>Source</dt><dd class="truncate">{{ dashboard?.source_path || '--' }}</dd></div>
          <div><dt>Service</dt><dd>{{ health?.service || '--' }} {{ health?.version || '' }}</dd></div>
          <div><dt>Database</dt><dd class="truncate">{{ health?.database || '--' }}</dd></div>
          <div><dt>LTFSCopyGUI</dt><dd>{{ dashboard?.ltfscopygui || '--' }}</dd></div>
          <div><dt>Ingest queue</dt><dd>{{ ingest?.status || 'idle' }} · {{ ingest?.processed || 0 }}/{{ ingest?.discovered || 0 }}</dd></div>
          <div><dt>Last activity</dt><dd>{{ formatDate(ingest?.finished_at) }}</dd></div>
        </dl>
      </article>
      <article class="panel">
        <div class="panel-heading"><h3>Recent import activity</h3><RouterLink class="text-link" to="/ingest">View all</RouterLink></div>
        <div v-if="dashboard?.recent_ingest.length" class="activity-list">
          <div v-for="event in dashboard.recent_ingest.slice(0, 5)" :key="event.id" class="activity-row">
            <span :class="['status-dot', event.status === 'failed' ? 'dot-red' : '']"></span>
            <div><strong>{{ event.status }}</strong><small>{{ event.source_file }} · {{ formatDate(event.started_at) }}</small></div>
          </div>
        </div>
        <p v-else class="empty-state">No imports recorded yet.</p>
      </article>
    </div>

    <article v-if="dashboard" class="panel">
      <div class="panel-heading"><h3>Tape usage</h3><RouterLink class="text-link" to="/tapes">Open catalog</RouterLink></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Barcode</th><th>LTO</th><th>Generation</th><th>Files</th><th>Used</th><th>Free</th></tr></thead>
          <tbody>
            <tr v-for="tape in dashboard.tapes.slice(0, 8)" :key="tape.id">
              <td><RouterLink class="table-link" :to="`/tapes/${tape.id}`">{{ tape.barcode || 'unlabelled' }}</RouterLink></td>
              <td>{{ tape.lto_generation ? `LTO-${tape.lto_generation}` : '--' }}</td>
              <td>GEN {{ tape.generation ?? '--' }}</td>
              <td>{{ formatNumber(tape.file_count) }}</td>
              <td>{{ formatBytes(tape.used_bytes) }}</td>
              <td>{{ formatBytes(tape.free_bytes) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="!dashboard.tapes.length" class="empty-state">No valid tape snapshots have been imported.</p>
    </article>
    <article v-if="dashboard" class="panel">
      <div class="panel-heading"><h3>Recent files</h3><RouterLink class="text-link" to="/search">Search catalog</RouterLink></div>
      <div v-if="dashboard.recent_files.length" class="table-wrap"><table><thead><tr><th>Name</th><th>Tape</th><th>Size</th><th>Modified</th></tr></thead><tbody><tr v-for="item in dashboard.recent_files.slice(0, 6)" :key="item.id"><td><strong>{{ item.name }}</strong><small class="table-subline">{{ item.path }}</small></td><td><RouterLink class="table-link" :to="`/tapes/${item.tape_id}`">{{ item.tape_barcode || `Tape ${item.tape_id}` }}</RouterLink></td><td>{{ formatBytes(item.size_bytes) }}</td><td>{{ formatDate(item.modified_at) }}</td></tr></tbody></table></div><p v-else class="empty-state">No recent files indexed.</p>
    </article>
  </section>
</template>
