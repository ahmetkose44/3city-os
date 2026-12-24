// Yönetim 360°: bütçe ve harcama denetimi, ihale ve yüklenici, imar ve yapı denetimi, vatandaş memnuniyeti,
// araç filosu ve yakıt, başkanlık karar destek asistanı; dijital ikiz, deprem ve yapay zekâ trafik ekranlarına geçiş.
import { createElement, useEffect, useState } from 'react'
import { api, type Any } from '../api'
import { Spark } from '../charts'
import { usePoll } from '../hooks'
import { locale, tr } from '../i18n'
import { imperial } from '../units'
import { n0, n1 } from '../format'
import { Kpi, Mock, Pill, Section, Tabs } from '../ui'

export type M = 'budget' | 'tenders' | 'zoning' | 'satisfaction' | 'fleet' | 'assistant'
const MODS: [M, string][] = [['assistant', 'Başkanlık asistanı'], ['budget', 'Bütçe ve harcama'], ['tenders', 'İhale takibi ve yüklenici'], ['zoning', 'İmar ve yapı'], ['satisfaction', 'Memnuniyet'], ['fleet', 'Filo ve yakıt']]
const lv = (s: string) => (s === 'crit' ? 'crit' : s === 'warn' ? 'warn' : 'ok')

export default function Mgmt({ tenant, go, focus, onZoning, initial = 'assistant' }: { tenant: string; go: (v: string) => void; focus: (c: [number, number]) => void; onZoning: (fc: Any) => void; initial?: M }) {
  const [m, setM] = useState<M>(initial)
  useEffect(() => setM(initial), [initial])
  return (
    <>
      <Tabs items={MODS} value={m} onChange={v => { setM(v); if (v !== 'zoning') onZoning(null) }} />
      <div style={{ marginTop: 10 }}>
        {m === 'assistant' && <Assistant tenant={tenant} go={go} />}
        {m === 'budget' && <Budget tenant={tenant} />}
        {m === 'tenders' && <Tenders tenant={tenant} />}
        {m === 'zoning' && <Zoning tenant={tenant} focus={focus} onZoning={onZoning} />}
        {m === 'satisfaction' && <Satisfaction tenant={tenant} go={go} />}
        {m === 'fleet' && <Fleet tenant={tenant} />}
      </div>
    </>
  )
}

/** Yapay zekânın yanıtı zaten seçili dildedir: sözlükten geçmeden yazılır (jsx yerine createElement). */
const asIs = (text: string) => createElement('div', { className: 'answer', style: { marginTop: 10 } }, text)

function Assistant({ tenant, go }: { tenant: string; go: (v: string) => void }) {
  const info = usePoll<Any>('/api/v1/mgmt/assistant', tenant, 0).data
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [ans, setAns] = useState<Any>(null)
  const ask = async (question: string) => {
    setQ(question); setBusy(true); setAns(null)
    try { setAns(await api.post('/api/v1/mgmt/assistant', { question, lang: locale() })) } catch (e) { setAns({ answer: `Hata: ${(e as Error).message}` }) } finally { setBusy(false) }
  }
  return (
    <>
      <Section title="Başkanlık karar destek asistanı" right={info && <Pill level={info.live ? 'ok' : 'warn'}>{info.live ? `Canlı · ${info.model}` : 'Kural tabanlı'}</Pill>}
        note="Asistan tüm modüllerin güncel özetini okur (olaylar, şikâyetler, depolar, kış, yol çalışmaları, memnuniyet, bütçe, ihaleler, gelişler) ve öneri sunar. Veri değiştirmez, işlem yapmaz; her soru denetim kaydına yazılır.">
        <div className="qgrid">{(info?.suggested ?? []).map((s: string) => <button key={s} onClick={() => ask(tr(s))} disabled={busy}>{s}</button>)}</div>
        <form onSubmit={e => { e.preventDefault(); if (q.trim()) ask(q.trim()) }} style={{ display: 'flex', gap: 6, marginTop: 8 }}>
          <input value={q} onChange={e => setQ(e.target.value)} placeholder="Sorunuzu yazın…" style={{ flex: 1 }} />
          <button className="primary" disabled={busy || !q.trim()}>{busy ? 'Düşünüyor…' : 'Sor'}</button>
        </form>
        {ans && (ans.live ? asIs(ans.answer) : <div className="answer" style={{ marginTop: 10 }}>{ans.answer}</div>)}
      </Section>
      <Section title="Diğer 360° modüller">
        <ul className="incidents">
          <li onClick={() => go('command')} style={{ cursor: 'pointer' }}><b>Gerçek zamanlı 3D dijital ikiz →</b><small>Harita: 74 bin gerçek bina, arazi, yollar, canlı araçlar, sensörler ve altyapı.</small></li>
          <li onClick={() => go('emergency')} style={{ cursor: 'pointer' }}><b>Deprem ve afet koordinasyonu →</b><small>Deprem senaryosu, hasar tahmini, itfaiye kapsama, toplanma alanları, M5+ otomatik uyarı.</small></li>
          <li onClick={() => go('mobility')} style={{ cursor: 'pointer' }}><b>Yapay zekâ destekli trafik yönetimi →</b><small>Kavşak hizmet düzeyi ve uyarlanabilir sinyal senaryosu; toplu taşıma için Ulaşım ekranı.</small></li>
        </ul>
      </Section>
    </>
  )
}

