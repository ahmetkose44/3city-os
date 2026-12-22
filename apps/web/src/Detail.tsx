// Haritada tıklanan varlığın ayrıntı paneli: NGSI-LD kimliği, son değerler, zaman serisi.
import { useEffect, useState } from 'react'
import { bcp47, city } from './i18n'
import { api, blobUrl, type Any } from './api'
import { LineChart } from './charts'
import { n0, n1 } from './format'
import { quantity } from './units'
import { BUILDING_USE, POI_CATS, RISK, VEHICLE_KINDS } from './MapView'
import { Mock } from './ui'

const parse = (v: unknown) => (typeof v === 'string' ? (() => { try { return JSON.parse(v) } catch { return v } })() : v)
const ATTR_TR: Record<string, [string, string]> = {
  pm10: ['PM10', 'µg/m³'], pm25: ['PM2.5', 'µg/m³'], no2: ['NO₂', 'µg/m³'], o3: ['O₃', 'µg/m³'], volume: ['Hacim', 'araç/sa'],
  delay: ['Gecikme', 'sn'], flow: ['Debi', 'm³/sa'], pressure: ['Basınç', 'bar'], level_pct: ['Doluluk', '%'],
}
// Örnek varlıkların kimliği Malatya kurulumundan kalma "malatya" ve "maski" adını taşır; başka şehirde o şehrin adı görünür
const urn = (id: unknown) => { const c = city()?.id; return c && c !== 'malatya' ? String(id).replace(/:(malatya|maski):/, `:${c}:`) : String(id) }
const TYPE_TR: Record<string, string> = {
  AirQualityObserved: 'Hava kalitesi istasyonu', TrafficFlowObserved: 'Sinyalize kavşak', WaterNetwork: 'Su dağıtım bölgesi (DMA)',
  Tank: 'Su deposu', FireStation: 'İtfaiye istasyonu', AssemblyArea: 'Afet toplanma alanı',
}

function GridCell({ id }: { id: string }) {
  const [c, setC] = useState<Any>(null)
  useEffect(() => { api.get<Any>(`/api/v1/grid/cells/${id}`).then(setC).catch(() => setC(null)) }, [id])
  if (!c) return <><small className="kind">Grid hücresi</small><h3>{id.startsWith('U-') ? '' : id}</h3></>
  return <>
    <small className="kind">Grid hücresi · {c.neighborhood} <Mock /></small><h3>{String(c.id).startsWith('U-') ? c.neighborhood : c.id}</h3>
    <p>{c.officer} · {n0(c.buildings)} bina · yaklaşık {n0(c.population_est)} kişi</p>
    <div className="vals">
      <div><span>Son devriye</span><b>{c.hours_since == null ? '—' : n1(c.hours_since)}</b><small>saat önce</small></div>
      <div><span>Açık iş</span><b>{c.open}</b><small>{c.overdue ? `${c.overdue} gecikmiş` : 'gecikme yok'}</small></div>
      <div><span>24 sa devriye</span><b>{c.patrols_24h}</b><small>kez</small></div>
      <div><span>Teyit bekleyen</span><b>{c.pending_verify}</b><small>iş</small></div>
    </div>
    {c.by_category_30d.length > 0 && <p><small>Son 30 gün: {c.by_category_30d.map((k: Any) => `${k.category_tr} ${k.n}`).join(' · ')}</small></p>}
  </>
}

function ProofPhotos({ id }: { id: string }) {
  const [ph, setPh] = useState<{ url: string; meta: Any }[]>([])
  useEffect(() => {
    let urls: string[] = []
    api.get<Any[]>(`/api/v1/complaints/${id}/photos`).then(async list => {
      const out = await Promise.all(list.map(async m => ({ url: await blobUrl(`/api/v1/complaints/${id}/photos/${m.id}`), meta: m })))
      urls = out.map(o => o.url); setPh(out)
    }).catch(() => setPh([]))
    return () => urls.forEach(u => URL.revokeObjectURL(u))
  }, [id])
  return <div className="proof">{ph.map(({ url, meta }) => (
    <figure key={meta.id}><img src={url} alt="Kapatma fotoğrafı" /><figcaption>{new Date(meta.taken_at).toLocaleString(bcp47())} · kayda {meta.distance_m} m · SHA-256 {meta.sha256.slice(0, 10)}…</figcaption></figure>
  ))}</div>
}

