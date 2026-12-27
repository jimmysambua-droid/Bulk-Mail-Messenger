import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { mockApi } from './mock/plugin'

const backend = `http://127.0.0.1:${process.env.BMM_PORT ?? '8765'}`
const token = process.env.BMM_API_TOKEN

export default defineConfig({
  plugins: [react(), tailwindcss(), ...(process.env.BMM_MOCK ? [mockApi()] : [])],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, 'src'),
      '@shared': path.resolve(import.meta.dirname, '../shared'),
    },
  },
  server: {
    host: '127.0.0.1',
    fs: { allow: ['..'] },
    proxy: {
      // The proxy adds the API token, so it never reaches page code.
      '/api': { target: backend, headers: token ? { 'X-BMM-Token': token } : {} },
    },
  },
})
