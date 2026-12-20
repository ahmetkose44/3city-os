import { useEffect, useMemo, useRef, useState } from 'react'
import { getSession, setSession, type Any, type FC } from './api'
import { allowedForAccount, logout } from './auth'
import Detail from './Detail'
import { useEventStream, usePoll } from './hooks'
import MapView, { BUILDING_USE, POI_CATS, RISK, VEHICLE_KINDS, type BuildingMode, type ChoroMode, type Layers } from './MapView'
import Alerts from './panels/Alerts'
import Approvals from './panels/Approvals'
import Command, { useKpis } from './panels/Command'
import Complaints from './panels/Complaints'
import Media from './panels/Media'
import Emergency from './panels/Emergency'
import Field from './panels/Field'
import Social from './panels/Social'
import Mobility from './panels/Mobility'
import Water from './panels/Water'
import Transit from './panels/Transit'
import Infra from './panels/Infra'
import Ops from './panels/Ops'
import Decision from './panels/Decision'
import Mgmt from './panels/Mgmt'
import Grid from './panels/Grid'
import Performance from './panels/Performance'
import CitizenApp from './panels/CitizenApp'
import Sensors from './panels/Sensors'

const VIEWS = [
  ['command', 'Komuta', '◎'], ['grid', 'Grid yönetimi', '▦'], ['performance', 'Mahalle karnesi', '🏅'], ['citizen', 'Vatandaş uygulaması', '📲'], ['sensors', 'Akıllı sensörler', '📡'], ['decision', 'Karar destek', '🧠'], ['mgmt', 'Yönetim 360°', '🏛'], ['tenders', 'İhale takibi', '📑'],
  ['water', 'Su', '💧'], ['mobility', 'Hava ve trafik', '🚦'], ['transit', 'Ulaşım', '🚌'], ['infra', 'Altyapı', '⚡'], ['ops', 'Kent işletmesi', '🏗'],
  ['emergency', 'Deprem ve acil', '🚒'], ['complaints', 'İhbar ve şikâyet', '☎'], ['field', 'Saha ekipleri', '📱'],
  ['social', 'Nüfus ve sosyal', '👥'], ['media', 'Medya takibi', '📰'],
  ['alerts', 'Vatandaş uyarıları', '📣'], ['approvals', 'Onay ve denetim', '✔'],
] as const
type View = (typeof VIEWS)[number][0]
const TENANTS: [string, string, string | null][] = [['malatya-bb', 'Malatya Büyükşehir', null], ['battalgazi', 'Battalgazi', 'bg'], ['yesilyurt', 'Yeşilyurt', 'ys']]
const ROLES: [string, string][] = [['kom', 'KOM operatörü'], ['amir', 'Vardiya amiri'], ['baskan', 'Belediye Başkanı'], ['itfaiye', 'İtfaiye amiri'], ['su', 'Su idaresi'], ['cevre', 'Çevre birimi'], ['sosyal', 'Sosyal hizmetler uzmanı']]
const CHORO: [ChoroMode, string][] = [['none', 'Yok'], ['density', 'Nüfus yoğunluğu'], ['risk', 'Riskli yapı payı'], ['quake', 'Deprem hasarı (senaryo)'], ['social', 'Sosyal gösterge (Nüfus ve sosyal ekranından)'], ['score', 'Mahalle puanı (Mahalle karnesi ekranından)']]

