import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'
import { umamiTag } from './src/lib/umami'

// Proxy /api to the local worthWise backend (running on :8011).
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_')
  const tag = umamiTag(env.VITE_UMAMI_WEBSITE_ID) // throws on a bad id, so a broken build never ships
  return {
    plugins: [
      react(),
      {
        name: 'umami-visit-counter',
        transformIndexHtml: (html: string) => (tag ? html.replace('</head>', `    ${tag}\n  </head>`) : html),
      },
    ],
    resolve: { alias: { '@': path.resolve(__dirname, './src') } },
    server: {
      port: 5175,
      proxy: {
        '/api': { target: 'http://127.0.0.1:8011', changeOrigin: true },
      },
    },
  }
})
