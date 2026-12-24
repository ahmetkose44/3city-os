import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Geliştirmede API isteklerini yerel API'ye yönlendir (docker'da nginx yapar)
const api = process.env.API_URL ?? 'http://localhost:8000'
export default defineConfig({
  plugins: [react({ jsxImportSource: '#i18n' })],
  // Metinler çizilirken çevrilir: src/jsx/jsx-runtime.ts
  resolve: { alias: { '#i18n': fileURLToPath(new URL('./src/jsx', import.meta.url)) } },
  // MapLibre 6 işçi dosyasını import.meta.url ile bulur; ön paketleme bunu bozar
  optimizeDeps: { exclude: ['maplibre-gl'] },
  // Üç sayfa: kent operasyon panosu, saha ekibi telefonu, vatandaş uygulaması
  build: { rollupOptions: { input: { main: 'index.html', saha: 'saha.html', vatandas: 'vatandas.html' } } },
  server: { port: 5173, proxy: { '/api': api, '/ngsi-ld': api } },
})
