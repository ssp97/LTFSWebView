<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getJson, sendJson } from '../api/client'
import { formatBytes, formatDate, formatLtoGeneration, formatNumber } from '../api/format'
import type { FileRecord, Page, TapeDetail } from '../types'
import { translateStatus, useI18n } from '../i18n'

const { t } = useI18n()

const route = useRoute()
const tape = ref<TapeDetail | null>(null)
const files = ref<Page<FileRecord> | null>(null)
const currentPath = ref('')
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const loading = ref(false)
const saving = ref(false)
const editName = ref('')
const editNotes = ref('')
const editLtoGeneration = ref<number | null>(null)
const ltoGenerationOptions = Array.from({ length: 20 }, (_, index) => index + 1)

const breadcrumbs = computed(() => currentPath.value ? currentPath.value.split('/').filter(Boolean) : [])

function pathFromRoute() {
  return typeof route.query.path === 'string' ? route.query.path : ''
}

function syncEditor(detail: TapeDetail) {
  editName.value = detail.name || ''
  editNotes.value = detail.notes || ''
  editLtoGeneration.value = detail.lto_generation
}

async function load() {
  loading.value = true
  try {
    const id = String(route.params.id)
    const path = currentPath.value ? `?path=${encodeURIComponent(currentPath.value)}&page_size=200` : '?page_size=200'
    const [detail, listing] = await Promise.all([
      getJson<TapeDetail>(`/api/tapes/${id}`),
      getJson<Page<FileRecord>>(`/api/tapes/${id}/files${path}`),
    ])
    tape.value = detail
    syncEditor(detail)
    files.value = listing
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotLoadTape')
  } finally {
    loading.value = false
  }
}

async function saveMetadata() {
  if (!tape.value) return
  saving.value = true
  error.value = null
  notice.value = null
  try {
    const updated = await sendJson<TapeDetail>(`/api/tapes/${tape.value.id}`, 'PUT', {
      name: editName.value,
      notes: editNotes.value,
      lto_generation: editLtoGeneration.value,
    })
    tape.value = updated
    syncEditor(updated)
    notice.value = t('tapeUpdated')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotUpdateTape')
  } finally {
    saving.value = false
  }
}

function cancelMetadata() {
  if (tape.value) syncEditor(tape.value)
}

function openDirectory(item: FileRecord) {
  if (!item.is_directory) return
  currentPath.value = item.path
  load()
}

function goTo(index: number) {
  currentPath.value = breadcrumbs.value.slice(0, index + 1).join('/')
  load()
}

function root() {
  currentPath.value = ''
  load()
}

watch(() => [route.params.id, route.query.path], () => { currentPath.value = pathFromRoute(); load() })
onMounted(() => { currentPath.value = pathFromRoute(); load() })
</script>

