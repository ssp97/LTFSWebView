<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getJson, sendJson } from '../api/client'
import type { Settings } from '../types'
import { useI18n } from '../i18n'

const { t } = useI18n()

const settings = ref<Settings | null>(null)
const error = ref<string | null>(null)
const saved = ref(false)
const saving = ref(false)

async function load() {
  try { settings.value = await getJson<Settings>('/api/settings') } catch (cause) { error.value = cause instanceof Error ? cause.message : t('couldNotLoadSettings') }
}

async function save() {
  if (!settings.value) return
  saving.value = true
  saved.value = false
  try { settings.value = await sendJson<Settings>('/api/settings', 'PUT', settings.value); saved.value = true; error.value = null } catch (cause) { error.value = cause instanceof Error ? cause.message : t('couldNotSaveSettings') } finally { saving.value = false }
}

onMounted(load)
</script>

<template>
   <section class="page"><div class="page-header"><div><p class="eyebrow">{{ t('operationsConfiguration') }}</p><h2>{{ t('settings') }}</h2><p>{{ t('changeWatcher') }}</p></div><button class="button button-primary" :disabled="saving || !settings" @click="save">{{ saving ? t('saving') : t('saveSettings') }}</button></div>
     <p v-if="error" class="notice notice-error">{{ error }}</p><p v-if="saved" class="notice notice-success">{{ t('settingsSaved') }}</p>
     <div v-if="settings" class="settings-grid"><article class="panel form-panel"><h3>{{ t('sourceSettings') }}</h3><label>{{ t('schemaDirectory') }}<input v-model="settings.source_path" class="input" /><small :class="settings.source_path_exists ? 'valid-text' : 'invalid-text'">{{ settings.source_path_exists ? t('directoryAvailable') : t('directoryMissing') }}</small></label><label>{{ t('batchSize') }}<input v-model.number="settings.batch_size" class="input" type="number" min="1" /></label><label>{{ t('stabilityChecks') }}<input v-model.number="settings.stability_checks" class="input" type="number" min="1" /></label><label>{{ t('stabilityDelay') }}<input v-model.number="settings.stability_delay_seconds" class="input" type="number" min="0" step="0.1" /></label></article><article class="panel form-panel"><h3>{{ t('watcher') }}</h3><label class="toggle-line"><input v-model="settings.watch_enabled" type="checkbox" /><span>{{ t('watchSourceDirectory') }}</span></label><label>{{ t('debounceSeconds') }}<input v-model.number="settings.watch_debounce_seconds" class="input" type="number" min="0" step="0.5" /></label><label>{{ t('periodicScanSeconds') }}<input v-model.number="settings.periodic_scan_seconds" class="input" type="number" min="0" step="30" /><small>{{ t('disableFallback') }}</small></label><label class="toggle-line"><input v-model="settings.startup_scan" type="checkbox" /><span>{{ t('scanStartup') }}</span></label><p class="form-help">{{ t('watcherHelp') }}</p></article></div><div v-else class="panel loading-panel">{{ t('loadingSettings') }}</div>
  </section>
</template>