function Budget({ tenant }: { tenant: string }) {
  const d = usePoll<Any>('/api/v1/mgmt/budget', tenant, 0).data
  if (!d) return null
  return (
    <>
      <div className="kpis">
        <Kpi label="Yıllık ödenek" value={`${n1(d.total_m_tl / 1000)} milyar TL`} sub={`${d.units.length} harcama birimi`} />
        <Kpi label="Harcanan" value={`%${n1(d.spent_pct)}`} sub={`yıl sonu beklenen %${n0(d.expected_pct)}`} />
        <Kpi label="Şüpheli işlem" value={n0(d.alerts.filter((a: Any) => a.level !== 'info').length)} sub="inceleme bekliyor" level="warn" />
        <Kpi label="Ödenek aşımı" value={`${d.over_budget.length} birim`} sub={d.over_budget.join(', ') || '—'} level={d.over_budget.length ? 'crit' : undefined} />
      </div>
      <Section title="Birim bazında harcama" right={<Mock />}>
        <div className="bars">{d.units.map((u: Any) => (
          <div key={u.name} className="bar-row" title={`${u.name}: ${n0(u.budget_m_tl)} M TL ödenek`}><span className="bar-label">{u.name}</span>
            <span className="bar-track"><span className="bar-fill" style={{ width: `${Math.min(100, u.spent_ratio * 100)}%`, background: u.spent_ratio > 1 ? 'var(--critical)' : u.spent_ratio < 0.8 ? 'var(--warning)' : 'var(--accent)' }} /></span>
            <span className="bar-value">%{n0(u.spent_ratio * 100)}<small> · {n0(u.budget_m_tl)} M</small></span></div>))}</div>
      </Section>
      <Section title="Harcama denetimi uyarıları" note={d.source}>
        <ul className="incidents">{d.alerts.map((a: Any) => <li key={a.title}><Pill level={lv(a.level)}>{a.title}</Pill><small>{a.text}</small><small>{a.detail}</small></li>)}</ul>
      </Section>
    </>
  )
}

