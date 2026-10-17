import { defineConfig } from 'vitest/config'
import path from 'node:path'

export default defineConfig({
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  test: {
    environment: 'jsdom',
    env: {
      VITE_OIDC_ISSUER: 'https://auth.test',
      VITE_OIDC_CLIENT_ID: 'client_test',
      VITE_OIDC_REDIRECT_URI: 'http://localhost:5175/callback',
    },
  },
})
