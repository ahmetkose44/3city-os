import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Geliştirmede API isteklerini yerel API'ye yönlendir (docker'da nginx yapar)
const api = process.env.API_URL ?? 'http://localhost:8000'
export default defineConfig({
  plugins: [react()],
  // MapLibre 6 işçi dosyasını import.meta.url ile bulur; ön paketleme bunu bozar
  optimizeDeps: { exclude: ['maplibre-gl'] },
  // İki sayfa: kent operasyon panosu ve saha ekibi telefon uygulaması
  build: { rollupOptions: { input: { main: 'index.html', saha: 'saha.html' } } },
  server: { port: 5173, proxy: { '/api': api, '/ngsi-ld': api } },
})
