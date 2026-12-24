import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '../styles.css'
import '../saha/saha.css'
import './vatandas.css'
import Vatandas from './Vatandas'
import { applyBrand } from '../brand'
import { loadCity } from '../i18n'

loadCity().then(() => {
  applyBrand('Vatandaş uygulaması')
  createRoot(document.getElementById('root')!).render(<StrictMode><Vatandas /></StrictMode>)
})
