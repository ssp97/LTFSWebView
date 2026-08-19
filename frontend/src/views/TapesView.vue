<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { deleteJson, getJson, uploadFile } from '../api/client'
import { formatBytes, formatDate, formatLtoGeneration, formatNumber } from '../api/format'
import type { Page, Tape } from '../types'
import { translateStatus, useI18n } from '../i18n'

const { t } = useI18n()

const data = ref<Page<Tape> | null>(null)
const query = ref('')
const error = ref<string | null>(null)
const notice = ref<string | null>(null)
const importing = ref(false)
const deleting = ref<number | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

async function load() {
  try {
    const params = new URLSearchParams({ page_size: '200' })
    if (query.value.trim()) params.set('q', query.value.trim())
     data.value = await getJson<Page<Tape>>(`/api/tapes?${params}`)
     error.value = null
   } catch (cause) {
      error.value = cause instanceof Error ? cause.message : t('couldNotLoadTapes')
   }
}

function chooseFile() {
  fileInput.value?.click()
}

function displayName(tape: Tape) {
  return tape.name || tape.barcode || t('unlabelledTape')
}

async function importFile(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return

  importing.value = true
  error.value = null
  notice.value = null
  try {
    const result = await uploadFile<{ status: string }>('/api/tapes/import', file)
    notice.value = result.status === 'duplicate' ? t('schemaAlreadyImported') : t('schemaImported')
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotImportSchema')
  } finally {
    importing.value = false
  }
}

async function removeTape(tape: Tape) {
  const name = displayName(tape)
  if (!window.confirm(t('confirmDeleteTape', { name }))) return

  deleting.value = tape.id
  error.value = null
  notice.value = null
  try {
    await deleteJson(`/api/tapes/${tape.id}`)
    notice.value = t('tapeDeleted')
    await load()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : t('couldNotDeleteTape')
  } finally {
    deleting.value = null
  }
}

onMounted(load)
</script>

<template>
  <section class="page">
     <div class="page-header"><div><p class="eyebrow">{{ t('catalogInventory') }}</p><h2>{{ t('tapeCatalog') }}</h2><p>{{ t('currentSnapshot') }}</p></div><div class="catalog-actions"><input v-model="query" class="input catalog-filter" :placeholder="t('filterBarcodeUuid')" @keyup.enter="load" /><input ref="fileInput" class="visually-hidden" type="file" accept=".schema,application/xml,text/xml" @change="importFile" /><button class="button button-primary" :disabled="importing" @click="chooseFile">{{ importing ? t('importing') : t('importSchema') }}</button></div></div>
     <p v-if="error" class="notice notice-error">{{ error }}</p>
     <p v-if="notice" class="notice notice-success">{{ notice }}</p>
     <article class="panel">
        <div class="panel-heading"><h3>{{ data ? formatNumber(data.total) : '--' }} {{ t('tapes') }}</h3><button class="button button-quiet" @click="load">{{ t('refresh') }}</button></div>
       <div v-if="data?.items.length" class="tape-grid">
         <div v-for="tape in data.items" :key="tape.id" class="tape-card">
           <RouterLink :to="`/tapes/${tape.id}`" class="tape-card-link">
            <div class="tape-card-top"><span class="tape-icon">{{ formatLtoGeneration(tape.lto_generation) }}</span><span class="badge badge-green">{{ translateStatus(tape.status, t) }}</span></div>
             <h3>{{ displayName(tape) }}</h3>
             <p v-if="tape.name && tape.barcode" class="muted mono truncate">{{ tape.barcode }}</p>
             <p class="muted truncate">{{ tape.volume_uuid || t('noVolumeUuid') }}</p>
             <p v-if="tape.notes" class="tape-card-notes">{{ tape.notes }}</p>
             <div class="tape-stats"><span><small>{{ t('ltoGeneration') }}</small><strong>{{ formatLtoGeneration(tape.lto_generation) }}</strong></span><span><small>{{ t('files') }}</small><strong>{{ formatNumber(tape.file_count) }}</strong></span></div>
            <div class="capacity-line"><span>{{ t('used') }} {{ formatBytes(tape.used_bytes) }}</span><span>{{ formatBytes(tape.free_bytes) }} {{ t('free') }}</span></div>
            <div class="capacity-track"><span :style="{ width: tape.capacity_bytes ? `${Math.min(100, ((tape.used_bytes || 0) / tape.capacity_bytes) * 100)}%` : '0%' }"></span></div>
            <small class="muted">{{ t('indexed') }} {{ formatDate(tape.last_indexed_at) }}</small>
           </RouterLink>
           <div class="tape-card-actions"><RouterLink class="text-link" :to="`/tapes/${tape.id}`">{{ t('open') }}</RouterLink><button class="button button-danger" :disabled="deleting === tape.id" @click="removeTape(tape)">{{ deleting === tape.id ? t('deleting') : t('delete') }}</button></div>
         </div>
       </div>
       <div v-else class="empty-state">{{ t('noTapes') }}</div>
    </article>
  </section>
</template>
