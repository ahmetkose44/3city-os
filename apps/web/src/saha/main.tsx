import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../styles.css'
import './saha.css'
import Saha from './Saha'
import { initAuth } from '../auth'
import { applyBrand } from '../brand'
import { loadCity } from '../i18n'

if ('serviceWorker' in navigator && import.meta.env.PROD) navigator.serviceWorker.register('/saha-sw.js').catch(() => null)
// Çevrimdışıyken kimlik sunucusuna ulaşılamaz: geliştirme kipine düşmeden son ekip ve kuyrukla açılır
Promise.all([loadCity().then(() => applyBrand('Saha uygulaması')), initAuth().catch(() => null)]).then(() => createRoot(document.getElementById('root')!).render(<StrictMode><Saha /></StrictMode>))
