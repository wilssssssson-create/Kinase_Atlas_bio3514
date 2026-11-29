import { defineConfig } from 'vite'

export default defineConfig({
  esbuild: { jsx: 'automatic' },
  server: { proxy: { '/api/v1': process.env.KINASE_API_TARGET || 'http://127.0.0.1:8000' } },
})
