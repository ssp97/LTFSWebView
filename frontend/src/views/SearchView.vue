<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { getJson } from '../api/client'
import { formatBytes, formatDate, formatNumber } from '../api/format'
import type { FileRecord, Page, Tape } from '../types'

const keyword = ref('')
const extension = ref('')
const tapeId = ref('')
const sort = ref('name')
const order = ref('asc')
const page = ref(1)
const pageSize = 25
const results = ref<Page<FileRecord> | null>(null)
const tapes = ref<Tape[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

async function search() {
  loading.value = true
  try {
    const params = new URLSearchParams({ page: String(page.value), page_size: String(pageSize), sort: sort.value, order: order.value })
    if (keyword.value.trim()) params.set('q', keyword.value.trim())
    if (extension.value.trim()) params.set('extension', extension.value.trim())
    if (tapeId.value) params.set('tape_id', tapeId.value)
    results.value = await getJson<Page<FileRecord>>(`/api/files/search?${params}`)
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Search failed'
  } finally {
    loading.value = false
  }
}

function changePage(next: number) {
  page.value = next
  search()
}

watch([sort, order], () => { page.value = 1; search() })
onMounted(async () => {
  try {
    const response = await getJson<{ items: Tape[] }>('/api/tapes?page_size=200')
    tapes.value = response.items
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Could not load tapes'
  }
  await search()
})
</script>

<template>
  <section class="page">
    <div class="page-header">
      <div><p class="eyebrow">Catalog / lookup</p><h2>File search</h2><p>Find a file without mounting the physical tape.</p></div>
      <span v-if="results" class="result-count">{{ formatNumber(results.total) }} matches</span>
    </div>
    <form class="search-bar panel" @submit.prevent="page = 1; search()">
      <input v-model="keyword" class="input search-input" type="search" placeholder="Search names or paths..." autofocus />
      <input v-model="extension" class="input extension-input" placeholder=".zip" aria-label="Extension" />
      <select v-model="tapeId" class="input select-input" aria-label="Tape">
        <option value="">All tapes</option>
        <option v-for="tape in tapes" :key="tape.id" :value="String(tape.id)">{{ tape.barcode || `Tape ${tape.id}` }}</option>
      </select>
      <button class="button button-primary" type="submit">Search</button>
    </form>
    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <article class="panel results-panel">
      <div class="panel-heading"><h3>Results</h3><div class="inline-controls"><select v-model="sort" class="input compact-input"><option value="name">Name</option><option value="path">Path</option><option value="size">Size</option><option value="modified">Modified</option></select><button class="button button-quiet" @click="order = order === 'asc' ? 'desc' : 'asc'">{{ order === 'asc' ? 'A-Z' : 'Z-A' }}</button></div></div>
      <div v-if="loading" class="empty-state">Searching the index...</div>
      <div v-else-if="results?.items.length" class="table-wrap">
        <table>
          <thead><tr><th>Name</th><th>Location</th><th>Tape</th><th>Size</th><th>Modified</th></tr></thead>
          <tbody>
            <tr v-for="item in results.items" :key="item.id">
              <td><span :class="['file-kind', item.is_directory ? 'folder-kind' : '']">{{ item.is_directory ? 'DIR' : 'FILE' }}</span><strong>{{ item.name }}</strong></td>
              <td class="muted truncate">{{ item.path }}</td>
              <td><RouterLink class="table-link" :to="`/tapes/${item.tape_id}`">{{ item.tape_barcode || `Tape ${item.tape_id}` }}</RouterLink></td>
              <td>{{ item.is_directory ? '--' : formatBytes(item.size_bytes) }}</td>
              <td>{{ formatDate(item.modified_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else-if="!loading" class="empty-state">No matching files. Try a broader path or name.</div>
      <div v-if="results && results.total > pageSize" class="pagination"><button class="button button-quiet" :disabled="page <= 1" @click="changePage(page - 1)">Previous</button><span>Page {{ page }} of {{ Math.ceil(results.total / pageSize) }}</span><button class="button button-quiet" :disabled="page >= Math.ceil(results.total / pageSize)" @click="changePage(page + 1)">Next</button></div>
    </article>
  </section>
</template>
