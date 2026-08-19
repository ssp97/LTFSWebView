<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { getJson } from '../api/client'
import { formatBytes, formatDate, formatNumber } from '../api/format'
import type { FileRecord, Page, TapeDetail } from '../types'

const route = useRoute()
const tape = ref<TapeDetail | null>(null)
const files = ref<Page<FileRecord> | null>(null)
const currentPath = ref('')
const error = ref<string | null>(null)
const loading = ref(false)

const breadcrumbs = computed(() => currentPath.value ? currentPath.value.split('/').filter(Boolean) : [])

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
    files.value = listing
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Could not load tape'
  } finally {
    loading.value = false
  }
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

watch(() => route.params.id, () => { currentPath.value = ''; load() })
onMounted(load)
</script>

<template>
  <section class="page">
    <div v-if="error" class="notice notice-error">{{ error }}</div>
    <template v-if="tape">
      <div class="page-header"><div><p class="eyebrow">Catalog / tape detail</p><h2>{{ tape.barcode || 'Unlabelled tape' }}</h2><p class="mono">{{ tape.volume_uuid || 'No volume UUID' }}</p></div><RouterLink class="button button-quiet" to="/tapes">Back to catalog</RouterLink></div>
      <div class="metric-grid metric-grid-wide"><article class="metric-card"><span>Generation</span><strong>GEN {{ tape.generation ?? '--' }}</strong><small>{{ tape.snapshot?.update_time ? formatDate(tape.snapshot.update_time) : 'No update time' }}</small></article><article class="metric-card"><span>Indexed files</span><strong>{{ formatNumber(tape.file_count) }}</strong><small>{{ formatNumber(tape.directory_count) }} directories</small></article><article class="metric-card"><span>Capacity</span><strong>{{ formatBytes(tape.capacity_bytes) }}</strong><small>{{ tape.capacity_source || 'not reported' }}</small></article><article class="metric-card"><span>Free</span><strong>{{ formatBytes(tape.free_bytes) }}</strong><small>{{ tape.report?.format || 'Media format unknown' }}</small></article></div>
      <article class="panel browser-panel">
        <div class="panel-heading"><div><h3>Index browser</h3><div class="breadcrumbs"><button class="breadcrumb" @click="root">Root</button><template v-for="(crumb, index) in breadcrumbs" :key="crumb + index"><span>/</span><button class="breadcrumb" @click="goTo(index)">{{ crumb }}</button></template></div></div><span class="muted">{{ files ? formatNumber(files.total) : '--' }} direct children</span></div>
        <div v-if="loading" class="empty-state">Loading index...</div>
        <div v-else-if="files?.items.length" class="table-wrap"><table><thead><tr><th>Name</th><th>Type</th><th>Size</th><th>Modified</th><th>UID</th></tr></thead><tbody><tr v-for="item in files.items" :key="item.id" :class="{ clickable: item.is_directory }" @dblclick="openDirectory(item)"><td><button v-if="item.is_directory" class="file-name-button" @click="openDirectory(item)">{{ item.name }}</button><span v-else><strong>{{ item.name }}</strong></span></td><td>{{ item.is_directory ? 'Directory' : item.extension || 'File' }}</td><td>{{ item.is_directory ? '--' : formatBytes(item.size_bytes) }}</td><td>{{ formatDate(item.modified_at) }}</td><td class="mono">{{ item.file_uid ?? '--' }}</td></tr></tbody></table></div>
        <div v-else-if="!loading" class="empty-state">This directory is empty.</div>
      </article>
      <article class="panel"><h3>Snapshot source</h3><dl class="details-list"><div><dt>Schema file</dt><dd class="truncate mono">{{ tape.snapshot?.source_file || '--' }}</dd></div><div><dt>Partition</dt><dd>{{ tape.snapshot?.partition || '--' }} / block {{ tape.snapshot?.start_block ?? '--' }}</dd></div><div><dt>Media serial</dt><dd>{{ tape.report?.serial_number || '--' }}</dd></div></dl></article>
    </template>
    <div v-else-if="!error" class="panel loading-panel">Loading tape detail...</div>
  </section>
</template>
