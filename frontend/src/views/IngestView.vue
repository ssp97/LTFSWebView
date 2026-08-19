<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import { formatDate, formatNumber } from '../api/format'
import type { IngestEvent, IngestState, Page } from '../types'
import { translateStatus, useI18n } from '../i18n'

const { t } = useI18n()

const state = ref<IngestState | null>(null)
const events = ref<Page<IngestEvent> | null>(null)
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const starting = ref(false)
const clearing = ref(false)
let pollTimer: number | undefined

async function load() {
  try {
    const [nextState, nextEvents] = await Promise.all([getJson<IngestState>('/api/ingest/state'), getJson<Page<IngestEvent>>('/api/ingest?page_size=50')])
    state.value = nextState
    events.value = nextEvents
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotLoadIngest')
  }
}

async function scan() {
  starting.value = true
  error.value = null
  notice.value = null
  try { state.value = await sendJson<IngestState>('/api/ingest/scan', 'POST') } catch (cause) { error.value = cause instanceof Error ? cause.message : t('couldNotStartScan') } finally { starting.value = false; await load() }
}

async function clearSchemas() {
  if (!window.confirm(t('confirmClearSchemas'))) return
  clearing.value = true
  error.value = null
  notice.value = null
  try {
    const result = await sendJson<{ files_deleted: number }>('/api/ingest/clear-schemas', 'POST')
    notice.value = t('schemaFilesCleared', { count: result.files_deleted })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotClearSchemas')
  } finally {
    clearing.value = false
    await load()
  }
}

onMounted(() => { load(); pollTimer = window.setInterval(load, 2500) })
onUnmounted(() => { if (pollTimer) window.clearInterval(pollTimer) })
</script>

<template>
   <section class="page"><div class="page-header"><div><p class="eyebrow">{{ t('operationsIngestion') }}</p><h2>{{ t('ingestActivity') }}</h2><p>{{ t('sourceChanges') }}</p></div><div class="ingest-actions"><button class="button button-quiet" :disabled="starting || clearing || state?.status === 'running'" @click="clearSchemas">{{ clearing ? t('clearingSchemas') : t('clearSchemas') }}</button><button class="button button-primary" :disabled="starting || clearing || state?.status === 'running'" @click="scan">{{ state?.status === 'running' ? t('scanRunning') : starting ? t('starting') : t('scanSource') }}</button></div></div>
     <p v-if="error" class="notice notice-error">{{ error }}</p><p v-if="notice" class="notice notice-success">{{ notice }}</p>
     <div class="metric-grid metric-grid-wide"><article class="metric-card"><span>{{ t('status') }}</span><strong>{{ translateStatus(state?.status || 'idle', t) }}</strong><small>{{ state?.current_file || t('noActiveSource') }}</small></article><article class="metric-card"><span>{{ t('discovered') }}</span><strong>{{ formatNumber(state?.discovered) }}</strong><small>{{ formatNumber(state?.processed) }} {{ t('processed') }}</small></article><article class="metric-card"><span>{{ t('successful') }}</span><strong>{{ formatNumber(state?.succeeded) }}</strong><small>{{ formatNumber(state?.skipped) }} {{ t('skipped') }}</small></article><article class="metric-card"><span>{{ t('failed') }}</span><strong>{{ formatNumber(state?.failed) }}</strong><small>{{ state?.last_error || t('noRecentErrors') }}</small></article></div>
     <article class="panel"><div class="panel-heading"><h3>{{ t('importEvents') }}</h3><span class="muted">{{ events ? formatNumber(events.total) : '--' }} {{ t('total') }}</span></div><div v-if="events?.items.length" class="table-wrap"><table><thead><tr><th>{{ t('status') }}</th><th>{{ t('eventSource') }}</th><th>{{ t('items') }}</th><th>{{ t('duration') }}</th><th>{{ t('started') }}</th><th>{{ t('error') }}</th></tr></thead><tbody><tr v-for="event in events.items" :key="event.id"><td><span :class="['badge', event.status === 'failed' ? 'badge-red' : event.status === 'success' ? 'badge-green' : 'badge-neutral']">{{ translateStatus(event.status, t) }}</span></td><td class="truncate mono">{{ event.source_file }}</td><td>{{ formatNumber(event.items_added) }}</td><td>{{ event.duration_ms ?? '--' }} ms</td><td>{{ formatDate(event.started_at) }}</td><td class="muted truncate">{{ event.error_message || '--' }}</td></tr></tbody></table></div><div v-else class="empty-state">{{ t('noImportEvents') }}</div></article>
  </section>
</template>
