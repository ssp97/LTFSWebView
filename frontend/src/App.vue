<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
import { useI18n, type Locale } from './i18n'

const { locale, t, setLocale } = useI18n()

function changeLocale(event: Event) {
  setLocale((event.target as HTMLSelectElement).value as Locale)
}
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark">LT</span>
        <span>
          <strong>LTFS WebView</strong>
           <small>{{ t('brandSubtitle') }}</small>
        </span>
      </div>
       <nav class="nav-list" :aria-label="t('navLabel')">
         <RouterLink to="/" class="nav-item">{{ t('dashboard') }}</RouterLink>
         <RouterLink to="/search" class="nav-item">{{ t('fileSearch') }}</RouterLink>
         <RouterLink to="/tapes" class="nav-item">{{ t('tapeCatalog') }}</RouterLink>
         <RouterLink to="/ingest" class="nav-item">{{ t('ingestActivity') }}</RouterLink>
         <RouterLink to="/settings" class="nav-item">{{ t('settings') }}</RouterLink>
      </nav>
      <div class="sidebar-note">
        <span class="status-dot"></span>
         {{ t('localLanService') }}
      </div>
    </aside>

    <main class="main-content">
      <header class="topbar">
        <div>
           <p class="eyebrow">{{ t('tapeCatalog') }}</p>
           <h1>{{ t('indexOperations') }}</h1>
         </div>
         <div class="topbar-actions">
           <label class="language-switcher"><span>{{ t('language') }}</span><select :value="locale" class="input compact-input" @change="changeLocale"><option value="zh-CN">{{ t('chinese') }}</option><option value="en-US">{{ t('english') }}</option></select></label>
           <div class="topbar-status"><span class="status-dot"></span> {{ t('localIndex') }}</div>
         </div>
      </header>
      <RouterView />
    </main>
  </div>
</template>
