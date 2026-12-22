import { useState } from 'react'
import { api, type Any, type FC } from '../api'
import { Bars } from '../charts'
import { dt, n0, n1 } from '../format'
import { usePoll } from '../hooks'
import { Mock, Pill, Section } from '../ui'
import { HazardCards } from './LiveUS'

const STEPS = ['Tespit', 'Doğrulandı', 'Atandı', 'Müdahalede', 'Kapandı']

export default function Emergency({ tenant, incidents, reloadIncidents, quakes, coverage, onQuake, focus, notify }: {
  tenant: string; incidents: FC | null; reloadIncidents: () => void; quakes: FC | null; coverage: Any
  onQuake: (r: Any) => void; focus: (c: [number, number]) => void; notify: (m: string) => void
}) {
  const faults = usePoll<Any>('/api/v1/emergency/faults', 'static', 0).data
  const [M, setM] = useState(7.0)
  const [fault, setFault] = useState('puturge')
  const [q, setQ] = useState<Any>(null)
  const [busy, setBusy] = useState(false)
  const [sugg, setSugg] = useState<Record<string, Any[]>>({})

  const run = async () => {
    setBusy(true)
    try { const r = await api.post<Any>('/api/v1/emergency/quake-scenario', { magnitude: M, fault }); setQ(r); onQuake(r) }
    catch (e) { notify((e as Error).message) } finally { setBusy(false) }
  }
  const advance = async (id: string) => {
    try { await api.post(`/api/v1/emergency/incidents/${encodeURIComponent(id)}/advance`); reloadIncidents() } catch (e) { notify((e as Error).message) }
  }
  const suggest = async (id: string) => {
    const r = await api.get<Any>(`/api/v1/emergency/incidents/${encodeURIComponent(id)}/dispatch-suggestion`)
    setSugg(s => ({ ...s, [id]: r.suggestions }))
  }
  const dispatch = async (id: string, unit: Any) => {
    try {
      const r = await api.post<Any>('/api/v1/actions', { action: 'dispatch', target: id, params: { unit: unit.name }, reason: `En yakın istasyon, tahmini varış ${n1(unit.eta_min)} dk` })
      notify(r.message)
    } catch (e) { notify((e as Error).message) }
  }

  return (
    <>
      <Section title="Aktif olaylar" right={<Mock />}>
        <ul className="incidents">
          {(incidents?.features ?? []).map(f => {
            const p = f.properties, i = STEPS.indexOf(p.state_tr)
            return (
              <li key={p.id}>
                <div className="inc-head" onClick={() => focus(f.geometry.coordinates)}>
                  <Pill level={p.severity >= 3 ? 'crit' : 'warn'}>Ş{p.severity}</Pill>
                  <b>{p.title}</b><small>{p.age_min} dk</small>
                </div>
                <small>{p.description} · Atanan: {p.assignees.join(', ')}{p.dispatched_unit && ` · Sevk: ${p.dispatched_unit}`}</small>
                <ol className="stepper">{STEPS.map((s, k) => <li key={s} className={k <= i ? 'done' : ''}>{s}</li>)}</ol>
                <div className="row">
                  {p.state !== 'closed' && <button onClick={() => advance(p.id)}>Sonraki aşama →</button>}
                  {p.state !== 'closed' && <button onClick={() => suggest(p.id)}>Sevk önerisi</button>}
                </div>
                {sugg[p.id] && (
                  <div className="sugg">{sugg[p.id].map(s => (
                    <button key={s.id} onClick={() => dispatch(p.id, s)}>{s.name} · {n1(s.eta_min)} dk</button>
                  ))}</div>
                )}
              </li>
            )
          })}
        </ul>
      </Section>
      <HazardCards />

      {coverage && (
        <Section title="İtfaiye 8 dakika kapsaması" right={<Mock />} note={coverage.model}>
          <div className="compare">
            <div><span>Kapsanan nüfus</span><b className={coverage.coverage_pct < 85 ? 'lv-warn' : ''}>%{n1(coverage.coverage_pct)}</b><small>{n0(coverage.population_covered)} / {n0(coverage.population_total)}</small></div>
            {coverage.recommended_new_station && (
              <div><span>Yeni istasyonla</span><b>%{n1(coverage.recommended_new_station.coverage_pct_after)}</b><small>öneri: {coverage.recommended_new_station.name} (+{n0(coverage.recommended_new_station.gain)} kişi)</small></div>
            )}
          </div>
          <p className="small">8 dakikanın dışında kalan en kalabalık mahalleler:</p>
          <Bars rows={coverage.uncovered.slice(0, 6).map((u: Any) => ({ label: u.name, value: u.minutes, color: 'var(--serious)', note: `${n0(u.population)} kişi` }))} unit="dk" />
        </Section>
      )}

      <Section title="Deprem senaryosu" note="KABA GÖSTERİM MODELİ: azalım ilişkisi ve kırılganlık katsayıları temsilidir. Üretimde OpenQuake, AFAD tehlike haritası ve gerçek yapı envanteri kullanılacak.">
        <label className="slider">Büyüklük: <b>M{n1(M)}</b><input type="range" min={5} max={7.8} step={0.1} value={M} onChange={e => setM(+e.target.value)} /></label>
        <label className="field">Kaynak fay
          <select value={fault} onChange={e => setFault(e.target.value)}>{faults?.faults.map((f: Any) => <option key={f.id} value={f.id}>{f.name}</option>)}</select>
        </label>
        <button className="primary" onClick={run} disabled={busy}>{busy ? 'Hesaplanıyor…' : 'Senaryoyu çalıştır'}</button>
        {q && (
          <>
            <div className="compare">
              <div><span>En yüksek PGA</span><b>{n1(q.pga_max_g * 100)}%g</b></div>
              <div><span>Ağır hasarlı bağımsız bölüm</span><b className="lv-crit">{n0(q.heavy_damage_units)}</b></div>
              <div><span>Barınma ihtiyacı</span><b>{n0(q.displaced_people)}</b><small>kişi</small></div>
              <div><span>Toplanma alanı kapasitesi</span><b className={q.assembly_capacity < q.displaced_people ? 'lv-warn' : ''}>{n0(q.assembly_capacity)}</b><small>kişi · <Mock /></small></div>
            </div>
            <p className="small">En çok etkilenen mahalleler (ağır hasar oranı). Harita kırmızı tonlarla gösteriyor.</p>
            <Bars rows={q.neighborhoods.slice(0, 8).map((n: Any) => ({ label: n.name, value: n.heavy_ratio * 100, color: 'var(--s8)' }))} unit="%" />
          </>
        )}
      </Section>

      <Section title="Son depremler (7 gün)" right={quakes?.features[0]?.properties.source === 'afad' ? <Pill level="ok">AFAD canlı</Pill> : <Mock />}>
        <ul className="quakes">{(quakes?.features ?? []).slice(0, 10).map(f => (
          <li key={f.properties.id} onClick={() => focus(f.geometry.coordinates)}>
            <b className={f.properties.magnitude >= 4 ? 'lv-crit' : ''}>M{n1(f.properties.magnitude)}</b>
            <span>{f.properties.location}</span><small>{dt(f.properties.ts)} · {n1(f.properties.depth_km)} km</small>
          </li>
        ))}</ul>
      </Section>
      <p className="note">Kiracı: {tenant}</p>
    </>
  )
}
