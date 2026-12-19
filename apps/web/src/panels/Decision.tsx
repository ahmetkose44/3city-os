// Karar destek modelleri: olay önceliklendirme, saha personeli kapasitesi, su kayıp-kaçak, elektrik maliyeti,
// hizmet süresi ve gecikme. Hesap sunucuda (app/domain/decision.py); burada ağırlık ve senaryo seçilir.
import { useEffect, useState } from 'react'
import { api, type Any } from '../api'
import { usePoll } from '../hooks'
import { n0, n1 } from '../format'
import { Kpi, Mock, Pill, Section, Slider, Stack, Tabs } from '../ui'

type M = 'priority' | 'capacity' | 'water' | 'energy' | 'service'
const MODELS: [M, string][] = [['priority', 'Olay önceliklendirme'], ['capacity', 'Personel kapasitesi'], ['water', 'Su kayıp-kaçak'], ['energy', 'Elektrik ve maliyet'], ['service', 'Hizmet süresi']]
const PC: Record<string, string> = { sev: '#e0607e', pop: '#3a9fd8', svi: '#d28e05', sla: '#8a6fe0', dup: '#00a888' }

function usePost<T>(path: string, body: unknown, key: string) {
  const [data, setData] = useState<T | null>(null)
  const b = JSON.stringify(body)
  useEffect(() => { api.post<T>(path, JSON.parse(b)).then(setData).catch(() => setData(null)) }, [path, b, key])
  return data
}

export default function Decision({ tenant, go }: { tenant: string; go: (v: string) => void }) {
  const [m, setM] = useState<M>('priority')
  return (
    <>
      <Tabs items={MODELS} value={m} onChange={setM} />
      <div style={{ marginTop: 10 }}>
        {m === 'priority' && <Priority tenant={tenant} go={go} />}
        {m === 'capacity' && <Capacity tenant={tenant} />}
        {m === 'water' && <Water tenant={tenant} />}
        {m === 'energy' && <Energy tenant={tenant} />}
        {m === 'service' && <Service tenant={tenant} />}
      </div>
    </>
  )
}

function Priority({ tenant, go }: { tenant: string; go: (v: string) => void }) {
  const [w, setW] = useState<Record<string, number>>(() => JSON.parse(localStorage.getItem('3city.pw') ?? 'null') ?? { sev: 8, pop: 5, svi: 6, sla: 7, dup: 4 })
  const d = usePost<Any>('/api/v1/decision/priority', w, tenant)
  const upd = (k: string, v: number) => { const n = { ...w, [k]: v }; setW(n); localStorage.setItem('3city.pw', JSON.stringify(n)) }
  return (
    <Section title="Açık kayıtların sırası" note={d && `${d.total} açık kayıt puanlandı. ${d.method} Mahalle kırılganlığı yaşlı, engelli, yalnız yaşayan yaşlı ve bakıma muhtaç oranlarından (Nüfus ve sosyal).`}>
      {Object.entries(d?.factors ?? { sev: 'Ciddiyet', pop: 'Etkilenen nüfus', svi: 'Kırılgan nüfus', sla: 'Süre aşımı', dup: 'Tekrar eden ihbar' }).map(([k, l]) =>
        <Slider key={k} label={l as string} value={w[k]} min={0} max={10} onChange={v => upd(k, v)} />)}
      <div className="legend-row">{Object.entries(d?.factors ?? {}).map(([k, l]) => <span key={k}><i style={{ background: PC[k] }} />{l as string}</span>)}</div>
      <table className="tbl"><thead><tr><th>#</th><th>Kayıt</th><th>Puan</th></tr></thead><tbody>
        {(d?.items ?? []).slice(0, 15).map((x: Any, i: number) => <tr key={x.id} onClick={() => go(x.kind === 'incident' ? 'emergency' : 'complaints')}>
          <td>{i + 1}</td><td>{x.title}<small>{x.id} · {x.source}</small></td>
          <td style={{ whiteSpace: 'nowrap' }}><Stack total={100} width={120} parts={Object.entries(x.parts).map(([k, v]) => ({ v: v as number, c: PC[k], t: `${d.factors[k]}: ${n1(v as number)}` }))} /> <b>{n0(x.score)}</b></td></tr>)}
      </tbody></table>
    </Section>
  )
}

