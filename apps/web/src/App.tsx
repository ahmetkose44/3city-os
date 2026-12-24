import { useEffect, useMemo, useRef, useState } from 'react'
import { getSession, setSession, type Any, type FC } from './api'
import { allowedForAccount, logout } from './auth'
import { applyBrand, Brand } from './brand'
import Detail from './Detail'
import { useEventStream, usePoll } from './hooks'
import { DataBadge } from './DataBadge'
import { LayersButton, LegendChip, useStored } from './LayersPanel'
import { inSection, sectionLayers } from './sectionLayers'
import MapView, { BUILDING_USE, POI_CATS, RISK, VEHICLE_KINDS, type BuildingMode, type ChoroMode, type Layers } from './MapView'
import Airports from './panels/Airports'
import RoadEvents from './panels/RoadEvents'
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
import { bcp47, city, tr, tz, useLocale, type Locale } from './i18n'

const VIEWS = [
  ['command', 'Komuta', '◎'], ['grid', 'Grid yönetimi', '▦'], ['performance', 'Mahalle karnesi', '🏅'], ['citizen', 'Vatandaş uygulaması', '📲'], ['sensors', 'Akıllı sensörler', '📡'], ['decision', 'Karar destek', '🧠'], ['mgmt', 'Yönetim 360°', '🏛'], ['tenders', 'İhale takibi', '📑'],
  ['water', 'Su', '💧'], ['mobility', 'Hava ve trafik', '🚦'], ['transit', 'Ulaşım', '🚌'], ['infra', 'Altyapı', '⚡'], ['ops', 'Kent işletmesi', '🏗'],
  ['emergency', 'Deprem ve acil', '🚒'], ['complaints', 'İhbar ve şikâyet', '☎'], ['field', 'Saha ekipleri', '📱'],
  ['social', 'Nüfus ve sosyal', '👥'], ['media', 'Medya takibi', '📰'],
  ['alerts', 'Vatandaş uyarıları', '📣'], ['approvals', 'Onay ve denetim', '✔'],
] as const
const SPLIT = [['weather', 'Hava durumu', '⛅'], ['traffic', 'Trafik', '🚦']] as const
const AIRPORTS = ['airports', 'Havaalanları', '✈'] as const
export type View = (typeof VIEWS)[number][0] | (typeof SPLIT)[number][0] | 'airports'
// Şehir paketi isterse "Hava ve trafik" iki ayrı bölüm olur ([ui] split_weather_traffic)
const hasAirports = () => !!city()?.ui?.airports
// Paket isterse her bölüm haritada yalnız kendi katmanlarını gösterir ([ui] section_layers)
const bySection = () => !!city()?.ui?.section_layers
const isSplit = () => !!city()?.ui?.split_weather_traffic
// Sol menünün sırası pakette verilebilir ([ui] menu_order); listede olmayan bölüm sona kalır
const rank = (v: View) => { const o = city()?.ui?.menu_order ?? [], i = o.indexOf(v); return i < 0 ? o.length : i }
const views = (): (readonly [View, string, string])[] => VIEWS.flatMap((v): (readonly [View, string, string])[] => (v[0] === 'mobility' && isSplit() ? [...SPLIT] : v[0] === 'transit' && hasAirports() ? [v, AIRPORTS] : [v])).sort((a, b) => rank(a[0]) - rank(b[0]))
const toView = (v: string): View => {
  const x = isSplit() ? (v === 'mobility' ? 'traffic' : v) : v === 'weather' || v === 'traffic' ? 'mobility' : v
  return views().some(k => k[0] === x) ? x as View : 'command'
}
// Belediyeler şehir paketinden (/api/v1/city/config); paket okunamazsa Malatya varsayılanı
const TENANTS_DEFAULT: [string, string, string | null][] = [['malatya-bb', 'Malatya Büyükşehir', null], ['battalgazi', 'Battalgazi', 'bg'], ['yesilyurt', 'Yeşilyurt', 'ys']]
const tenants = (): [string, string, string | null][] => city()?.tenants.map(x => [x.id, x.kind === 'metropolitan' ? x.name.replace(/ Belediyesi$/, '') : x.short_name, x.district_code ?? null]) ?? TENANTS_DEFAULT
const ROLES: [string, string][] = [['kom', 'KOM operatörü'], ['amir', 'Vardiya amiri'], ['baskan', 'Belediye Başkanı'], ['itfaiye', 'İtfaiye amiri'], ['su', 'Su idaresi'], ['cevre', 'Çevre birimi'], ['sosyal', 'Sosyal hizmetler uzmanı']]
const CHORO: [ChoroMode, string][] = [['none', 'Yok'], ['density', 'Nüfus yoğunluğu'], ['risk', 'Riskli yapı payı'], ['quake', 'Deprem hasarı (senaryo)'], ['social', 'Sosyal gösterge (Nüfus ve sosyal ekranından)'], ['score', 'Mahalle puanı (Mahalle karnesi ekranından)']]

