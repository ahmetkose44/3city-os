import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import { Bars, LineChart, SERIES } from '../charts'
import { n0, n1 } from '../format'
import { usePoll } from '../hooks'
import { city, metro } from '../i18n'
import { Kpi, Mock, Pill, Section } from '../ui'

export default function Command({ tenant, kpis, assets, incidents, go, focus }: {
  tenant: string; kpis: Any; assets: FC | null; incidents: FC | null; go: (v: string) => void; focus: (c: [number, number]) => void
}) {
  const aq = (assets?.features ?? []).filter(f => f.properties.type === 'AirQualityObserved')
  const [series, setSeries] = useState<Any[]>([])
  useEffect(() => {
    Promise.all(aq.slice(0, 6).map(f => api.get<Any>(`/api/v1/timeseries?entity=${encodeURIComponent(f.properties.id)}&attr=pm10&hours=24`)
      .then(r => ({ name: f.properties.name.replace('Hava istasyonu ', ''), points: r.points }))))
      .then(setSeries).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenant, aq.length])
  const cmp = useCompare(tenant)
  const brain = useBrain(tenant)

  if (!kpis) return <div className="empty">Yükleniyor…</div>
  const air = kpis.air_worst
  return (
    <>
      <div className="kpis">
        <Kpi label="Nüfus (kapsam)" value={n0(kpis.population)} sub={<>{n0(kpis.buildings)} bina · <Mock /></>} />
        <Kpi label="Açık olay" value={kpis.incidents_open} level={kpis.incidents_critical ? 'crit' : 'ok'} sub={`${kpis.incidents_critical} kritik`} onClick={() => go('emergency')} />
        <Kpi label="En kötü hava" value={air ? `${air.pm10}` : '—'} level={air?.level} sub={air ? `PM10 µg/m³ · ${air.label} · ${air.name.replace('Hava istasyonu ', '')}` : ''} onClick={() => go('weather')} />
        <Kpi label="Ort. kavşak gecikmesi" value={`${n1(kpis.traffic_avg_delay_s)} sn`} sub="araç başına, anlık" onClick={() => go('mobility')} />
        <Kpi label="Su girişi" value={`${n0(kpis.water_inflow_m3_h)}`} sub="m³/sa, 5 DMA toplamı" onClick={() => go('water')} />
        <Kpi label="Deprem (24 sa)" value={kpis.quakes_24h} sub={<>en büyük M{n1(kpis.quake_max_24h)} · {kpis.quake_source === 'afad' ? 'AFAD (gerçek)' : <Mock />}</>} onClick={() => go('emergency')} />
        <Kpi label="Açık ihbar / şikâyet" value={n0(kpis.complaints_open)} level={kpis.complaints_overdue ? 'warn' : 'ok'} sub={`${n0(kpis.complaints_overdue)} süresi geçmiş`} onClick={() => go('complaints')} />
        <Kpi label="Medya (24 sa)" value={n0(kpis.media_24h)} sub={`${n0(kpis.media_negative_24h)} olumsuz paylaşım`} level={kpis.media_negative_24h ? 'warn' : undefined} onClick={() => go('media')} />
        <Kpi label="Bekleyen onay" value={kpis.approvals_pending} level={kpis.approvals_pending ? 'warn' : undefined} sub="iki aşamalı onay" onClick={() => go('approvals')} />
      </div>

      {brain && <Section title="Kent beyni" right={<Mock />} note="Pekin'in kent beyni yaklaşımı: grid, tek şikâyet hattı, sensör ağı ve akıllı direkler tek ekranda; her kutu ilgili ekrana götürür.">
        <div className="kpis">
          <Kpi label="Grid devriye kapsaması" value={`%${brain.grid.coverage_24h}`} sub={`${brain.grid.states.alert} hücre uyarıda · ${brain.grid.pending_verify} iş teyit bekliyor`} level={brain.grid.coverage_24h >= 90 ? 'ok' : 'warn'} onClick={() => go('grid')} />
          <Kpi label="Mahalle karnesi" value={brain.perf.city.score ?? '—'} sub={`şehir ortalaması · en geride ${brain.perf.worst?.name ?? '—'} (${brain.perf.worst?.score ?? '—'})`} level={brain.perf.city.score >= 75 ? 'ok' : 'warn'} onClick={() => go('performance')} />
          <Kpi label="Hava sıcak noktası" value={n0(brain.air.hotspots.filter((h: Any) => h.status === 'open').length)} sub={`şehir PM2.5 medyanı ${brain.air.city_median ?? '—'} µg/m³`} level={brain.air.hotspots.some((h: Any) => h.status === 'open') ? 'crit' : 'ok'} onClick={() => go('sensors')} />
          <Kpi label="Akıllı direk" value={`${brain.poles.on}/${brain.poles.poles.features.length}`} sub={`${brain.poles.events.filter((e: Any) => e.status === 'open' && e.kind === 'sos').length} acil çağrı · %${brain.poles.saving_pct} enerji tasarrufu`} level={brain.poles.events.some((e: Any) => e.status === 'open' && e.kind === 'sos') ? 'crit' : 'ok'} onClick={() => go('sensors')} />
          <Kpi label="Vatandaşın bulduğu / görevlinin bulduğu" value={`%${100 - brain.grid.proactive_share} / %${brain.grid.proactive_share}`} sub="son 24 saatteki yeni kayıtlar" onClick={() => go('grid')} />
        </div>
      </Section>}

      <Section title="Uyarılar ve aktif olaylar" right={<button className="link" onClick={() => go('emergency')}>Tümü →</button>}>
        <ul className="alerts">
          {(incidents?.features ?? []).filter(f => f.properties.state !== 'closed').map(f => (
            <li key={f.properties.id} onClick={() => focus(f.geometry.coordinates)}>
              <Pill level={f.properties.severity >= 3 ? 'crit' : 'warn'}>{f.properties.state_tr}</Pill>
              <div><b>{f.properties.title}</b><small>{f.properties.description} · {f.properties.age_min} dk önce</small></div>
            </li>
          ))}
          {aq.filter(f => f.properties.status?.level !== 'ok').map(f => (
            <li key={f.properties.id} onClick={() => focus(f.geometry.coordinates)}>
              <Pill level={f.properties.status.level}>PM10</Pill>
              <div><b>{f.properties.name}: {n0(f.properties.values.pm10)} µg/m³</b><small>HKİ {f.properties.status.label} · <Mock /></small></div>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="PM10, son 24 saat" right={<Mock />} note="Kesikli çizgi: HKİ 'İyi' üst sınırı (50 µg/m³). Grafiğin üzerinde gezinerek saat saat değerleri görün.">
        <LineChart series={series} unit="µg/m³" thresholds={[{ v: 50, label: 'HKİ İyi sınırı' }]} />
      </Section>

      {cmp && (
        <Section title={cmp.length === 2 ? `İlçe karşılaştırması: ${cmp[0].name} ve ${cmp[1].name}` : 'İlçe karşılaştırması'} note="Nüfus ve risk sınıfları temsili dağıtımdır; bina sayısı gerçek (Overture/OSM).">
          <table className="cmp">
            <thead><tr><th />{cmp.map(c => <th key={c.name}><i style={{ background: c.color }} />{c.name}</th>)}</tr></thead>
            <tbody>
              {([['Kentsel nüfus', k => n0(k.population)], ['Bina sayısı', k => n0(k.buildings)], ['Açık olay', k => k.incidents_open],
                ['En kötü PM10', k => k.air_worst?.pm10 ?? '—'], ['Ort. kavşak gecikmesi (sn)', k => n1(k.traffic_avg_delay_s)]] as [string, (k: Any) => string | number][])
                .map(([l, f]) => <tr key={l}><td>{l}</td>{cmp.map(c => <td key={c.name}>{f(c.k)}</td>)}</tr>)}
            </tbody>
          </table>
          <Bars rows={cmp.map(c => ({ label: c.name, value: c.k.population, color: c.color }))} format={n0} unit="kişi" />
        </Section>
      )}
    </>
  )
}

// Üst idare ekranında alt belediyelerin karşılaştırması; sütunlar şehir paketinden
function useCompare(tenant: string) {
  const [d, setD] = useState<{ name: string; color: string; k: Any }[] | null>(null)
  useEffect(() => {
    if (tenant !== metro()) { setD(null); return }
    const L = city()?.tenants.filter(t => t.kind !== 'metropolitan').map(t => ({ id: t.id, name: t.short_name }))
      ?? [{ id: 'battalgazi', name: 'Battalgazi' }, { id: 'yesilyurt', name: 'Yeşilyurt' }]
    Promise.all(L.map(t => api.get<Any>('/api/v1/kpis', t.id)))
      .then(r => setD(r.map((k, n) => ({ name: L[n].name, color: SERIES[(n + 1) % SERIES.length], k })))).catch(() => setD(null))
  }, [tenant])
  return d
}

export function useKpis(tenant: string) {
  return usePoll<Any>('/api/v1/kpis', tenant, 30000)
}

// Kent beyni: grid, mahalle karnesi, mikro sensörler ve akıllı direklerin özeti (60 sn'de bir)
function useBrain(tenant: string) {
  const [d, setD] = useState<Any>(null)
  useEffect(() => {
    let on = true
    const load = () => Promise.all(['/api/v1/grid/summary', '/api/v1/performance/neighborhoods', '/api/v1/sensors/air', '/api/v1/sensors/poles'].map(u => api.get<Any>(u)))
      .then(([grid, perf, air, poles]) => {
        const scored = perf.neighborhoods.filter((o: Any) => o.score != null)
        if (on) setD({ grid, perf: { ...perf, worst: scored[scored.length - 1] }, air, poles })
      }).catch(() => {})
    load(); const i = setInterval(load, 60000)
    return () => { on = false; clearInterval(i) }
  }, [tenant])
  return d
}