export default function App() {
  const acct = allowedForAccount()
  const [s, setS] = useState(getSession())
  const [view, setView] = useState<View>((location.hash.slice(1) as View) || 'command')
  const [layers, setLayers] = useState<Layers>({ buildings: true, roads: true, water: true, labels: true, assets: true, incidents: true, quakes: true, coverage: false, complaints: true, teams: true, poi: true, vehicles: true, transit: true, infra: false, works: false, aircraft: true, fires: true, eonet: true, daynight: true, traffic: true, grid: false, sensors: false })
  const [nets, setNets] = useState<string[]>(['elek', 'su', 'kanal', 'gaz', 'fiber', 'ilet'])
  const [zoning, setZoning] = useState<FC | null>(null)
  const [poiOn, setPoiOn] = useState<string[]>(POI_CATS.map(c => c[0]))
  const [nbValues, setNbValues] = useState<Record<string, number> | null>(null)
  const [bMode, setBMode] = useState<BuildingMode>('use')
  const [choro, setChoro] = useState<ChoroMode>('none')
  const [sel, setSel] = useState<{ kind: string; props: Any } | null>(null)
  const [quake, setQuake] = useState<Any>(null)
  const [focus, setFocus] = useState<[number, number] | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [clock, setClock] = useState(new Date())

  const t = s.tenant
  const districts = usePoll<FC>('/api/v1/geo/districts', t, 0).data
  const neighborhoods = usePoll<FC>('/api/v1/geo/neighborhoods', t, 0).data
  const assets = usePoll<FC>('/api/v1/assets', t, 30000).data
  const incidents = usePoll<FC>('/api/v1/emergency/incidents', t, 20000)
  const quakes = usePoll<FC>('/api/v1/emergency/earthquakes', t, 60000).data
  const coverage = usePoll<Any>(view === 'emergency' ? '/api/v1/emergency/coverage' : null, t, 0).data
  const kpis = useKpis(t)
  const complaints = usePoll<Any>('/api/v1/complaints', t, 15000)
  const teams = usePoll<FC>('/api/v1/complaints/teams', t, 15000)
  const poi = usePoll<FC>('/api/v1/geo/poi', 'all', 0).data
  // Canlı araçlar (3 sn), toplu taşıma hatları; altyapı ve yol çalışmaları yalnız açıkken
  const fleet = usePoll<Any>(layers.vehicles || view === 'transit' || view === 'ops' ? '/api/v1/city/fleet' : null, t, 3000).data
  const transit = usePoll<Any>('/api/v1/city/transit', t, 30000).data
  const infra = usePoll<Any>(layers.infra || view === 'infra' ? '/api/v1/city/infra' : null, 'all', 0).data
  // Dış canlı katmanlar: uçaklar 10 sn, yangın 5 dk, EONET 30 dk (sunucu da önbellekler)
  const aircraft = usePoll<Any>(layers.aircraft ? '/api/v1/ext/aircraft' : null, 'all', 10000).data
  const traffic = usePoll<Any>(layers.traffic ? '/api/v1/traffic/state' : null, t, 30000).data
  const [trafficPlan, setTrafficPlan] = useState<FC | null>(null)
  const gridCells = usePoll<FC>(layers.grid || view === 'grid' ? '/api/v1/grid/cells' : null, t, 60000).data
  const gridOfficers = usePoll<FC>(layers.grid || view === 'grid' ? '/api/v1/grid/officers' : null, t, 30000).data
  const sensorsAir = usePoll<Any>(layers.sensors || view === 'sensors' ? '/api/v1/sensors/air' : null, t, 60000)
  const sensorsPoles = usePoll<Any>(layers.sensors || view === 'sensors' ? '/api/v1/sensors/poles' : null, t, 30000)
  const fires = usePoll<Any>(layers.fires ? '/api/v1/ext/fires' : null, 'all', 300000).data
  const eonet = usePoll<Any>(layers.eonet ? '/api/v1/ext/eonet' : null, 'all', 1800000).data
  const ops = usePoll<Any>(layers.works ? '/api/v1/city/ops' : null, t, 20000).data
  // ALO 153 ve diğer kanallardan gelen kayıt, veritabanına yazıldığı an panoya düşer (SSE); 15 sn'lik yenileme yedektir.
  const refreshTimer = useRef<number | undefined>(undefined)
  const complaintsLive = useEventStream(`/api/v1/complaints/stream?tenant=${t}`, 'complaint', ev => {
    clearTimeout(refreshTimer.current)
    refreshTimer.current = window.setTimeout(() => { complaints.reload(); teams.reload(); kpis.reload() }, 300)
    if (ev.op === 'insert' && ev.priority === 3) notify(`Acil ihbar ${ev.id} (${ev.channel === 'alo153' ? 'ALO 153' : ev.channel}) panoya düştü`)
  })

  useEffect(() => { location.hash = view; kpis.reload() }, [view]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const on = () => { const v = location.hash.slice(1) as View; if (VIEWS.some(x => x[0] === v)) setView(v) }
    addEventListener('hashchange', on)
    return () => removeEventListener('hashchange', on)
  }, [])
  useEffect(() => { const i = setInterval(() => setClock(new Date()), 1000); return () => clearInterval(i) }, [])
  useEffect(() => { if (view === 'emergency') setLayers(l => ({ ...l, coverage: true })) }, [view])
  useEffect(() => {
    // Bu ekranlarda kurum noktaları ve ihbarlar araçları ve şebekeleri örtmesin (katman panelinden geri açılabilir)
    if (view === 'infra') setLayers(l => ({ ...l, infra: true, works: true, poi: false, complaints: false }))
    if (view === 'ops') setLayers(l => ({ ...l, works: true, poi: false, complaints: false }))
    if (view === 'transit') setLayers(l => ({ ...l, transit: true, vehicles: true, poi: false, complaints: false }))
    if (view === 'performance') setLayers(l => ({ ...l, poi: false, complaints: false, vehicles: false, traffic: false, teams: false }))
    if (view === 'sensors') setLayers(l => ({ ...l, sensors: true, poi: false, complaints: false, vehicles: false }))
    if (view === 'grid') setLayers(l => ({ ...l, grid: true, poi: false, vehicles: false, traffic: false }))
    if (view !== 'mgmt' && view !== 'tenders') setZoning(null)
  }, [view])
  const notify = (m: string) => { setToast(m); setTimeout(() => setToast(null), 4500) }
  const update = (patch: Partial<typeof s>) => { const n = { ...s, ...patch }; setSession(n); setS(n); setSel(null); setQuake(null) }
  const onQuake = (r: Any) => { setQuake(r); setChoro('quake') }

  const overlays = useMemo(() => ({
    districts: districts ?? undefined, neighborhoods: neighborhoods ?? undefined, assets: assets ?? undefined,
    incidents: incidents.data ?? undefined, quakes: quakes ?? undefined,
    coverage: coverage ? { stations: coverage.stations, recommended: coverage.recommended_new_station } : undefined,
    quakeResult: quake, focus, complaints: complaints.data?.map, teams: teams.data ?? undefined, poi: poi ?? undefined, nbValues,
    vehicles: fleet ?? undefined, transitLines: transit?.lines, transitStops: transit?.stops, infra: infra ?? undefined, zoning: zoning ?? undefined, aircraft: aircraft ?? undefined, fires: fires ?? undefined, eonet: eonet ?? undefined,
    traffic: traffic ?? undefined, trafficPlan: trafficPlan ?? undefined, gridCells: gridCells ?? undefined, gridOfficers: gridOfficers ?? undefined, airSensors: sensorsAir.data?.sensors, poles: sensorsPoles.data?.poles,
    cameras: traffic && { type: 'FeatureCollection', features: traffic.cameras.map((k: Any) => ({ type: 'Feature', id: k.id, properties: k, geometry: { type: 'Point', coordinates: [k.lon, k.lat] } })) } as FC,
    works: ops && { type: 'FeatureCollection', features: [...ops.works.urgent, ...ops.works.planned, ...ops.works.permits].map((w: Any) => ({ type: 'Feature', id: w.id, properties: w, geometry: { type: 'Point', coordinates: [w.lon, w.lat] } })) } as FC,
  }), [districts, neighborhoods, assets, incidents.data, quakes, coverage, quake, focus, complaints.data, teams.data, poi, nbValues, fleet, transit, infra, ops, zoning, aircraft, fires, eonet, traffic, trafficPlan, gridCells, gridOfficers, sensorsAir.data, sensorsPoles.data])

  return (
    <div className="app">
      <header className="top">
        <div className="brand"><span className="logo">3C</span><div><b>3City OS</b><small>Malatya Kent Operasyon Merkezi</small></div></div>
        <div className="tenants" role="tablist">
          {TENANTS.filter(([id]) => !acct || acct.tenants.includes(id)).map(([id, name]) => <button key={id} className={t === id ? 'on' : ''} onClick={() => update({ tenant: id })}>{name}</button>)}
        </div>
        <div className="who">
          {acct ? <>
            {acct.roles.filter(r => r !== 'ekip').length > 1
              ? <select value={s.role} onChange={e => update({ role: e.target.value })} title="Hesabınızdaki roller">{ROLES.filter(([k]) => acct.roles.includes(k)).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
              : <span className="pill">{ROLES.find(r => r[0] === s.role)?.[1] ?? s.role}</span>}
            <span className="acct" title={acct.user}>{acct.name}</span>
            <button className="btn ghost" onClick={logout}>Çıkış</button>
          </> : <>
            <select value={s.role} onChange={e => update({ role: e.target.value })} title="Rol (geliştirme kipi)">{ROLES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
            <input value={s.user} onChange={e => update({ user: e.target.value })} title="Kullanıcı adı (geliştirme kipi; AUTH_MODE=oidc ile Keycloak girişi)" />
          </>}
        </div>
        <span className="mockbadge" title="Sensör değerleri, DMA'lar, istasyonlar ve olaylar temsilidir. Harita, binalar, sınırlar gerçektir.">TEMSİLİ SENSÖR VERİSİ</span>
        <span className="clock">{clock.toLocaleTimeString('tr-TR', { timeZone: 'Europe/Istanbul' })}</span>
      </header>

      <nav className="rail">
        {VIEWS.map(([id, name, icon]) => (
          <button key={id} className={view === id ? 'on' : ''} onClick={() => setView(id)} title={name}>
            <span>{icon}</span><small>{name}</small>
            {id === 'approvals' && kpis.data?.approvals_pending > 0 && <em>{kpis.data.approvals_pending}</em>}
          </button>
        ))}
      </nav>

      <main className="stage">
        <MapView overlays={overlays} layers={layers} buildingMode={bMode} choro={choro} poiFilter={poiOn}
          onSelect={f => setSel(f)} infraNets={nets} tenantDistrict={TENANTS.find(x => x[0] === t)![2]} />
        <div className="layers card">
          <h4>Katmanlar</h4>
          {([['buildings', 'Binalar (3D)'], ['roads', 'Yollar'], ['water', 'Su yüzeyleri'], ['labels', 'Etiketler'], ['assets', 'Sensör ve tesisler'], ['incidents', 'Olaylar'], ['quakes', 'Depremler'], ['complaints', 'İhbar ve şikâyetler'], ['teams', 'Saha ekipleri'], ['coverage', 'İtfaiye 8 dk kapsama'], ['vehicles', 'Canlı araçlar'], ['transit', 'Toplu taşıma hatları'], ['infra', 'Altyapı şebekeleri'], ['works', 'Yol çalışmaları ve kazılar'], ['aircraft', 'Canlı uçaklar (OpenSky)'], ['fires', 'Yangın noktaları (NASA FIRMS)'], ['eonet', 'Doğal olaylar (NASA EONET)'], ['daynight', 'Gece-gündüz çizgisi'], ['traffic', 'Trafik yükü ve kavşak kameraları'], ['grid', 'Grid hücreleri ve görevliler'], ['sensors', 'Mikro hava sensörleri ve akıllı direkler'], ['poi', 'Kurumlar ve ibadethaneler']] as [keyof Layers, string][]).map(([k, label]) => (
            <label key={k}><input type="checkbox" checked={layers[k]} onChange={e => setLayers({ ...layers, [k]: e.target.checked })} />{label}</label>
          ))}
          {layers.vehicles && <ul className="legend-list">{VEHICLE_KINDS.map(([k, l, c]) => <li key={k}><i className="blink" style={{ background: c, borderRadius: '50%', boxShadow: `0 0 6px ${c}` }} />{l} <small>{fleet?.summary?.find((x: Any) => x.kind === k)?.total ?? ''}</small></li>)}</ul>}
          {layers.poi && <ul className="legend-list poi-legend">{POI_CATS.map(([k, l, c]) => (
            <li key={k}><label><input type="checkbox" checked={poiOn.includes(k)} onChange={e => setPoiOn(e.target.checked ? [...poiOn, k] : poiOn.filter(x => x !== k))} /><i style={{ background: c, borderRadius: '50%' }} />{l} <small>{poi ? poi.features.filter(f => f.properties.category === k).length : ''}</small></label></li>
          ))}</ul>}
          <h4>Bina rengi</h4>
          <div className="seg">{([['height', 'Yükseklik'], ['risk', 'Risk'], ['use', 'Kullanım']] as [BuildingMode, string][]).map(([k, l]) => <button key={k} className={bMode === k ? 'on' : ''} onClick={() => setBMode(k)}>{l}</button>)}</div>
          <Legend mode={bMode} />
          <h4>Mahalle renklendirme</h4>
          <select value={choro} onChange={e => setChoro(e.target.value as ChoroMode)}>{CHORO.map(([k, l]) => <option key={k} value={k} disabled={(k === 'quake' && !quake) || ((k === 'social' || k === 'score') && !nbValues)}>{l}</option>)}</select>
          {choro !== 'none' && <div className="ramp" data-mode={choro}><span>düşük</span><span>yüksek</span></div>}
        </div>
        <Detail sel={sel} onClose={() => setSel(null)} />
        {toast && <div className="toast">{toast}</div>}
      </main>

      <aside className="panel">
        <h2>{VIEWS.find(v => v[0] === view)![1]} <small>{TENANTS.find(x => x[0] === t)![1]}</small></h2>
        {view === 'command' && <Command tenant={t} kpis={kpis.data} assets={assets} incidents={incidents.data} go={v => setView(v as View)} focus={setFocus} />}
        {view === 'grid' && <Grid tenant={t} cells={gridCells} officers={gridOfficers} focus={setFocus} />}
        {view === 'performance' && <Performance tenant={t} neighborhoods={neighborhoods} focus={setFocus} onValues={v => { setNbValues(v); if (v) setChoro('score'); else setChoro(c => (c === 'score' ? 'none' : c)) }} />}
        {view === 'sensors' && <Sensors air={sensorsAir.data} poles={sensorsPoles.data} reload={() => { sensorsAir.reload(); sensorsPoles.reload() }} focus={setFocus} notify={notify} />}
        {view === 'citizen' && <CitizenApp tenant={t} notify={notify} />}
        {view === 'decision' && <Decision tenant={t} go={v => setView(v as View)} />}
        {(view === 'mgmt' || view === 'tenders') && <Mgmt initial={view === 'tenders' ? 'tenders' : 'assistant'} tenant={t} go={v => setView(v as View)} focus={setFocus} onZoning={setZoning} />}
        {view === 'transit' && <Transit tenant={t} fleet={fleet} lines={transit?.lines} focus={setFocus} />}
        {view === 'infra' && <Infra tenant={t} nets={nets} setNets={setNets} infra={infra} focus={setFocus} />}
        {view === 'ops' && <Ops tenant={t} fleet={fleet} focus={setFocus} />}
        {view === 'water' && <Water tenant={t} focus={setFocus} notify={notify} />}
        {view === 'mobility' && <Mobility tenant={t} notify={notify} onPlan={setTrafficPlan} />}
        {view === 'emergency' && <Emergency tenant={t} incidents={incidents.data} reloadIncidents={incidents.reload} quakes={quakes} coverage={coverage} onQuake={onQuake} focus={setFocus} notify={notify} />}
        {view === 'complaints' && <Complaints tenant={t} live={complaintsLive} data={complaints.data} reload={complaints.reload} teams={teams.data} reloadTeams={teams.reload} neighborhoods={neighborhoods} focus={setFocus} notify={notify} />}
        {view === 'field' && <Field teams={teams.data} focus={setFocus} />}
        {view === 'social' && <Social tenant={t} role={s.role} neighborhoods={neighborhoods} onValues={v => { setNbValues(v); if (v) setChoro('social'); else setChoro(c => (c === 'social' ? 'none' : c)) }} focus={setFocus} go={v => setView(v as View)} notify={notify} />}
        {view === 'media' && <Media tenant={t} />}
        {view === 'alerts' && <Alerts tenant={t} neighborhoods={neighborhoods} notify={notify} />}
        {view === 'approvals' && <Approvals tenant={t} role={s.role} user={s.user} notify={notify} />}
      </aside>
    </div>
  )
}

function Legend({ mode }: { mode: BuildingMode }) {
  if (mode === 'height') return <div className="ramp" data-mode="height"><span>3 m</span><span>70 m+</span></div>
  const items = mode === 'risk' ? RISK.map(r => [r[1], r[2]]) : BUILDING_USE.map(b => [b[1], b[2]])
  return <ul className="legend-list">{items.map(([l, c]) => <li key={l}><i style={{ background: c }} />{l}</li>)}</ul>
}
