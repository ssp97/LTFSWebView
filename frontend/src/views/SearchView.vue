<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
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

async function search() {
  loading.value = true
  try {
    const params = new URLSearchParams({ page: String(page.value), page_size: String(pageSize), sort: sort.value, order: order.value })
    if (keyword.value.trim()) params.set('q', keyword.value.trim())
    if (extension.value.trim()) params.set('extension', extension.value.trim())
    if (tapeId.value) params.set('tape_id', tapeId.value)
    params.set('entry_type', entryType.value)
    results.value = await getJson<Page<FileRecord>>(`/api/files/search?${params}`)
    error.value = null
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('searchFailed')
  } finally {
    loading.value = false
  }
}

function changePage(next: number) {
  page.value = next
  search()
}

watch([sort, order, entryType], () => { page.value = 1; search() })
onMounted(async () => {
  try {
    const response = await getJson<{ items: Tape[] }>('/api/tapes?page_size=200')
    tapes.value = response.items
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotLoadTapes')
  }
  await search()
})
</script>

<template>
  <section class="page">
    <div class="page-header">
       <div><p class="eyebrow">{{ t('catalogLookup') }}</p><h2>{{ t('fileSearch') }}</h2><p>{{ t('findWithoutMounting') }}</p></div>
       <span v-if="results" class="result-count">{{ formatNumber(results.total) }} {{ t('matches') }}</span>
    </div>
    <form class="search-bar panel" @submit.prevent="page = 1; search()">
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
       <div v-if="loading" class="empty-state">{{ t('searchingIndex') }}</div>
      <div v-else-if="results?.items.length" class="table-wrap">
        <table>
           <thead><tr><th>{{ t('name') }}</th><th>{{ t('path') }}</th><th>{{ t('tape') }}</th><th>{{ t('size') }}</th><th>{{ t('modified') }}</th></tr></thead>
          <tbody>
            <tr v-for="item in results.items" :key="item.id">
                <td><span :class="['file-kind', item.is_directory ? 'folder-kind' : '']">{{ item.is_directory ? t('dirShort') : t('fileShort') }}</span><strong><RouterLink v-if="item.is_directory" class="table-link" :to="{ path: `/tapes/${item.tape_id}`, query: { path: item.path } }">{{ item.name }}</RouterLink><template v-else>{{ item.name }}</template></strong></td>
              <td class="muted truncate">{{ item.path }}</td>
                <td><RouterLink class="table-link" :to="`/tapes/${item.tape_id}`">{{ item.tape_name || item.tape_barcode || `${t('tape')} ${item.tape_id}` }}</RouterLink><small v-if="item.tape_name && item.tape_barcode" class="table-subline mono">{{ item.tape_barcode }}</small></td>
              <td>{{ item.is_directory ? '--' : formatBytes(item.size_bytes) }}</td>
              <td>{{ formatDate(item.modified_at) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
       <div v-else-if="!loading" class="empty-state">{{ t('noMatchingFiles') }}</div>
       <div v-if="results && results.total > pageSize" class="pagination"><button class="button button-quiet" :disabled="page <= 1" @click="changePage(page - 1)">{{ t('previous') }}</button><span>{{ t('pageOf', { page, pages: Math.ceil(results.total / pageSize) }) }}</span><button class="button button-quiet" :disabled="page >= Math.ceil(results.total / pageSize)" @click="changePage(page + 1)">{{ t('next') }}</button></div>
    </article>
  </section>
</template>
