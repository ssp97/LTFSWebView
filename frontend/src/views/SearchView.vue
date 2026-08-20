<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { getJson } from '../api/client'
import { formatBytes, formatDate, formatNumber } from '../api/format'
import type { FileRecord, Page, Tape } from '../types'
import { useI18n } from '../i18n'

const { t } = useI18n()

const keyword = ref('')
const extension = ref('')
const tapeId = ref('')
const entryType = ref<'all' | 'file' | 'directory'>('all')
const sort = ref('name')
const order = ref('asc')
const page = ref(1)
const pageSize = 25
const results = ref<Page<FileRecord> | null>(null)
const tapes = ref<Tape[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

const trimmedKeyword = computed(() => keyword.value.trim())

let debounceTimer: ReturnType<typeof setTimeout> | null = null
let searchSeq = 0
let abortController: AbortController | null = null

function getDebounceDelay(query: string): number {
  const len = query.trim().length
  if (len === 0) return 0
  if (len <= 2) return 150
  return 300
}

function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => {
    switch (char) {
      case '&': return '&amp;'
      case '<': return '&lt;'
      case '>': return '&gt;'
      case '"': return '&quot;'
      case "'": return '&#39;'
      default: return char
    }
  })
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

function highlightHtml(text: string): string {
  const query = trimmedKeyword.value
  if (!query) return escapeHtml(text)
  const tokens = query.split(/\s+/).filter(Boolean)
  if (!tokens.length) return escapeHtml(text)
  const pattern = tokens.map(escapeRegExp).join('|')
  let regex: RegExp
  try {
    regex = new RegExp(`(${pattern})`, 'gi')
  } catch {
    return escapeHtml(text)
  }
  const parts: string[] = []
  let lastIndex = 0
  let match: RegExpExecArray | null
  // Reset lastIndex for global regex
  regex.lastIndex = 0
  while ((match = regex.exec(text)) !== null) {
    const start = match.index
    const end = start + match[0].length
    if (match[0].length === 0) {
      regex.lastIndex += 1
      continue
    }
    parts.push(escapeHtml(text.slice(lastIndex, start)))
    parts.push(`<span class="search-highlight">${escapeHtml(match[0])}</span>`)
    lastIndex = end
    // Prevent infinite loop on zero-length
    if (regex.lastIndex === start) regex.lastIndex += 1
  }
  parts.push(escapeHtml(text.slice(lastIndex)))
  return parts.join('')
}

async function doSearch() {
  const q = trimmedKeyword.value
  if (!q) {
    results.value = null
    loading.value = false
    error.value = null
    return
  }
  const seq = ++searchSeq
  // Abort previous in-flight request (Everything-like incremental, avoid queueing slow LIKE)
  if (abortController) {
    abortController.abort()
  }
  abortController = new AbortController()
  const signal = abortController.signal
  loading.value = true
  try {
    const params = new URLSearchParams({ page: String(page.value), page_size: String(pageSize), sort: sort.value, order: order.value })
    params.set('q', q)
    if (extension.value.trim()) params.set('extension', extension.value.trim())
    if (tapeId.value) params.set('tape_id', tapeId.value)
    params.set('entry_type', entryType.value)
    const data = await getJson<Page<FileRecord>>(`/api/files/search?${params}`, signal)
    if (seq !== searchSeq) return
    results.value = data
    error.value = null
  } catch (cause) {
    if (seq !== searchSeq) return
    // Ignore abort errors - new search already started
    if (cause instanceof DOMException && cause.name === 'AbortError') return
    if (cause instanceof Error && cause.name === 'AbortError') return
    error.value = cause instanceof Error ? cause.message : t('searchFailed')
  } finally {
    if (seq === searchSeq) loading.value = false
  }
}

function scheduleSearch() {
  if (debounceTimer) clearTimeout(debounceTimer)
  const delay = getDebounceDelay(trimmedKeyword.value)
  debounceTimer = setTimeout(() => {
    debounceTimer = null
    page.value = 1
    void doSearch()
  }, delay)
}

function immediateSearch() {
  if (debounceTimer) {
    clearTimeout(debounceTimer)
    debounceTimer = null
  }
  page.value = 1
  void doSearch()
}

function handleSubmit() {
  if (debounceTimer) {
    clearTimeout(debounceTimer)
    debounceTimer = null
  }
  page.value = 1
  void doSearch()
}

function changePage(next: number) {
  page.value = next
  void doSearch()
}

// Real-time search on keyword changes (debounced)
watch(keyword, (value) => {
  if (!value.trim()) {
    if (debounceTimer) {
      clearTimeout(debounceTimer)
      debounceTimer = null
    }
    // Invalidate any in-flight request
    if (abortController) {
      abortController.abort()
      abortController = null
    }
    searchSeq += 1
    results.value = null
    loading.value = false
    error.value = null
    return
  }
  scheduleSearch()
})

watch(extension, () => {
  if (!trimmedKeyword.value) return
  scheduleSearch()
})