function Tenders({ tenant }: { tenant: string }) {
  const d = usePoll<Any>('/api/v1/mgmt/tenders', tenant, 0).data
  if (!d) return null
  const p = d.pipeline
  return (
    <>
      <div className="kpis">
        <Kpi label="Takipteki ihale" value={n0(p.tenders.length)} sub={`yaklaşık maliyet ${n0(p.total_m_tl)} M TL`} />
        <Kpi label="Süreci devam eden" value={n0(p.in_progress)} sub="ilandan karara" />
        <Kpi label="Riskli işaretli" value={n0(p.risky)} sub="inceleme önerilir" level={p.risky ? 'warn' : undefined} />
        <Kpi label="Ortalama teklif" value={n1(p.avg_bids)} sub="teklif açılanlarda" />
      </div>
      <Section title="İhale süreci takibi" right={<Mock />} note={p.source}>
        <table className="tbl"><thead><tr><th>İhale</th><th>Usul · tür</th><th>Yaklaşık maliyet</th><th>Aşama</th></tr></thead><tbody>
          {p.tenders.map((x: Any) => <tr key={x.ikn}><td>{x.name}<small>{x.ikn} · {x.unit} · ilan {x.announced}{x.bid_date ? ` · teklif ${x.bid_date}` : ''}{x.contract_date ? ` · sözleşme ${x.contract_date}` : ''}</small>
            {x.risks.map((r: string) => <small key={r} className="lv-warn">▲ {r}</small>)}</td>
            <td>{x.method}<small>{x.type}</small></td>
            <td>{n0(x.estimate_m_tl)} M TL{x.lowest_m_tl != null && <small>en düşük {n1(x.lowest_m_tl)} M · {x.bids} teklif</small>}</td>
            <td style={{ minWidth: 110 }}><span className="steps">{p.stages.map((st: string, i: number) => <i key={st} title={st} className={i <= x.stage ? 'on' : ''} />)}</span><small>{x.stage_name}</small></td></tr>)}
        </tbody></table>
      </Section>
      <div className="kpis">
        <Kpi label="Devam eden sözleşme" value={n0(d.contracts.length)} sub={`${n0(d.total_m_tl)} M TL`} />
        <Kpi label="Geride kalan" value={n0(d.behind)} sub="fiziki < zaman" level={d.behind ? 'warn' : undefined} />
        <Kpi label="Keşif artışı %10 üstü" value={n0(d.overrun_10)} sub="ek bütçe riski" />
        <Kpi label="İSG olayı" value={n0(d.isg_total)} sub="bu yıl" />
      </div>
      <Section title="Sözleşmesi devam eden işler ve yüklenici performansı" right={<Mock />} note={`${d.method}. Yükleniciler anonimleştirildi.`}>
        <table className="tbl"><thead><tr><th>İş</th><th>Bedel</th><th>Süre / iş</th><th>Keşif</th><th>Puan</th></tr></thead><tbody>
          {d.contracts.map((r: Any) => <tr key={r.name}><td>{r.name}<small>{r.contractor}</small></td><td>{n0(r.value_m_tl)} M</td>
            <td style={{ minWidth: 110 }}><small>%{n0(r.time_pct * 100)} süre · %{n0(r.physical_pct * 100)} iş</small>
              <span className="lvl"><span style={{ width: `${r.physical_pct * 100}%`, background: r.spi < 0.85 ? 'var(--critical)' : r.spi < 0.97 ? 'var(--warning)' : 'var(--good)' }} /><em style={{ left: `${r.time_pct * 100}%` }} /></span></td>
            <td className={r.overrun_pct > 10 ? 'lv-warn' : ''}>{r.overrun_pct > 0 ? '+' : ''}{r.overrun_pct}%</td>
            <td className={r.score < 60 ? 'lv-crit' : r.score < 80 ? 'lv-warn' : 'lv-ok'}><b>{r.score}</b></td></tr>)}
        </tbody></table>
      </Section>
    </>
  )
}

