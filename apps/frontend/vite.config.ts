import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      // Workspace TS package consumed as source — no build step, no stale .d.ts.
      '@baseplate/shared-interfaces': fileURLToPath(
        new URL('../../packages/shared-interfaces/src/index.ts', import.meta.url),
      ),
    },
  },
  server: {
    port: 5173,
    // Same-origin in dev exactly like production (nginx proxies /api).
    // The frontend never learns the backend's address — one less CORS story.
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true },
    },
  },
})