export default function Detail({ sel, onClose }: { sel: { kind: string; props: Any } | null; onClose: () => void }) {
  const [series, setSeries] = useState<Any[]>([])
  const p = sel ? Object.fromEntries(Object.entries(sel.props).map(([k, v]) => [k, parse(v)])) : null
  const values: Record<string, number> = p?.values ?? {}
  const mainAttr = Object.keys(values)[0]
  useEffect(() => {
    setSeries([])
    if (sel?.kind !== 'asset' || !mainAttr) return
    api.get<Any>(`/api/v1/timeseries?entity=${encodeURIComponent(p!.id)}&attr=${mainAttr}&hours=24`).then(r => setSeries([{ name: ATTR_TR[mainAttr]?.[0] ?? mainAttr, points: r.points }]))
  }, [sel?.props.id, mainAttr]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!sel || !p) return null
  return (
    <aside className="detail">
      <button className="close" onClick={onClose} aria-label="Kapat">×</button>
      {sel.kind === 'asset' && (
        <>
          <small className="kind">{TYPE_TR[p.type] ?? p.type} {p.is_mock && <Mock />}</small>
          <h3>{p.name}</h3>
          <code className="urn">{urn(p.id)}</code>
          <div className="vals">{Object.entries(values).map(([k, v]) => (
            <div key={k}><span>{ATTR_TR[k]?.[0] ?? k}</span><b>{n1(v)}</b><small>{ATTR_TR[k]?.[1]}</small></div>
          ))}</div>
          {p.status && <p>Durum: <b>{p.status.label}</b></p>}
          {series.length > 0 && <LineChart series={series} unit={ATTR_TR[mainAttr]?.[1]} height={150} />}
          {p.props && <dl>{Object.entries(p.props).filter(([, v]) => typeof v !== 'object').map(([k, v]) => <div key={k}><dt>{k.replace(/_/g, ' ')}</dt><dd>{String(v)}</dd></div>)}</dl>}
        </>
      )}
      {sel.kind === 'incident' && (
        <><small className="kind">Olay {p.is_mock && <Mock />}</small><h3>{p.title}</h3><code className="urn">{urn(p.id)}</code>
          <p>{p.description}</p><p>Aşama: <b>{p.state_tr}</b> · Şiddet {p.severity}/4 · Atanan: {(p.assignees ?? []).join(', ')}</p></>
      )}
      {sel.kind === 'neighborhood' && (
        <><small className="kind">Mahalle (gerçek sınır, Overture/OSM)</small><h3>{p.name}</h3><code className="urn">{urn(p.id)}</code>
          {p.includes && <p><small>İçindeki semtler: {p.includes}</small></p>}
          <div className="vals">
            <div><span>Nüfus</span><b>{n0(p.population)}</b><small><Mock /></small></div>
            <Val label="Alan" v={p.area_km2} unit="km²" digits={1} />
            <div><span>Bina</span><b>{n0(p.buildings)}</b><small>gerçek</small></div>
            <div><span>Riskli yapı payı</span><b>%{n0((p.risky_share ?? 0) * 100)}</b><small><Mock /></small></div>
          </div></>
      )}
      {sel.kind === 'building' && (
        <><small className="kind">Bina (Overture/OSM)</small><h3>{p.name ?? BUILDING_USE.find(b => b[0] === p.class)?.[1] ?? 'Bina'}</h3>
          <p>Yükseklik: <b>{n1(p.h)} m</b> {p.lidar ? '(lazerle ölçüldü, USGS 2014)' : p.est ? '(taban alanından tahmin)' : '(OSM kaydı)'}</p>
          {p.roof && <p>Çatı: <b>{p.roof}</b></p>}
          <p>Risk sınıfı: <b>{RISK.find(r => r[0] === p.risk)?.[1]}</b> <Mock /></p>
          <p className="note">Üretimde yapı envanteri, ruhsat yılı ve BIM/IFC modeli bu kayda bağlanacak.</p></>
      )}
      {sel.kind === 'complaint' && (
        <><small className="kind">İhbar / şikâyet {p.is_mock && <Mock />}</small><h3>{p.id} · {p.category_tr ?? p.category}</h3>
          <p>{p.description}</p><p>Durum: <b>{p.status_tr ?? p.status}</b>{p.team && <> · Ekip: <b>{p.team}</b></>}</p>
          <p>{p.neighborhood} · {p.channel_tr ?? p.channel} · sorumlu {p.tenant_id}</p>
          {p.sla_breached && <p className="lv-crit">Hedef çözüm süresi aşıldı</p>}
          {p.photos > 0 && <ProofPhotos id={p.id} />}</>
      )}
      {sel.kind === 'poi' && (
        <><small className="kind">Kurum noktası · Overture / OSM (gerçek)</small><h3>{p.name || 'Adsız'}</h3>
          <p>{POI_CATS.find(c => c[0] === p.category)?.[1] ?? p.category}</p></>
      )}
      {sel.kind === 'team' && (
        <><small className="kind">Saha ekibi {p.is_mock && <Mock />}</small><h3>{p.name}</h3>
          <p>Durum: <b>{({ available: 'Müsait', en_route: 'Yolda', on_site: 'Sahada', off_duty: 'Mesai dışı' } as Record<string, string>)[p.status] ?? p.status}</b></p>
          <p>{p.active} aktif iş · son 24 saatte {p.done_24h} çözüm</p>{p.current_job && <p>Şu anki iş: {p.current_job}</p>}</>
      )}
      {sel.kind === 'vehicle' && (() => {
        const k = VEHICLE_KINDS.find(v => v[0] === p.kind)
        const tr = p.kind === 'tram' || p.kind === 'bus'
        return <><small className="kind" style={{ color: k?.[2] }}>● {k?.[1]} {p.is_mock && <Mock />}</small><h3>{p.name}</h3>
          <code className="urn">{p.id} · {p.plate}</code>
          {tr && <p>Hat: <b>{p.line_name}</b></p>}
          <div className="vals">
            <div><span>Durum</span><b style={{ fontSize: 14 }}>{p.status}</b><small /></div>
            <Val label="Hız" v={p.speed_kmh} unit="km/sa" />
            {tr && <div><span>Doluluk</span><b>%{n0(p.load_pct)}</b><small /></div>}
            {tr && <div><span>Gecikme</span><b>{n1(p.delay_min)}</b><small>dk</small></div>}
            {p.kind === 'tuzlama' && <div><span>Kalan tuz</span><b>{n1(p.salt_t)}</b><small>ton</small></div>}
            <Val label="Bugün" v={p.km_today} unit="km" digits={1} />
            {p.fuel_pct != null && <div><span>Yakıt</span><b>%{n0(p.fuel_pct)}</b><small /></div>}
          </div>
          {p.next_stop && <p>Sonraki durak: <b>{p.next_stop}</b></p>}
          <p className="note">Konum 3 saniyede bir yenilenir. Gerçek kurulumda araç takip (GPS/AVL) ve toplu taşımada GTFS-Realtime akışından gelir.</p></>
      })()}
      {sel.kind === 'work' && (
        <><small className="kind">{({ urgent: 'Ani tamirat', planned: 'Planlı yol çalışması', permit: 'AYKOME kazı izni' } as Record<string, string>)[p.kind]} {p.is_mock && <Mock />}</small>
          <h3>{p.work}</h3><code className="urn">{urn(p.id)}</code>
          <p>{p.road_name} · {p.owner_org}</p><p>{p.starts_on} → {p.ends_on}{p.kind !== 'permit' && <> · ilerleme <b>%{n0(p.progress * 100)}</b></>}</p></>
      )}
      {sel.kind === 'transit-line' && (
        <><small className="kind">Toplu taşıma hattı {p.is_mock ? <Mock /> : '(güzergâh gerçek, OSM)'}</small><h3 style={{ color: p.color }}>{p.name}</h3>
          <p>{n1(p.km)} km · {p.vehicles} araç · ortalama gecikme {n1(p.avg_delay_min)} dk · doluluk %{n0(p.avg_load_pct)}</p></>
      )}
      {sel.kind === 'transit-stop' && <><small className="kind">Durak</small><h3>{p.name || 'Durak'}</h3><p>{p.line_id} hattı</p></>}
      {(sel.kind === 'infra-point' || sel.kind === 'infra-line') && (
        <><small className="kind">Altyapı · OpenStreetMap (gerçek)</small><h3>{p.name || 'Adsız tesis'}</h3><code className="urn">{p.kind}</code></>
      )}
      {sel.kind === 'zoning' && <><small className="kind">İmar denetimi <Mock /></small><h3>{p.title}</h3><p>Uydu/drone değişim tespiti; saha kontrolü bekliyor.</p></>}
      {sel.kind === 'aircraft' && (
        <><small className="kind">Uçak · {p.country ? 'OpenSky' : 'adsb.lol'} ADS-B {String(p.id).startsWith('mock') && <Mock />}</small><h3>✈ {p.callsign}</h3><code className="urn">ICAO24 {p.id} · {p.country ?? [p.model, p.registration].filter(Boolean).join(' · ')}</code>
          <div className="vals"><Val label="İrtifa" v={p.alt_m} unit="m" /><Val label="Hız" v={p.speed_kmh} unit="km/sa" />
            <div><span>Yön</span><b>{n0(p.heading)}°</b><small /></div><Val label="Dikey" v={p.vrate_ms} unit="m/sn" digits={1} /></div>
          {p.approach && <p><b>{p.approach}</b></p>}</>
      )}
      {sel.kind === 'airport' && <><small className="kind">Havaalanı · FAA</small><h3>{p.name}</h3><code className="urn">{p.icao ?? p.code}</code></>}
      {sel.kind === 'fire' && (
        <><small className="kind">Aktif yangın noktası · NASA FIRMS {String(p.id).startsWith('mf') && <Mock />}</small><h3>{p.acq}</h3>
          <p>Işınım gücü <b>{n1(p.frp_mw)} MW</b> · güven {p.confidence} · {p.daynight === 'D' ? 'gündüz' : 'gece'} geçişi</p>
          <p className="note">Uydu 375 m çözünürlükte ısı anomalisi görür; anız ve tarla yakma da çıkar. İtfaiye ihbar kaydıyla karşılaştırın.</p></>
      )}
      {sel.kind === 'eonet' && <><small className="kind">NASA EONET doğal olay</small><h3>{p.title}</h3><p>{p.category}</p>{p.link && <p><a href={p.link} target="_blank" rel="noreferrer">Kaynak</a></p>}</>}
      {sel.kind === 'traffic' && (<><small className="kind">Yol yükü · {p.measured ? 'kamera ölçümü' : String(p.source ?? '').startsWith('tomtom') ? `TomTom canlı hız, güven %${Math.round(Number(p.confidence ?? 0) * 100)}` : 'tahmini'} {!String(p.source ?? '').startsWith('tomtom') && <Mock />}</small><h3>{p.name}</h3>
        <p>Yük oranı %{Math.round(Number(p.x) * 100)} · ortalama {p.speed_kmh} km/sa{p.sensitive ? ` · ${p.sensitive === 'okul' ? 'okul bölgesi' : 'mahalle içi'}` : ''}</p>
        <p className="note">Öneriler ve “ne olur” denemesi: Hava ve trafik ekranı, Akıllı yönlendirme.</p></>)}
      {sel.kind === 'grid-cell' && <GridCell id={p.id} />}
      {sel.kind === 'grid-officer' && <><small className="kind">Grid görevlisi <Mock /></small><h3>{p.name}</h3>
        <p>{p.id} · {p.cells} hücreden sorumlu · {p.status === 'off_duty' ? 'mesai dışı' : p.current_cell ? `${p.current_cell} hücresinde devriyede` : 'görevde'}</p></>}
      {sel.kind === 'camera' && <><small className="kind">Kavşak kamerası <Mock /></small><h3>{p.name}</h3><p>{p.id} · kol bazında araç sınıfı, kuyruk ve doluluk, 60 sn'de bir</p></>}
      {(sel.kind === 'traffic-plan' || sel.kind === 'traffic-plan-corridor') && <><small className="kind">Seçili öneri</small><h3>{p.role === 'corridor' ? 'Sıkışık koridor' : 'Önerilen alternatif'}</h3><p>{p.name}</p></>}
      {sel.kind === 'quake' && (
        <><small className="kind">Deprem · {p.source === 'afad' ? 'AFAD (gerçek)' : p.source === 'usgs' ? 'USGS (gerçek)' : <Mock />}</small><h3>M{n1(p.magnitude)} · {p.location}</h3>
          <p>Derinlik {n1(p.depth_km)} km</p></>
      )}
    </aside>
  )
}

/** Değer kutusu; ölçü birimi şehir paketine göre (km ya da mil) */
function Val({ label, v, unit, digits = 0 }: { label: string; v: number | null | undefined; unit: string; digits?: 0 | 1 }) {
  const [x, u] = quantity(v, unit, digits)
  return <div><span>{label}</span><b>{digits ? n1(x) : n0(x)}</b><small>{u}</small></div>
}