function Zoning({ tenant, focus, onZoning }: { tenant: string; focus: (c: [number, number]) => void; onZoning: (fc: Any) => void }) {
  const d = usePoll<Any>('/api/v1/mgmt/zoning', tenant, 0).data
  useEffect(() => {
    if (d) onZoning({ type: 'FeatureCollection', features: d.suspects.map((s: Any) => ({ type: 'Feature', id: s.id, properties: s, geometry: { type: 'Point', coordinates: [s.lon, s.lat] } })) })
  }, [d]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return null
  const max = Math.max(...d.funnel.map((f: Any) => f.count))
  return (
    <>
      <Section title="Ruhsat süreci" right={<Mock />} note={d.longest_wait}>
        <div className="bars">{d.funnel.map((f: Any) => <div key={f.stage} className="bar-row"><span className="bar-label">{f.stage}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${(100 * f.count) / max}%` }} /></span><span className="bar-value">{f.count}</span></div>)}</div>
      </Section>
      <Section title="Kaçak yapı şüpheleri (haritada kırmızı halka)" note={d.source}>
        <ul className="incidents">{d.suspects.map((s: Any) => <li key={s.id} onClick={() => focus([s.lon, s.lat])} style={{ cursor: 'pointer' }}>
          <b><span className={`lv-${s.level}`}>◆</span> {s.title}</b><small>{s.id} · gerçek bina izi · saha kontrolü bekliyor</small></li>)}</ul>
      </Section>
    </>
  )
}

function Satisfaction({ tenant, go }: { tenant: string; go: (v: string) => void }) {
  const d = usePoll<Any>('/api/v1/mgmt/satisfaction', tenant, 60000).data
  if (!d) return null
  return (
    <>
      <div className="kpis">
        <Kpi label="Memnuniyet endeksi" value={`${d.index}/100`} sub="12 haftalık eğilim" spark={d.trend_12w} />
        <Kpi label="İş sonrası anket" value={`${n1(d.post_job_5)}/5`} sub="SMS anketi (temsili)" />
        <Kpi label="Mahalle anketi" value={`${n0(d.survey_100)}/100`} sub="Nüfus ve sosyal" onClick={() => go('social')} />
        <Kpi label="Sosyal medya" value={`%${n0(d.social_pos_pct)} olumlu`} sub={`${d.media_posts_7d} paylaşım, 7 gün`} onClick={() => go('media')} />
      </div>
      <Section title="Memnuniyeti en düşük mahalleler" note={d.method}>
        <div className="bars">{d.lowest_neighborhoods.map((n: Any) => <div key={n.name} className="bar-row"><span className="bar-label">{n.name}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${n.satisfaction}%`, background: n.satisfaction < 50 ? 'var(--critical)' : 'var(--warning)' }} /></span><span className="bar-value">{n0(n.satisfaction)}</span></div>)}</div>
        <div style={{ height: 50, marginTop: 8 }}><Spark values={d.trend_12w} /></div>
      </Section>
    </>
  )
}

function Fleet({ tenant }: { tenant: string }) {
  const d = usePoll<Any>('/api/v1/mgmt/fleet-fuel', tenant, 30000).data
  if (!d) return null
  return (
    <>
      <div className="kpis">
        <Kpi label="Araç" value={n0(d.vehicles)} sub="haritada canlı" />
        <Kpi label="Günlük yakıt" value={`${n0(d.fuel_l_day)} L`} sub={`yaklaşık ${n0(d.fuel_tl_day)} TL`} />
        <Kpi label="CO₂" value={`${n1(d.co2_t_day)} t/gün`} sub="dizel" />
        <Kpi label="Uyarı" value={n0(d.alerts.filter((a: Any) => a.level !== 'info').length)} sub="inceleme bekliyor" level="warn" />
      </div>
      <Section title="Araç tipine göre" right={<Mock />} note={d.source}>
        <table className="tbl"><thead><tr><th>Tip</th><th>Adet</th><th>{imperial() ? 'mpg' : 'L/100 km'}</th><th>Günlük yakıt</th><th>Düşük yakıt</th></tr></thead><tbody>
          {d.types.map((t: Any) => <tr key={t.kind}><td>{t.name}<small>bugün ort. {n1(t.km_today_avg)} km</small></td><td>{t.count}</td><td>{imperial() && t.l_per_100km ? n1(235.215 / t.l_per_100km) : t.l_per_100km}</td><td>{n0(t.fuel_l_day)} L</td><td className={t.low_fuel ? 'lv-warn' : ''}>{t.low_fuel}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Usulsüzlük ve israf uyarıları" note={d.advice}>
        <ul className="incidents">{d.alerts.map((a: Any) => <li key={a.title}><Pill level={lv(a.level)}>{a.title}</Pill><small>{a.text}</small></li>)}</ul>
      </Section>
    </>
  )
}