function Capacity({ tenant }: { tenant: string }) {
  const [sc, setSc] = useState('normal')
  const d = usePoll<Any>(`/api/v1/decision/capacity?scenario=${sc}`, tenant, 60000).data
  return (
    <Section title="Önümüzdeki 24 saat: iş yükü ve ekip kapasitesi" right={<Mock />} note={d?.method}>
      <Tabs items={Object.entries(d?.scenarios ?? { normal: 'Normal gün', kar: 'Kar yağışı', bayram: 'Bayram' }) as [string, string][]} value={sc} onChange={setSc} />
      <table className="tbl" style={{ marginTop: 8 }}><thead><tr><th>Birim</th><th>Ekip</th><th>İş (sa)</th><th>Kapasite (sa)</th><th>Doluluk</th></tr></thead><tbody>
        {(d?.rows ?? []).map((r: Any) => <tr key={r.unit}><td>{r.name}<small>son 24 sa {r.jobs_24h} ihbar</small></td><td>{r.teams}</td><td>{n0(r.demand_h)}</td><td>{n0(r.capacity_h)}</td>
          <td style={{ minWidth: 90 }}><span className="lvl"><span style={{ width: `${Math.min(100, r.load * 80)}%`, background: r.load > 1 ? 'var(--critical)' : r.load > 0.8 ? 'var(--warning)' : 'var(--good)' }} /><em style={{ left: '80%' }} /></span><small>%{n0(r.load * 100)}</small></td></tr>)}
      </tbody></table>
      <h4 className="sub">Öneri</h4>
      <ul className="incidents">{(d?.recommendations ?? []).map((t: string) => <li key={t}><small>{t}</small></li>)}</ul>
    </Section>
  )
}

function Water({ tenant }: { tenant: string }) {
  const [b, setB] = useState(10)
  const d = usePost<Any>('/api/v1/decision/water-loss', { budget_m_tl: b }, tenant)
  return (
    <Section title="Bütçeye göre en hızlı geri dönen müdahale paketi" right={<Mock />} note={d?.method}>
      <Slider label="Yatırım bütçesi" value={b} min={2} max={30} unit=" M TL" onChange={setB} />
      {d && <div className="kpis">
        <Kpi label="Kayıp oranı" value={`%${n1(d.loss_pct_before)} → %${n1(d.loss_pct_after)}`} sub="pilot bölgeler (DMA)" />
        <Kpi label="Geri kazanılan su" value={`${n1(d.m3_year / 1e6)} M m³`} sub="yılda" />
        <Kpi label="Yıllık fayda" value={`${n1(d.benefit_m_tl)} M TL`} sub={`su değeri ${d.unit_tl} TL/m³`} level="ok" />
        <Kpi label="Geri dönüş" value={`${n1(d.payback_years)} yıl`} sub={`${n1(d.spent_m_tl)} M TL harcama`} />
      </div>}
      <table className="tbl"><thead><tr><th /><th>Bölge</th><th>Müdahale</th><th>Maliyet</th><th>Fayda/yıl</th><th>Geri dönüş</th></tr></thead><tbody>
        {(d?.options ?? []).map((o: Any) => <tr key={o.dma + o.kind} style={{ opacity: o.selected ? 1 : 0.55 }}>
          <td>{o.selected ? <Pill level="ok">pakette</Pill> : '—'}</td><td>{o.dma_name}</td><td>{o.name}</td><td>{n1(o.cost_m_tl)} M</td><td>{n1(o.benefit_m_tl)} M</td><td>{n1(o.payback_years)} yıl</td></tr>)}
      </tbody></table>
    </Section>
  )
}

