import { createRouter, createWebHistory } from 'vue-router'
import DashboardView from '../views/DashboardView.vue'
import SearchView from '../views/SearchView.vue'
import TapesView from '../views/TapesView.vue'
import TapeDetailView from '../views/TapeDetailView.vue'
import IngestView from '../views/IngestView.vue'
import SettingsView from '../views/SettingsView.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'dashboard', component: DashboardView },
    { path: '/search', name: 'search', component: SearchView },
    { path: '/tapes', name: 'tapes', component: TapesView },
    { path: '/tapes/:id', name: 'tape-detail', component: TapeDetailView },
    { path: '/ingest', name: 'ingest', component: IngestView },
    { path: '/settings', name: 'settings', component: SettingsView },
  ],
})