<template>
  <section class="page">
    <div v-if="error" class="notice notice-error">{{ error }}</div>
    <div v-if="notice" class="notice notice-success">{{ notice }}</div>
    <template v-if="tape">
       <div class="page-header"><div><p class="eyebrow">{{ t('catalogTapeDetail') }}</p><h2>{{ tape.name || tape.barcode || t('unlabelledTape') }}</h2><p v-if="tape.name && tape.barcode" class="mono">{{ tape.barcode }}</p><p class="mono">{{ tape.volume_uuid || t('noVolumeUuid') }}</p></div><RouterLink class="button button-quiet" to="/tapes">{{ t('backToCatalog') }}</RouterLink></div>
       <article class="panel tape-metadata-panel"><div class="panel-heading"><div><h3>{{ t('tapeMetadata') }}</h3><p>{{ t('tapeMetadataHelp') }}</p></div></div><form class="tape-metadata-form" @submit.prevent="saveMetadata"><label>{{ t('tapeName') }}<input v-model="editName" class="input" type="text" maxlength="255" :placeholder="t('tapeNamePlaceholder')" /></label><label>{{ t('ltoGeneration') }}<select v-model="editLtoGeneration" class="input"><option :value="null">{{ t('unknownLtoGeneration') }}</option><option v-for="generation in ltoGenerationOptions" :key="generation" :value="generation">LTO-{{ generation }}</option></select></label><label>{{ t('tapeNotes') }}<textarea v-model="editNotes" class="input tape-notes-input" rows="4" maxlength="10000" :placeholder="t('tapeNotesPlaceholder')"></textarea></label><div class="tape-edit-actions"><button class="button button-primary" type="submit" :disabled="saving">{{ saving ? t('savingTape') : t('saveTape') }}</button><button class="button button-quiet" type="button" :disabled="saving" @click="cancelMetadata">{{ t('cancel') }}</button></div></form></article>
       <div class="metric-grid metric-grid-wide"><article class="metric-card"><span>{{ t('ltoGeneration') }}</span><strong>{{ formatLtoGeneration(tape.lto_generation) }}</strong><small>{{ t('ltoGenerationHelp') }}</small></article><article class="metric-card"><span>{{ t('indexGeneration') }}</span><strong>GEN {{ tape.generation ?? '--' }}</strong><small>{{ tape.snapshot?.update_time ? formatDate(tape.snapshot.update_time) : t('noUpdateTime') }}</small></article><article class="metric-card"><span>{{ t('indexedFiles') }}</span><strong>{{ formatNumber(tape.file_count) }}</strong><small>{{ formatNumber(tape.directory_count) }} {{ t('directories') }}</small></article><article class="metric-card"><span>{{ t('capacity') }}</span><strong>{{ formatBytes(tape.capacity_bytes) }}</strong><small>{{ tape.capacity_source ? translateStatus(tape.capacity_source, t) : t('notReported') }}</small></article><article class="metric-card"><span>{{ t('free') }}</span><strong>{{ formatBytes(tape.free_bytes) }}</strong><small>{{ tape.report?.format || t('mediaFormatUnknown') }}</small></article></div>
      <article class="panel browser-panel">
         <div class="panel-heading"><div><h3>{{ t('indexBrowser') }}</h3><div class="breadcrumbs"><button class="breadcrumb" @click="root">{{ t('root') }}</button><template v-for="(crumb, index) in breadcrumbs" :key="crumb + index"><span>/</span><button class="breadcrumb" @click="goTo(index)">{{ crumb }}</button></template></div></div><span class="muted">{{ files ? formatNumber(files.total) : '--' }} {{ t('directChildren') }}</span></div>
         <div v-if="loading" class="empty-state">{{ t('loadingIndex') }}</div>
         <div v-else-if="files?.items.length" class="table-wrap"><table><thead><tr><th>{{ t('name') }}</th><th>{{ t('type') }}</th><th>{{ t('size') }}</th><th>{{ t('modified') }}</th><th>{{ t('uid') }}</th></tr></thead><tbody><tr v-for="item in files.items" :key="item.id" :class="{ clickable: item.is_directory }" @dblclick="openDirectory(item)"><td><button v-if="item.is_directory" class="file-name-button" @click="openDirectory(item)">{{ item.name }}</button><span v-else><strong>{{ item.name }}</strong></span></td><td>{{ item.is_directory ? t('directory') : item.extension || t('file') }}</td><td>{{ item.is_directory ? '--' : formatBytes(item.size_bytes) }}</td><td>{{ formatDate(item.modified_at) }}</td><td class="mono">{{ item.file_uid ?? '--' }}</td></tr></tbody></table></div>
         <div v-else-if="!loading" class="empty-state">{{ t('emptyDirectory') }}</div>
      </article>
        <article class="panel"><h3>{{ t('snapshotSource') }}</h3><dl class="details-list"><div><dt>{{ t('schemaFile') }}</dt><dd class="truncate mono">{{ tape.snapshot?.source_file || '--' }}</dd></div><div><dt>{{ t('partition') }}</dt><dd>{{ tape.snapshot?.partition || '--' }} / {{ t('block') }} {{ tape.snapshot?.start_block ?? '--' }}</dd></div><div><dt>{{ t('mediaSerial') }}</dt><dd>{{ tape.report?.serial_number || '--' }}</dd></div><div><dt>{{ t('tapeNotes') }}</dt><dd class="tape-notes-display">{{ tape.notes || t('noTapeNotes') }}</dd></div></dl></article>
    </template>
     <div v-else-if="!error" class="panel loading-panel">{{ t('loadingTapeDetail') }}</div>
  </section>
</template>