function Energy({ tenant }: { tenant: string }) {
  const [p, setP] = useState({ led_pct: 40, pump_shift_pct: 0, ges_mw: 2 })
  const d = usePost<Any>('/api/v1/decision/energy', p, tenant)
  const W = 520, H = 160
  const max = d ? Math.max(...d.baseline.map((r: Any) => r.total_kw), ...d.scenario.map((r: Any) => r.total_kw)) : 1
  const pts = (rows: Any[]) => rows.map((r, i) => `${(25 + (i / 23) * (W - 35)).toFixed(1)},${(H - 20 - (r.total_kw / max) * (H - 34)).toFixed(1)}`).join(' ')
  const x = (h: number) => 25 + (h / 23) * (W - 35)
  return (
    <Section title="Belediyenin elektrik yükü ve maliyeti" right={<Mock />} note={d && `${d.method} Tarife: ${d.tariff}.`}>
      <Slider label="LED dönüşümü" value={p.led_pct} min={0} max={100} step={5} unit="%" onChange={v => setP({ ...p, led_pct: v })} />
      <Slider label="Pompayı geceye kaydır" value={p.pump_shift_pct} min={0} max={60} step={5} unit="%" onChange={v => setP({ ...p, pump_shift_pct: v })} />
      <Slider label="Belediye GES gücü" value={p.ges_mw} min={0} max={10} step={0.5} unit=" MW" onChange={v => setP({ ...p, ges_mw: v })} />
      {d && <>
        <div className="kpis">
          <Kpi label="Yıllık tüketim" value={`${n1(d.gwh_year)} GWh`} sub={`bugün ${n1(d.gwh_year_base)} GWh`} />
          <Kpi label="Yıllık maliyet" value={`${n1(d.cost_m_tl)} M TL`} sub={`bugün ${n1(d.cost_m_tl_base)} M TL`} />
          <Kpi label="Tasarruf" value={`${n1(d.saving_m_tl)} M TL`} sub={`${n0(d.co2_t_year_saved)} t CO₂/yıl`} level={d.saving_m_tl > 0 ? 'ok' : undefined} />
          <Kpi label="Puant payı" value={`%${n0(d.peak_cost_share_pct)}`} sub="17:00–22:00 maliyeti" />
        </div>
        <div className="legend-row"><span><i style={{ background: '#7a7a7a', height: 2 }} />bugün</span><span><i style={{ background: 'var(--accent)', height: 2 }} />senaryo</span><span><i style={{ background: 'rgba(220,60,61,.25)' }} />puant tarifesi</span></div>
        <svg className="svgchart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Günlük yük profili (kW)">
          <rect x={x(17)} y={0} width={x(22) - x(17)} height={H - 20} fill="rgba(220,60,61,.08)" />
          <polyline points={pts(d.baseline)} fill="none" stroke="#7a7a7a" strokeWidth={2} strokeDasharray="4 3" />
          <polyline points={pts(d.scenario)} fill="none" stroke="#338ced" strokeWidth={2} />
          {[0, 6, 12, 18, 23].map(h => <text key={h} x={x(h)} y={H - 5} fontSize={10} fill="#9c9c9c" textAnchor="middle">{String(h).padStart(2, '0')}:00</text>)}
          <text x={4} y={12} fontSize={10} fill="#9c9c9c">{n0(max)} kW</text>
        </svg>
      </>}
    </Section>
  )
}

function Service({ tenant }: { tenant: string }) {
  const d = usePoll<Any>('/api/v1/decision/service-time', tenant, 60000).data
  return (
    <Section title="Son 30 gün: işler nerede gecikiyor" right={d?.rows?.some((r: Any) => r.mock) ? <Mock /> : undefined} note={d?.method}>
      {d && <div className="kpis">
        <Kpi label="Kapanan iş" value={n0(d.total)} sub="son 30 gün" />
        <Kpi label="Hedef sürede" value={`%${n0(d.sla_met_pct)}`} sub="SLA uyumu" level={d.sla_met_pct < 85 ? 'warn' : 'ok'} />
        <Kpi label="En zayıf alan" value={<span style={{ fontSize: 15 }}>{d.worst}</span>} sub={`darboğaz: ${d.bottleneck}`} level="warn" />
      </div>}
      <div className="legend-row"><span><i style={{ background: '#e0607e' }} />Atama bekleme</span><span><i style={{ background: '#3a9fd8' }} />Yolda</span><span><i style={{ background: '#d28e05' }} />Sahada çözüm</span></div>
      <table className="tbl"><thead><tr><th>Kategori</th><th>İş</th><th>Medyan</th><th>Aşamalar</th><th>Hedefte</th></tr></thead><tbody>
        {(d?.rows ?? []).map((r: Any) => { const t = r.assign_h + r.travel_h + r.onsite_h
          return <tr key={r.category}><td>{r.name}<small>hedef {r.sla_h} sa</small></td><td>{r.count}</td><td>{n1(r.median_h)} sa</td>
            <td><Stack total={t} width={110} parts={[{ v: r.assign_h, c: '#e0607e', t: `atama ${n1(r.assign_h)} sa` }, { v: r.travel_h, c: '#3a9fd8', t: `yol ${n1(r.travel_h)} sa` }, { v: r.onsite_h, c: '#d28e05', t: `saha ${n1(r.onsite_h)} sa` }]} /></td>
            <td className={r.sla_met_pct < 80 ? 'lv-warn' : ''}>%{n0(r.sla_met_pct)}</td></tr> })}
      </tbody></table>
      {d?.advice && <p style={{ fontSize: 12 }}>Öneri: {d.advice}</p>}
    </Section>
  )
}
