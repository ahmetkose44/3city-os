// Kent işletmesi: içme suyu depoları (canlı), kış operasyonu (tuz stoku ve tuzlama araçları, canlı), asfalt kapasitesi,
// planlı yol bakım-onarım çalışmaları ve ani tamiratlar.
import type { Any } from '../api'
import { Spark } from '../charts'
import { usePoll } from '../hooks'
import { n0, n1 } from '../format'
import { Kpi, Mock, Pill, Section } from '../ui'

const lvColor = (p: number) => (p < 35 ? 'var(--critical)' : p < 50 ? 'var(--warning)' : '#3a9fd8')

export default function Ops({ tenant, fleet, focus }: { tenant: string; fleet: Any; focus: (c: [number, number]) => void }) {
  const o = usePoll<Any>('/api/v1/city/ops', tenant, 10000).data
  if (!o) return <div className="empty">Yükleniyor…</div>
  const w = o.winter
  // tuzlama araçları haritadaki canlı akıştan (3 sn)
  const trucks: Any[] = (fleet?.features ?? []).filter((f: Any) => f.properties.kind === 'tuzlama').map((f: Any) => ({ ...f.properties, coords: f.geometry.coordinates }))
  const active = trucks.filter(t => t.status === 'tuzlamada').length
  const km = trucks.reduce((a, t) => a + Number(t.km_today ?? 0), 0)
  return (
    <>
      <div className="kpis">
        <Kpi label="Depolardaki su" value={`${n0(o.tank_total_m3)} m³`} sub={`kapasitenin %${n0((100 * o.tank_total_m3) / Math.max(1, o.tank_capacity_m3))}'i`} />
        <Kpi label="Tuz stoku" value={`${n0(w.stock_t)} t`} sub={`gecelik ~${n0(w.night_need_t)} t · ${n0(w.nights_left)} gece yeter`} level={w.nights_left < 10 ? 'warn' : undefined} />
        <Kpi label="Tuzlama aracı yolda" value={`${active} / ${trucks.length}`} sub={`bugün ${n0(km)} km tuzlandı`} />
        <Kpi label="Ani tamirat" value={n0(o.works.urgent.length)} sub={`${o.works.planned.length} planlı çalışma sürüyor`} level={o.works.urgent.length ? 'crit' : undefined} />
      </div>
      <Section title="İçme suyu depoları (canlı)" right={<Mock />} note="Kaynak: MASKİ SCADA seviye sensörü ve debimetre. Doluluk %35 altı kırmızı. Gece dolan depo, gündüz pompa çalıştırmadan şehri besler (Karar destek → Elektrik).">
        <table className="tbl"><thead><tr><th>Depo</th><th>Doluluk</th><th>24 saat</th><th>Giriş/çıkış m³/sa</th><th>Yeter</th></tr></thead><tbody>
          {o.tanks.map((t: Any) => <tr key={t.id}>
            <td>{t.name}<small>{n0(t.capacity_m3)} m³</small></td>
            <td style={{ minWidth: 90 }}><span className="lvl"><span style={{ width: `${t.level_pct}%`, background: lvColor(t.level_pct) }} /></span><small>%{n0(t.level_pct)}</small></td>
            <td style={{ width: 80 }}><Spark values={t.series} color="#3a9fd8" /></td>
            <td>{n0(t.in_m3_h)} / {n0(t.out_m3_h)}</td><td className={t.autonomy_h < 6 ? 'lv-warn' : ''}>{n1(t.autonomy_h)} sa</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Kış operasyonu" right={<Mock />} note={w.source}>
        <h4 className="sub">Buzlanma riski ve tuz ihtiyacı</h4>
        <div className="bars">{w.frost.map((f: Any) => (
          <div key={f.when} className="bar-row"><span className="bar-label">{f.when} · {f.temp_c}°C</span>
            <span className="bar-track"><span className="bar-fill" style={{ width: `${f.risk * 100}%`, background: f.risk > 0.7 ? 'var(--critical)' : f.risk > 0.45 ? 'var(--warning)' : '#7a7a7a' }} /></span>
            <span className="bar-value">%{n0(f.risk * 100)}<small> · {f.salt_need_t} t</small></span></div>
        ))}</div>
        <h4 className="sub">Tuz depoları</h4>
        <div className="bars">{w.depots.map((d: Any) => (
          <div key={d.id} className="bar-row"><span className="bar-label">{d.name}</span>
            <span className="bar-track"><span className="bar-fill" style={{ width: `${(100 * d.stock_t) / d.capacity_t}%`, background: '#e6f0ff' }} /></span>
            <span className="bar-value">{n0(d.stock_t)}<small> / {n0(d.capacity_t)} t</small></span></div>
        ))}</div>
        {w.advice && <p className="lv-warn" style={{ fontSize: 12 }}>▲ {w.advice}</p>}
        <h4 className="sub">Tuzlama araçları (canlı, haritada beyaz ışık)</h4>
        <table className="tbl"><thead><tr><th>Araç</th><th>Durum</th><th>Hız</th><th>Kalan tuz</th><th>Bugün</th></tr></thead><tbody>
          {trucks.map(t => <tr key={t.id} onClick={() => focus(t.coords)}><td>{t.name}<small>{t.plate}</small></td>
            <td><Pill level={t.status === 'tuzlamada' ? 'ok' : 'warn'}>{t.status}</Pill></td><td>{n0(t.speed_kmh)} km/sa</td>
            <td className={t.salt_t < 2 ? 'lv-warn' : ''}>{n1(t.salt_t)} t</td><td>{n1(t.km_today)} km</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Asfalt kapasitesi" right={<Mock />} note={o.asphalt.season_note}>
        {o.asphalt.plants.map((p: Any) => <table key={p.id} className="tbl"><tbody>
          <tr><td>{p.name}</td><td>{n0(p.capacity_t_h)} ton/sa</td></tr>
          <tr><td>Bugün üretilen</td><td>{n0(p.produced_today_t)} ton {!o.asphalt.hot_season && <small>(kış: sıcak serim durdu)</small>}</td></tr>
          <tr><td>Bitüm stoku</td><td>{n0(p.bitumen_t)} ton</td></tr><tr><td>Mıcır stoku</td><td>{n0(p.aggregate_t)} ton</td></tr>
          <tr><td>Soğuk asfalt (kış yaması)</td><td>{n0(p.cold_mix_t)} ton</td></tr></tbody></table>)}
      </Section>
      <Section title="Ani tamirat ve tadilatlar" note="ALO 153, saha uygulaması ve MASKİ arıza kayıtlarından anında düşer.">
        <ul className="incidents">{o.works.urgent.map((u: Any) => (
          <li key={u.id} onClick={() => focus([u.lon, u.lat])} style={{ cursor: 'pointer' }}><b><span className="lv-crit">◆</span> {u.work} · {u.road_name}</b>
            <small>{u.owner_org} · {u.age_min} dk önce · tahmini bitiş {fmt(u.ends_on)} · ilerleme %{n0(u.progress * 100)}</small></li>
        ))}</ul>
      </Section>
      <Section title="Planlı yol bakım ve onarım çalışmaları">
        <table className="tbl"><thead><tr><th>No</th><th>İş</th><th>Cadde</th><th>İlerleme</th></tr></thead><tbody>
          {o.works.planned.map((p: Any) => <tr key={p.id} onClick={() => focus([p.lon, p.lat])}><td>{p.id}</td><td>{p.work}<small>{p.owner_org}</small></td><td>{p.road_name}<small>{fmt(p.starts_on)}–{fmt(p.ends_on)}</small></td>
            <td style={{ minWidth: 80 }}><span className="lvl"><span style={{ width: `${p.progress * 100}%`, background: 'var(--warning)' }} /></span><small>%{n0(p.progress * 100)}</small></td></tr>)}
        </tbody></table>
      </Section>
    </>
  )
}
const fmt = (d: string) => (d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : '')
