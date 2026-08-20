<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
import { useI18n, type Locale } from './i18n'
import { useTheme } from './theme'

const { locale, t, setLocale } = useI18n()
const { theme, toggleTheme } = useTheme()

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
            <button
              class="theme-toggle"
              type="button"
              :title="theme === 'dark' ? t('switchToLight') : t('switchToDark')"
              :aria-label="t('toggleTheme')"
              @click="toggleTheme"
            >
              <svg v-if="theme === 'dark'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                <circle cx="12" cy="12" r="4" />
                <path d="M12 2v2M12 20v2M4.93 4.93l1.42 1.42M17.66 17.66l1.42 1.42M2 12h2M20 12h2M4.93 19.07l1.42-1.42M17.66 6.34l1.42-1.42" />
              </svg>
              <svg v-else viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
                <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
              </svg>
            </button>
            <label class="language-switcher"><span>{{ t('language') }}</span><select :value="locale" class="input compact-input" @change="changeLocale"><option value="zh-CN">{{ t('chinese') }}</option><option value="en-US">{{ t('english') }}</option></select></label>
            <div class="topbar-status"><span class="status-dot"></span> {{ t('localIndex') }}</div>
          </div>
      </header>
      <RouterView />
    </main>
  </div>
</template>
