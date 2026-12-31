import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://localhost:8000' } },
  worker: { format: 'es' },
  build: { chunkSizeWarningLimit: 1200 },
})
