import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/public-sans'
import 'maplibre-gl/dist/maplibre-gl.css'
import './portal.css'
import Portal from './Portal'

createRoot(document.getElementById('root')!).render(<StrictMode><Portal /></StrictMode>)
