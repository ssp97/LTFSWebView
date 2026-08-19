<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import { formatDate, formatNumber } from '../api/format'
import type { IngestEvent, IngestState, Page } from '../types'

const state = ref<IngestState | null>(null)
const events = ref<Page<IngestEvent> | null>(null)
const error = ref<string | null>(null)
const starting = ref(false)
let pollTimer: number | undefined

async function load() {
  try {
    const [nextState, nextEvents] = await Promise.all([getJson<IngestState>('/api/ingest/state'), getJson<Page<IngestEvent>>('/api/ingest?page_size=50')])
    state.value = nextState
    events.value = nextEvents
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Could not load ingest state'
  }
}

async function scan() {
  starting.value = true
  try { state.value = await sendJson<IngestState>('/api/ingest/scan', 'POST') } catch (cause) { error.value = cause instanceof Error ? cause.message : 'Could not start scan' } finally { starting.value = false; await load() }
}

onMounted(() => { load(); pollTimer = window.setInterval(load, 2500) })
onUnmounted(() => { if (pollTimer) window.clearInterval(pollTimer) })
</script>

<template>
  <section class="page"><div class="page-header"><div><p class="eyebrow">Operations / ingestion</p><h2>Ingest activity</h2><p>Source changes are debounced and imported through one database writer.</p></div><button class="button button-primary" :disabled="starting || state?.status === 'running'" @click="scan">{{ state?.status === 'running' ? 'Scan running' : starting ? 'Starting...' : 'Scan source' }}</button></div>
    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <div class="metric-grid metric-grid-wide"><article class="metric-card"><span>Status</span><strong>{{ state?.status || 'idle' }}</strong><small>{{ state?.current_file || 'No active source' }}</small></article><article class="metric-card"><span>Discovered</span><strong>{{ formatNumber(state?.discovered) }}</strong><small>{{ formatNumber(state?.processed) }} processed</small></article><article class="metric-card"><span>Successful</span><strong>{{ formatNumber(state?.succeeded) }}</strong><small>{{ formatNumber(state?.skipped) }} skipped</small></article><article class="metric-card"><span>Failed</span><strong>{{ formatNumber(state?.failed) }}</strong><small>{{ state?.last_error || 'No recent errors' }}</small></article></div>
    <article class="panel"><div class="panel-heading"><h3>Import events</h3><span class="muted">{{ events ? formatNumber(events.total) : '--' }} total</span></div><div v-if="events?.items.length" class="table-wrap"><table><thead><tr><th>Status</th><th>Source</th><th>Items</th><th>Duration</th><th>Started</th><th>Error</th></tr></thead><tbody><tr v-for="event in events.items" :key="event.id"><td><span :class="['badge', event.status === 'failed' ? 'badge-red' : event.status === 'success' ? 'badge-green' : 'badge-neutral']">{{ event.status }}</span></td><td class="truncate mono">{{ event.source_file }}</td><td>{{ formatNumber(event.items_added) }}</td><td>{{ event.duration_ms ?? '--' }} ms</td><td>{{ formatDate(event.started_at) }}</td><td class="muted truncate">{{ event.error_message || '--' }}</td></tr></tbody></table></div><div v-else class="empty-state">No import events yet.</div></article>
  </section>
</template>
