import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../styles.css'
import './saha.css'
import Saha from './Saha'

if ('serviceWorker' in navigator && import.meta.env.PROD) navigator.serviceWorker.register('/saha-sw.js').catch(() => null)
createRoot(document.getElementById('root')!).render(<StrictMode><Saha /></StrictMode>)
