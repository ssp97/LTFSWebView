<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import type { Settings } from '../types'

const settings = ref<Settings | null>(null)
const error = ref<string | null>(null)
const saved = ref(false)
const saving = ref(false)

async function load() {
  try { settings.value = await getJson<Settings>('/api/settings') } catch (cause) { error.value = cause instanceof Error ? cause.message : 'Could not load settings' }
}

async function save() {
  if (!settings.value) return
  saving.value = true
  saved.value = false
  try { settings.value = await sendJson<Settings>('/api/settings', 'PUT', settings.value); saved.value = true; error.value = null } catch (cause) { error.value = cause instanceof Error ? cause.message : 'Could not save settings' } finally { saving.value = false }
}

onMounted(load)
</script>

<template>
  <section class="page"><div class="page-header"><div><p class="eyebrow">Operations / configuration</p><h2>Settings</h2><p>Change the source watcher without editing the database or service code.</p></div><button class="button button-primary" :disabled="saving || !settings" @click="save">{{ saving ? 'Saving...' : 'Save settings' }}</button></div>
    <p v-if="error" class="notice notice-error">{{ error }}</p><p v-if="saved" class="notice notice-success">Settings saved. Watcher configuration was reloaded.</p>
    <div v-if="settings" class="settings-grid"><article class="panel form-panel"><h3>Source</h3><label>Schema directory<input v-model="settings.source_path" class="input" /><small :class="settings.source_path_exists ? 'valid-text' : 'invalid-text'">{{ settings.source_path_exists ? 'Directory is available' : 'Directory does not exist' }}</small></label><label>Batch size<input v-model.number="settings.batch_size" class="input" type="number" min="1" /></label><label>Stability checks<input v-model.number="settings.stability_checks" class="input" type="number" min="1" /></label><label>Delay between checks<input v-model.number="settings.stability_delay_seconds" class="input" type="number" min="0" step="0.1" /></label></article><article class="panel form-panel"><h3>Watcher</h3><label class="toggle-line"><input v-model="settings.watch_enabled" type="checkbox" /><span>Watch source directory</span></label><label>Debounce seconds<input v-model.number="settings.watch_debounce_seconds" class="input" type="number" min="0" step="0.5" /></label><label>Periodic scan seconds<input v-model.number="settings.periodic_scan_seconds" class="input" type="number" min="0" step="30" /><small>Set to 0 to disable fallback scans.</small></label><label class="toggle-line"><input v-model="settings.startup_scan" type="checkbox" /><span>Scan at service startup</span></label><p class="form-help">Watchdog callbacks only enqueue paths. Large XML parsing remains in the single background ingest worker.</p></article></div><div v-else class="panel loading-panel">Loading settings...</div>
  </section>
</template>
