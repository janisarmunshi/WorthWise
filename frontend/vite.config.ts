import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'

// Proxy /api to the local worthWise backend (running on :8011).
export default defineConfig({
  plugins: [react()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  server: {
    port: 5175,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8011', changeOrigin: true },
    },
  },
})
