<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router'
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark">LT</span>
        <span>
          <strong>LTFS WebView</strong>
          <small>Archive index</small>
        </span>
      </div>
      <nav class="nav-list" aria-label="Main navigation">
        <RouterLink to="/" class="nav-item">Dashboard</RouterLink>
        <RouterLink to="/search" class="nav-item">File search</RouterLink>
        <RouterLink to="/tapes" class="nav-item">Tape catalog</RouterLink>
        <RouterLink to="/ingest" class="nav-item">Ingest activity</RouterLink>
        <RouterLink to="/settings" class="nav-item">Settings</RouterLink>
      </nav>
      <div class="sidebar-note">
        <span class="status-dot"></span>
        Local LAN service
      </div>
    </aside>

    <main class="main-content">
      <header class="topbar">
        <div>
          <p class="eyebrow">Tape catalog</p>
          <h1>Index operations</h1>
        </div>
        <div class="topbar-status"><span class="status-dot"></span> Local index</div>
      </header>
      <RouterView />
    </main>
  </div>
</template>
