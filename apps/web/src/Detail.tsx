// Haritada tıklanan varlığın ayrıntı paneli: NGSI-LD kimliği, son değerler, zaman serisi.
import { useEffect, useState } from 'react'
import { api, blobUrl, type Any } from './api'
import { LineChart } from './charts'
import { n0, n1 } from './format'
import { BUILDING_USE, POI_CATS, RISK } from './MapView'
import { Mock } from './ui'

const parse = (v: unknown) => (typeof v === 'string' ? (() => { try { return JSON.parse(v) } catch { return v } })() : v)
const ATTR_TR: Record<string, [string, string]> = {
  pm10: ['PM10', 'µg/m³'], pm25: ['PM2.5', 'µg/m³'], no2: ['NO₂', 'µg/m³'], o3: ['O₃', 'µg/m³'], volume: ['Hacim', 'araç/sa'],
  delay: ['Gecikme', 'sn'], flow: ['Debi', 'm³/sa'], pressure: ['Basınç', 'bar'], level_pct: ['Doluluk', '%'],
}
const TYPE_TR: Record<string, string> = {
  AirQualityObserved: 'Hava kalitesi istasyonu', TrafficFlowObserved: 'Sinyalize kavşak', WaterNetwork: 'Su dağıtım bölgesi (DMA)',
  Tank: 'Su deposu', FireStation: 'İtfaiye istasyonu', AssemblyArea: 'Afet toplanma alanı',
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
    <figure key={meta.id}><img src={url} alt="Kapatma fotoğrafı" /><figcaption>{new Date(meta.taken_at).toLocaleString('tr-TR')} · kayda {meta.distance_m} m · SHA-256 {meta.sha256.slice(0, 10)}…</figcaption></figure>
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
          <code className="urn">{p.id}</code>
          <div className="vals">{Object.entries(values).map(([k, v]) => (
            <div key={k}><span>{ATTR_TR[k]?.[0] ?? k}</span><b>{n1(v)}</b><small>{ATTR_TR[k]?.[1]}</small></div>
          ))}</div>
          {p.status && <p>Durum: <b>{p.status.label}</b></p>}
          {series.length > 0 && <LineChart series={series} unit={ATTR_TR[mainAttr]?.[1]} height={150} />}
          {p.props && <dl>{Object.entries(p.props).filter(([, v]) => typeof v !== 'object').map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl>}
        </>
      )}
      {sel.kind === 'incident' && (
        <><small className="kind">Olay {p.is_mock && <Mock />}</small><h3>{p.title}</h3><code className="urn">{p.id}</code>
          <p>{p.description}</p><p>Aşama: <b>{p.state_tr}</b> · Şiddet {p.severity}/4 · Atanan: {(p.assignees ?? []).join(', ')}</p></>
      )}
      {sel.kind === 'neighborhood' && (
        <><small className="kind">Mahalle (gerçek sınır, Overture/OSM)</small><h3>{p.name}</h3><code className="urn">{p.id}</code>
          <div className="vals">
            <div><span>Nüfus</span><b>{n0(p.population)}</b><small><Mock /></small></div>
            <div><span>Alan</span><b>{n1(p.area_km2)}</b><small>km²</small></div>
            <div><span>Bina</span><b>{n0(p.buildings)}</b><small>gerçek</small></div>
            <div><span>Riskli yapı payı</span><b>%{n0((p.risky_share ?? 0) * 100)}</b><small><Mock /></small></div>
          </div></>
      )}
      {sel.kind === 'building' && (
        <><small className="kind">Bina (Overture/OSM)</small><h3>{BUILDING_USE.find(b => b[0] === p.class)?.[1] ?? 'Bina'}</h3>
          <p>Yükseklik: <b>{n1(p.h)} m</b> {p.est ? '(taban alanından tahmin)' : '(OSM kaydı)'}</p>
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
      {sel.kind === 'quake' && (
        <><small className="kind">Deprem · {p.source === 'afad' ? 'AFAD (gerçek)' : <Mock />}</small><h3>M{n1(p.magnitude)} · {p.location}</h3>
          <p>Derinlik {n1(p.depth_km)} km</p></>
      )}
    </aside>
  )
}
