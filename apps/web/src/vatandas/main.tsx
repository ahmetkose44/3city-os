import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../styles.css'
import '../saha/saha.css'
import './vatandas.css'
import Vatandas from './Vatandas'

createRoot(document.getElementById('root')!).render(<StrictMode><Vatandas /></StrictMode>)
