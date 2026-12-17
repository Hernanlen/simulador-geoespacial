import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  worker: { format: 'es' },
  server: {
    port: 5180,
    strictPort: true,
    proxy: { '/api': process.env.API_URL ?? 'http://127.0.0.1:8010' },
  },
  build: { chunkSizeWarningLimit: 1600 },
})
