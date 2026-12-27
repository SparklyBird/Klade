import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev:   npm run dev      -> http://127.0.0.1:5173, /api goes to a running Klade on :8137
// Build: npm run build    -> ../app/static, which Klade serves
const SERVER = 'http://127.0.0.1:8137'
const runtime = fileURLToPath(new URL('./src/jsx-runtime.js', import.meta.url)) // translates the texts of the window

export default defineConfig({
  plugins: [react({ jsxImportSource: 'klade' })],
  resolve: { alias: { 'klade/jsx-runtime': runtime, 'klade/jsx-dev-runtime': runtime } },
  base: './',
  server: {
    host: '127.0.0.1',
    port: 5173,
    // the server only accepts same-origin requests, so the proxy presents its own origin
    proxy: { '/api': { target: SERVER, changeOrigin: true, headers: { Origin: SERVER } } },
  },
  build: { outDir: '../app/static', emptyOutDir: true },
})
