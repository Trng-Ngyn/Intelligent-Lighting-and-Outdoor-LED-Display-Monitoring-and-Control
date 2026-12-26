import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.STAGING_PROXY_TARGET || 'http://127.0.0.1:8000'
  const proxy = { '/api': { target, changeOrigin: true }, '/health': { target, changeOrigin: true } }
  return {
    plugins: [react(), tailwindcss()],
    server: { proxy },
    preview: { proxy },
    build: {
      rollupOptions: { output: { manualChunks: {
        charts: ['recharts'], maps: ['leaflet', 'react-leaflet'],
        core: ['react', 'react-dom', 'react-router-dom', '@tanstack/react-query'],
      } } },
    },
  }
})