watch(tapeId, () => {
  if (!trimmedKeyword.value) return
  immediateSearch()
})

watch([sort, order, entryType], () => {
  if (!trimmedKeyword.value) return
  immediateSearch()
})

onMounted(async () => {
  try {
    const response = await getJson<{ items: Tape[] }>('/api/tapes?page_size=200')
    tapes.value = response.items
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotLoadTapes')
  }
})

onBeforeUnmount(() => {
  if (debounceTimer) clearTimeout(debounceTimer)
  if (abortController) {
    abortController.abort()
    abortController = null
  }
  // Invalidate pending request
  searchSeq += 1
})
</script>

<template>
  <section class="page">
    <div class="page-header">
       <div><p class="eyebrow">{{ t('catalogLookup') }}</p><h2>{{ t('fileSearch') }}</h2><p>{{ t('findWithoutMounting') }}</p></div>
       <span v-if="results" class="result-count">{{ formatNumber(results.total) }} {{ t('matches') }}</span>
    </div>
    <form class="search-bar panel" @submit.prevent="handleSubmit">
       <input v-model="keyword" class="input search-input" type="search" :placeholder="t('searchNamesPaths')" autofocus />
        <input v-model="extension" class="input extension-input" placeholder=".zip" :aria-label="t('extension')" :disabled="entryType === 'directory'" />
        <select v-model="entryType" class="input select-input" :aria-label="t('entryType')">
          <option value="all">{{ t('allEntryTypes') }}</option>
          <option value="file">{{ t('file') }}</option>
          <option value="directory">{{ t('directory') }}</option>
        </select>
        <select v-model="tapeId" class="input select-input" :aria-label="t('tape')">
         <option value="">{{ t('allTapes') }}</option>
          <option v-for="tape in tapes" :key="tape.id" :value="String(tape.id)">{{ tape.name || tape.barcode || `${t('tape')} ${tape.id}` }}</option>
       </select>
       <button class="button button-primary" type="submit">{{ t('search') }}</button>
    </form>
    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <article class="panel results-panel">
       <div class="panel-heading"><h3>{{ t('results') }}</h3><div class="inline-controls"><select v-model="sort" class="input compact-input"><option value="name">{{ t('name') }}</option><option value="path">{{ t('path') }}</option><option value="size">{{ t('size') }}</option><option value="modified">{{ t('modified') }}</option></select><button class="button button-quiet" @click="order = order === 'asc' ? 'desc' : 'asc'">{{ order === 'asc' ? 'A-Z' : 'Z-A' }}</button></div></div>
       <div v-if="!trimmedKeyword && !loading" class="empty-state">{{ t('enterKeywordToSearch') }}</div>
       <div v-else-if="loading" class="empty-state">{{ t('searchingIndex') }}</div>
      <div v-else-if="results?.items.length" class="table-wrap">
        <table>
           <thead><tr><th>{{ t('name') }}</th><th>{{ t('path') }}</th><th>{{ t('tape') }}</th><th>{{ t('size') }}</th><th>{{ t('modified') }}</th></tr></thead>
          <tbody>
            <tr v-for="item in results.items" :key="item.id">
                <td><span :class="['file-kind', item.is_directory ? 'folder-kind' : '']">{{ item.is_directory ? t('dirShort') : t('fileShort') }}</span><strong><RouterLink v-if="item.is_directory" class="table-link" :to="{ path: `/tapes/${item.tape_id}`, query: { path: item.path } }"><span v-html="highlightHtml(item.name)"></span></RouterLink><span v-else v-html="highlightHtml(item.name)"></span></strong></td>
              <td class="muted truncate"><span v-html="highlightHtml(item.path)"></span></td>
                <td><RouterLink class="table-link" :to="`/tapes/${item.tape_id}`">{{ item.tape_name || item.tape_barcode || `${t('tape')} ${item.tape_id}` }}</RouterLink><small v-if="item.tape_name && item.tape_barcode" class="table-subline mono">{{ item.tape_barcode }}</small></td>
              <td>{{ item.is_directory ? '--' : formatBytes(item.size_bytes) }}</td>
              <td>{{ formatDate(item.modified_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
       <div v-else-if="results && !loading" class="empty-state">{{ t('noMatchingFiles') }}</div>
       <div v-if="results && results.total > pageSize" class="pagination"><button class="button button-quiet" :disabled="page <= 1" @click="changePage(page - 1)">{{ t('previous') }}</button><span>{{ t('pageOf', { page, pages: Math.ceil(results.total / pageSize) }) }}</span><button class="button button-quiet" :disabled="page >= Math.ceil(results.total / pageSize)" @click="changePage(page + 1)">{{ t('next') }}</button></div>
    </article>
  </section>
</template>

<style scoped>
:deep(.search-highlight) {
  background: #9ee493;
  color: #10202a;
  padding: 0 2px;
  border-radius: 3px;
  font-weight: 700;
}
</style>
