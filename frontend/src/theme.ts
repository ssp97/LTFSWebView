import { ref, watch } from 'vue'

export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'ltfs-theme'

function getStoredTheme(): Theme | null {
  const raw = localStorage.getItem(STORAGE_KEY)
  if (raw === 'light' || raw === 'dark') return raw
  return null
}

function getPreferredTheme(): Theme {
  if (typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: light)').matches) {
    return 'light'
  }
  return 'dark'
}

function resolveInitialTheme(): Theme {
  return getStoredTheme() ?? getPreferredTheme()
}

const theme = ref<Theme>(resolveInitialTheme())

function applyTheme(value: Theme) {
  document.documentElement.dataset.theme = value
  document.documentElement.style.colorScheme = value
  localStorage.setItem(STORAGE_KEY, value)
}

// apply synchronously on module load to avoid FOUC after inline script
applyTheme(theme.value)

watch(theme, (value) => applyTheme(value))

// keep in sync with OS preference only when user hasn't chosen manually
if (!getStoredTheme() && typeof window !== 'undefined') {
  window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', (event) => {
    theme.value = event.matches ? 'light' : 'dark'
  })
}

export function useTheme() {
  function toggleTheme() {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
  }

  function setTheme(value: Theme) {
    theme.value = value
  }

  return { theme, toggleTheme, setTheme }
}
