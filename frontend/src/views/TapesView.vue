<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getJson } from '../api/client'
import { formatBytes, formatDate, formatNumber } from '../api/format'
import type { Page, Tape } from '../types'

const data = ref<Page<Tape> | null>(null)
const query = ref('')
const error = ref<string | null>(null)

async function load() {
  try {
    const params = new URLSearchParams({ page_size: '200' })
    if (query.value.trim()) params.set('q', query.value.trim())
    data.value = await getJson<Page<Tape>>(`/api/tapes?${params}`)
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : 'Could not load tape catalog'
  }
}

onMounted(load)
</script>

<template>
  <section class="page">
    <div class="page-header"><div><p class="eyebrow">Catalog / inventory</p><h2>Tape catalog</h2><p>Current valid snapshot for every known tape.</p></div><input v-model="query" class="input catalog-filter" placeholder="Filter barcode or UUID" @keyup.enter="load" /></div>
    <p v-if="error" class="notice notice-error">{{ error }}</p>
    <article class="panel">
      <div class="panel-heading"><h3>{{ data ? formatNumber(data.total) : '--' }} tapes</h3><button class="button button-quiet" @click="load">Refresh</button></div>
      <div v-if="data?.items.length" class="tape-grid">
        <RouterLink v-for="tape in data.items" :key="tape.id" :to="`/tapes/${tape.id}`" class="tape-card">
          <div class="tape-card-top"><span class="tape-icon">LTO</span><span class="badge badge-green">{{ tape.status }}</span></div>
          <h3>{{ tape.barcode || 'Unlabelled tape' }}</h3>
          <p class="muted truncate">{{ tape.volume_uuid || 'No volume UUID' }}</p>
          <div class="tape-stats"><span><small>Generation</small><strong>GEN {{ tape.generation ?? '--' }}</strong></span><span><small>Files</small><strong>{{ formatNumber(tape.file_count) }}</strong></span></div>
          <div class="capacity-line"><span>Used {{ formatBytes(tape.used_bytes) }}</span><span>{{ formatBytes(tape.free_bytes) }} free</span></div>
          <div class="capacity-track"><span :style="{ width: tape.capacity_bytes ? `${Math.min(100, ((tape.used_bytes || 0) / tape.capacity_bytes) * 100)}%` : '0%' }"></span></div>
          <small class="muted">Indexed {{ formatDate(tape.last_indexed_at) }}</small>
        </RouterLink>
      </div>
      <div v-else class="empty-state">No tapes indexed yet.</div>
    </article>
  </section>
</template>