export default function App() {
  const [lang, setLang] = useLocale()
  const TENANTS = tenants()
  const acct = allowedForAccount()
  const [s, setS] = useState(getSession())
  const [view, setView] = useState<View>(() => toView(location.hash.slice(1)))
  const [layers, setLayers] = useStored<Layers>('3c.layers', { buildings: true, roads: true, water: true, labels: true, assets: true, incidents: true, quakes: true, coverage: false, complaints: true, teams: true, poi: true, vehicles: true, transit: true, infra: false, works: false, aircraft: true, fires: true, eonet: true, daynight: true, traffic: true, grid: false, sensors: false })
  const [nets, setNets] = useState<string[]>(['elek', 'su', 'kanal', 'gaz', 'fiber', 'ilet'])
  const [zoning, setZoning] = useState<FC | null>(null)
  const [poiOn, setPoiOn] = useStored<string[]>('3c.poi', POI_CATS.map(c => c[0]))
  const [nbValues, setNbValues] = useState<Record<string, number> | null>(null)
  const [bMode, setBMode] = useStored<BuildingMode>('3c.bmode', 'use')
  const [choro, setChoro] = useState<ChoroMode>('none')
  const [sel, setSel] = useState<{ kind: string; props: Any } | null>(null)
  const [quake, setQuake] = useState<Any>(null)
  const [focus, setFocus] = useState<[number, number] | [number, number, number] | null>(null)
  const [toast, setToast] = useState<string | null>(null)
  const [clock, setClock] = useState(new Date())

  const t = s.tenant
  const trafficLive = usePoll<Any>('/api/v1/data-status', t, 60000).data?.sources?.find((x: Any) => x.key === 'traffic_speed')?.state === 'canli'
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
  const roadEvents = usePoll<Any>(city()?.ui?.road_events && (layers.roadevents || view === 'traffic') ? '/api/v1/portal/road-events' : null, 'all', 60000).data
  const aircraft = usePoll<Any>(layers.aircraft ? '/api/v1/ext/aircraft' : null, 'all', 10000).data
  const airports = usePoll<Any>(hasAirports() && (layers.airports || view === 'airports') ? '/api/v1/portal/airports' : null, 'all', view === 'airports' ? 10000 : 60000).data
  const traffic = usePoll<Any>(layers.traffic ? '/api/v1/traffic/state' : null, t, 30000).data
  const [trafficPlan, setTrafficPlan] = useState<FC | null>(null)
  const airSat = usePoll<Any>(layers.airsat || view === 'mobility' || view === 'weather' ? '/api/v1/env/air?gas=NO2' : null, t, 1800000).data
  const heatMap = usePoll<Any>(layers.heat ? '/api/v1/env/heat' : null, t, 3600000).data
  const nightLights = usePoll<FC>(layers.ntl || view === 'infra' ? '/api/v1/ntl/cells' : null, t, 600000).data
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
    const on = () => { setView(toView(location.hash.slice(1))) }
    addEventListener('hashchange', on)
    return () => removeEventListener('hashchange', on)
  }, [])
  useEffect(() => applyBrand(), [])
  useEffect(() => { const i = setInterval(() => setClock(new Date()), 1000); return () => clearInterval(i) }, [])
  useEffect(() => { if (view === 'emergency' && !bySection()) setLayers(l => ({ ...l, coverage: true })) }, [view])
  useEffect(() => {
    if (view !== 'mgmt' && view !== 'tenders') setZoning(null)
    if (bySection()) {
      setLayers(l => sectionLayers(view, l))
      setChoro(c => (c === 'quake' && view !== 'emergency' ? 'none' : c))
      if (view === 'airports') setFocus([-73.6, 40.71, 9.6])
      return
    }
    // Bu ekranlarda kurum noktaları ve ihbarlar araçları ve şebekeleri örtmesin (katman panelinden geri açılabilir)
    if (view === 'infra') setLayers(l => ({ ...l, infra: true, works: true, ntl: true, poi: false, complaints: false }))
    if (view === 'ops') setLayers(l => ({ ...l, works: true, poi: false, complaints: false }))
    if (view === 'transit') setLayers(l => ({ ...l, transit: true, vehicles: true, poi: false, complaints: false }))
    if (view === 'performance') setLayers(l => ({ ...l, poi: false, complaints: false, vehicles: false, traffic: false, teams: false }))
    if (view === 'sensors') setLayers(l => ({ ...l, sensors: true, poi: false, complaints: false, vehicles: false }))
    if (view === 'grid') setLayers(l => ({ ...l, grid: true, poi: false, vehicles: false, traffic: false }))
  }, [view])
  const notify = (m: string) => { setToast(m); setTimeout(() => setToast(null), 4500) }
  const update = (patch: Partial<typeof s>) => { const n = { ...s, ...patch }; setSession(n); setS(n); setSel(null); setQuake(null) }
  const onQuake = (r: Any) => { setQuake(r); setChoro('quake') }

  const only = (k: 'assets' | 'vehicles' | 'poi', fc: FC | null | undefined) => fc ? (bySection() ? { ...fc, features: fc.features.filter(f => inSection(view, k, f.properties)) } : fc) : undefined
  const overlays = useMemo(() => ({
    districts: districts ?? undefined, neighborhoods: neighborhoods ?? undefined, assets: only('assets', assets),
    incidents: incidents.data ?? undefined, quakes: quakes ?? undefined,
    coverage: coverage ? { stations: coverage.stations, recommended: coverage.recommended_new_station } : undefined,
    quakeResult: quake, focus, complaints: complaints.data?.map, teams: teams.data ?? undefined, poi: only('poi', poi), nbValues, airports: airports?.map, roadEvents: roadEvents?.map,
    vehicles: only('vehicles', fleet), transitLines: transit?.lines, transitStops: transit?.stops, infra: infra ?? undefined, zoning: zoning ?? undefined, aircraft: aircraft ?? undefined, fires: fires ?? undefined, eonet: eonet ?? undefined,
    traffic: traffic ?? undefined, trafficPlan: trafficPlan ?? undefined, gridCells: gridCells ?? undefined, nightLights: nightLights ?? undefined, airSat: airSat?.zones, heat: heatMap?.cells, gridOfficers: gridOfficers ?? undefined, airSensors: sensorsAir.data?.sensors, poles: sensorsPoles.data?.poles,
    cameras: traffic && { type: 'FeatureCollection', features: traffic.cameras.map((k: Any) => ({ type: 'Feature', id: k.id, properties: k, geometry: { type: 'Point', coordinates: [k.lon, k.lat] } })) } as FC,
    works: ops && { type: 'FeatureCollection', features: [...ops.works.urgent, ...ops.works.planned, ...ops.works.permits].map((w: Any) => ({ type: 'Feature', id: w.id, properties: w, geometry: { type: 'Point', coordinates: [w.lon, w.lat] } })) } as FC,
  }), [view, airports, roadEvents, districts, neighborhoods, assets, incidents.data, quakes, coverage, quake, focus, complaints.data, teams.data, poi, nbValues, fleet, transit, infra, ops, zoning, aircraft, fires, eonet, traffic, trafficPlan, gridCells, nightLights, airSat, heatMap, gridOfficers, sensorsAir.data, sensorsPoles.data])

  return (
    <div className="app">
      <header className="top">
        <Brand />
        <div className="tenants" role="tablist">
          {TENANTS.filter(([id]) => !acct || acct.tenants.includes(id)).map(([id, name]) => <button key={id} className={t === id ? 'on' : ''} onClick={() => update({ tenant: id })}>{name}</button>)}
        </div>
        <div className="who">
          {acct ? <>
            {acct.roles.filter(r => r !== 'ekip').length > 1
              ? <select value={s.role} onChange={e => update({ role: e.target.value })} title={tr('Hesabınızdaki roller')}>{ROLES.filter(([k]) => acct.roles.includes(k)).map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select>
              : <span className="pill">{tr(ROLES.find(r => r[0] === s.role)?.[1] ?? s.role)}</span>}
            <span className="acct" title={acct.user}>{acct.name}</span>
            <button className="btn ghost" onClick={logout}>{tr('Çıkış')}</button>
          </> : <>
            <select value={s.role} onChange={e => update({ role: e.target.value })} title={tr('Rol (geliştirme kipi)')}>{ROLES.map(([k, v]) => <option key={k} value={k}>{tr(v)}</option>)}</select>
            <input value={s.user} onChange={e => update({ user: e.target.value })} title="Kullanıcı adı (geliştirme kipi; AUTH_MODE=oidc ile Keycloak girişi)" />
          </>}
        </div>
        <DataBadge tenant={t} />
        <select className="lang" value={lang} onChange={e => setLang(e.target.value as Locale)} title={tr('Dil')}>{(city()?.locales ?? ['tr', 'en']).map(l => <option key={l} value={l}>{{ tr: 'Türkçe', en: 'English', es: 'Español' }[l]}</option>)}</select>
        <span className="clock">{clock.toLocaleTimeString(bcp47(), { timeZone: tz() })}</span>
      </header>

      <nav className="rail">
        {views().map(([id, name, icon]) => (
          <button key={id} className={view === id ? 'on' : ''} onClick={() => setView(id)} title={tr(name)}>
            <span>{icon}</span><small>{tr(name)}</small>
            {id === 'approvals' && kpis.data?.approvals_pending > 0 && <em>{kpis.data.approvals_pending}</em>}
          </button>
        ))}
      </nav>

      <main className="stage">
        <MapView overlays={overlays} layers={layers} buildingMode={bMode} choro={choro} poiFilter={poiOn}
          onSelect={f => setSel(f)} infraNets={nets} tenantDistrict={TENANTS.find(x => x[0] === t)?.[2] ?? null} />
        <LayersButton layers={layers} setLayers={setLayers} trafficLive={trafficLive}>
          <h4>{tr('Bina rengi')}</h4>
          <div className="seg">{([['height', 'Yükseklik'], ['risk', 'Risk'], ['use', 'Kullanım']] as [BuildingMode, string][]).map(([k, l]) => <button key={k} className={bMode === k ? 'on' : ''} onClick={() => setBMode(k)}>{tr(l)}</button>)}</div>
          <Legend mode={bMode} />
          <h4>{tr('Mahalle renklendirme')}</h4>
          <select value={choro} onChange={e => setChoro(e.target.value as ChoroMode)}>{CHORO.map(([k, l]) => <option key={k} value={k} disabled={(k === 'quake' && !quake) || ((k === 'social' || k === 'score') && !nbValues)}>{tr(l)}</option>)}</select>
          {choro !== 'none' && <div className="ramp" data-mode={choro}><span>{tr('düşük')}</span><span>{tr('yüksek')}</span></div>}
        </LayersButton>
        {(layers.vehicles || layers.poi) && <LegendChip>
          {layers.vehicles && <><h4>{tr('Canlı araçlar')}</h4><ul className="legend-list">{VEHICLE_KINDS.filter(([k]) => !bySection() || inSection(view, 'vehicles', { kind: k })).map(([k, l, c]) => <li key={k}><i className="blink" style={{ background: c, borderRadius: '50%', boxShadow: `0 0 6px ${c}` }} />{l} <small>{fleet?.summary?.find((x: Any) => x.kind === k)?.total ?? ''}</small></li>)}</ul></>}
          {layers.poi && <><h4>{tr('Kurumlar')}</h4><ul className="legend-list poi-legend">{POI_CATS.filter(([k]) => !bySection() || inSection(view, 'poi', { category: k })).map(([k, l, c]) => (
            <li key={k}><label><input type="checkbox" checked={poiOn.includes(k)} onChange={e => setPoiOn(e.target.checked ? [...poiOn, k] : poiOn.filter(x => x !== k))} /><i style={{ background: c, borderRadius: '50%' }} />{l} <small>{poi ? poi.features.filter(f => f.properties.category === k).length : ''}</small></label></li>
          ))}</ul></>}
        </LegendChip>}
        <Detail sel={sel} onClose={() => setSel(null)} />
        {city()?.brand?.notice && <div className="app-notice">{city()!.brand!.notice}</div>}
        {toast && <div className="toast">{toast}</div>}
      </main>

      <aside className="panel">
        <h2>{tr(views().find(v => v[0] === view)![1])} <small>{TENANTS.find(x => x[0] === t)?.[1]}</small></h2>
        {view === 'command' && <Command tenant={t} kpis={kpis.data} assets={assets} incidents={incidents.data} go={v => setView(toView(v))} focus={setFocus} />}
        {view === 'grid' && <Grid tenant={t} cells={gridCells} officers={gridOfficers} focus={setFocus} />}
        {view === 'performance' && <Performance tenant={t} neighborhoods={neighborhoods} focus={setFocus} onValues={v => { setNbValues(v); if (v) setChoro('score'); else setChoro(c => (c === 'score' ? 'none' : c)) }} />}
        {view === 'sensors' && <Sensors air={sensorsAir.data} poles={sensorsPoles.data} reload={() => { sensorsAir.reload(); sensorsPoles.reload() }} focus={setFocus} notify={notify} />}
        {view === 'citizen' && <CitizenApp tenant={t} notify={notify} />}
        {view === 'decision' && <Decision tenant={t} go={v => setView(toView(v))} />}
        {(view === 'mgmt' || view === 'tenders') && <Mgmt initial={view === 'tenders' ? 'tenders' : 'assistant'} tenant={t} go={v => setView(toView(v))} focus={setFocus} onZoning={setZoning} />}
        {view === 'transit' && <Transit tenant={t} fleet={fleet} lines={transit?.lines} focus={setFocus} />}
        {view === 'traffic' && roadEvents && <RoadEvents data={roadEvents} focus={setFocus} />}
        {view === 'airports' && <Airports data={airports} focus={setFocus} />}
        {view === 'infra' && <Infra tenant={t} nets={nets} setNets={setNets} infra={infra} focus={setFocus} />}
        {view === 'ops' && <Ops tenant={t} fleet={fleet} focus={setFocus} />}
        {view === 'water' && <Water tenant={t} focus={setFocus} notify={notify} />}
        {(view === 'mobility' || view === 'weather' || view === 'traffic') && <Mobility key={view} part={view === 'mobility' ? undefined : view} tenant={t} notify={notify} onPlan={setTrafficPlan} focus={setFocus} />}
        {view === 'emergency' && <Emergency tenant={t} incidents={incidents.data} reloadIncidents={incidents.reload} quakes={quakes} coverage={coverage} onQuake={onQuake} focus={setFocus} notify={notify} />}
        {view === 'complaints' && <Complaints tenant={t} live={complaintsLive} data={complaints.data} reload={complaints.reload} teams={teams.data} reloadTeams={teams.reload} neighborhoods={neighborhoods} focus={setFocus} notify={notify} />}
        {view === 'field' && <Field teams={teams.data} focus={setFocus} />}
        {view === 'social' && <Social tenant={t} role={s.role} neighborhoods={neighborhoods} onValues={v => { setNbValues(v); if (v) setChoro('social'); else setChoro(c => (c === 'social' ? 'none' : c)) }} focus={setFocus} go={v => setView(toView(v))} notify={notify} />}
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
