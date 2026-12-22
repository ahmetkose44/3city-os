import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import 'maplibre-gl/dist/maplibre-gl.css'
import './styles.css'
import App from './App'
import { getSession, setSession } from './api'
import { initAuth, loadAllowed, logout } from './auth'
import { loadCity } from './i18n'

const root = createRoot(document.getElementById('root')!)

// Oturum hazır olmadan pano çizilmez: oidc kipinde önce Keycloak girişi, sonra hesabın rol ve belediyeleri
async function start() {
  const city = await loadCity()          // şehir paketi: dil, harita merkezi, belediyeler
  if (city && !city.tenants.some(t => t.id === getSession().tenant)) setSession({ ...getSession(), tenant: city.metro, ...(city.country !== 'TR' && { user: 'operator.demo' }) })
  await initAuth()
  const a = await loadAllowed()
  if (a) {
    const s = getSession()
    const saved = localStorage.getItem('3city.session') !== null  // ilk girişte hesabın en yetkili rolüyle başla
    setSession({
      user: a.user,
      role: saved && a.roles.includes(s.role) ? s.role : a.roles[0],
      tenant: a.tenants.includes(s.tenant) ? s.tenant : a.tenants[0],
    })
  }
  root.render(<StrictMode><App /></StrictMode>)
}

start().catch(e => root.render(
  <div className="empty" style={{ padding: 40 }}>
    <p>Oturum açılamadı: {String((e as Error).message ?? e)}</p>
    <button className="btn" onClick={logout}>Başka hesapla gir</button>
  </div>))
