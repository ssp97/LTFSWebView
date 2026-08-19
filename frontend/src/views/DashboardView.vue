<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import { formatBytes, formatDate, formatLtoGeneration, formatNumber } from '../api/format'
import type { DashboardData, HealthResponse, IngestState } from '../types'
import { translateStatus, useI18n } from '../i18n'

const { t } = useI18n()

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
    error.value = cause instanceof Error ? cause.message : t('backendUnavailable')
  }
}

async function scan() {
  scanning.value = true
  try {
    ingest.value = await sendJson<IngestState>('/api/ingest/scan', 'POST')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotStartScan')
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
        <p class="eyebrow">{{ t('operationsOverview') }}</p>
        <h2>{{ t('catalogOverview') }}</h2>
        <p>{{ t('searchableView') }}</p>
      </div>
      <button class="button button-primary" :disabled="scanning" @click="scan">
         {{ scanning ? t('starting') : t('scanSource') }}
      </button>
    </div>

    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <div v-if="dashboard" class="metric-grid metric-grid-wide">
       <article class="metric-card"><span>{{ t('indexedTapes') }}</span><strong>{{ formatNumber(dashboard.tape_count) }}</strong><small>{{ t('activeSnapshots') }}</small></article>
       <article class="metric-card"><span>{{ t('indexedFiles') }}</span><strong>{{ formatNumber(dashboard.file_count) }}</strong><small>{{ t('filesAcrossAllTapes') }}</small></article>
       <article class="metric-card"><span>{{ t('usedCapacity') }}</span><strong>{{ formatBytes(dashboard.total_used_bytes) }}</strong><small>{{ t('fromMediaReports') }}</small></article>
       <article class="metric-card"><span>{{ t('freeCapacity') }}</span><strong>{{ formatBytes(dashboard.total_free_bytes) }}</strong><small>{{ t('reportedTapeCapacity') }}</small></article>
    </div>
     <div v-else class="panel loading-panel">{{ t('loadingCatalogMetrics') }}</div>

    <div class="split-grid">
      <article class="panel">
         <div class="panel-heading"><h3>{{ t('sourceHealth') }}</h3><span class="badge badge-green">{{ health?.status ? translateStatus(health.status, t) : t('checking') }}</span></div>
        <dl class="details-list">
           <div><dt>{{ t('source') }}</dt><dd class="truncate">{{ dashboard?.source_path || '--' }}</dd></div>
           <div><dt>{{ t('service') }}</dt><dd>{{ health?.service || '--' }} {{ health?.version || '' }}</dd></div>
           <div><dt>{{ t('database') }}</dt><dd class="truncate">{{ health?.database || '--' }}</dd></div>
           <div><dt>{{ t('ltfscopygui') }}</dt><dd>{{ dashboard?.ltfscopygui || '--' }}</dd></div>
           <div><dt>{{ t('ingestQueue') }}</dt><dd>{{ translateStatus(ingest?.status, t) }} · {{ ingest?.processed || 0 }}/{{ ingest?.discovered || 0 }}</dd></div>
           <div><dt>{{ t('lastActivity') }}</dt><dd>{{ formatDate(ingest?.finished_at) }}</dd></div>
        </dl>
      </article>
      <article class="panel">
         <div class="panel-heading"><h3>{{ t('recentImportActivity') }}</h3><RouterLink class="text-link" to="/ingest">{{ t('viewAll') }}</RouterLink></div>
        <div v-if="dashboard?.recent_ingest.length" class="activity-list">
          <div v-for="event in dashboard.recent_ingest.slice(0, 5)" :key="event.id" class="activity-row">
            <span :class="['status-dot', event.status === 'failed' ? 'dot-red' : '']"></span>
             <div><strong>{{ translateStatus(event.status, t) }}</strong><small>{{ event.source_file }} · {{ formatDate(event.started_at) }}</small></div>
          </div>
        </div>
         <p v-else class="empty-state">{{ t('noImports') }}</p>
      </article>
    </div>

    <article v-if="dashboard" class="panel">
       <div class="panel-heading"><h3>{{ t('tapeUsage') }}</h3><RouterLink class="text-link" to="/tapes">{{ t('openCatalog') }}</RouterLink></div>
      <div class="table-wrap">
        <table>
            <thead><tr><th>{{ t('tapeName') }}</th><th>{{ t('lto') }}</th><th>{{ t('indexGeneration') }}</th><th>{{ t('files') }}</th><th>{{ t('used') }}</th><th>{{ t('free') }}</th></tr></thead>
          <tbody>
            <tr v-for="tape in dashboard.tapes.slice(0, 8)" :key="tape.id">
                <td><RouterLink class="table-link" :to="`/tapes/${tape.id}`">{{ tape.name || tape.barcode || t('unlabelled') }}</RouterLink><small v-if="tape.name && tape.barcode" class="table-subline mono">{{ tape.barcode }}</small></td>
              <td>{{ formatLtoGeneration(tape.lto_generation) }}</td>
              <td>GEN {{ tape.generation ?? '--' }}</td>
              <td>{{ formatNumber(tape.file_count) }}</td>
              <td>{{ formatBytes(tape.used_bytes) }}</td>
              <td>{{ formatBytes(tape.free_bytes) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
       <p v-if="!dashboard.tapes.length" class="empty-state">{{ t('noValidSnapshots') }}</p>
    </article>
    <article v-if="dashboard" class="panel">
       <div class="panel-heading"><h3>{{ t('recentFiles') }}</h3><RouterLink class="text-link" to="/search">{{ t('searchCatalog') }}</RouterLink></div>
        <div v-if="dashboard.recent_files.length" class="table-wrap"><table><thead><tr><th>{{ t('name') }}</th><th>{{ t('tape') }}</th><th>{{ t('size') }}</th><th>{{ t('modified') }}</th></tr></thead><tbody><tr v-for="item in dashboard.recent_files.slice(0, 6)" :key="item.id"><td><strong>{{ item.name }}</strong><small class="table-subline">{{ item.path }}</small></td><td><RouterLink class="table-link" :to="`/tapes/${item.tape_id}`">{{ item.tape_name || item.tape_barcode || `${t('tape')} ${item.tape_id}` }}</RouterLink><small v-if="item.tape_name && item.tape_barcode" class="table-subline mono">{{ item.tape_barcode }}</small></td><td>{{ formatBytes(item.size_bytes) }}</td><td>{{ formatDate(item.modified_at) }}</td></tr></tbody></table></div><p v-else class="empty-state">{{ t('noRecentFiles') }}</p>
    </article>
  </section>
</template>
