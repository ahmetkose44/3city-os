// ABD şehir paketlerinin canlı kartları (/api/v1/portal/*): LIRR kalkışları, metro, MTA duyuruları; gelgit ve su
// seviyesi; NWS tahmini ve uyarıları; FEMA kayıtları. Yalnız gerçek veri gösterir, kaynak yoksa öyle yazar.
import { useState } from 'react'
import type { Any } from '../api'
import { usePoll } from '../hooks'
import { bcp47, city, tz } from '../i18n'
import { Pill, Section } from '../ui'

const isUS = () => city()?.country === 'US'
const clock = (v: number | string) => new Date(typeof v === 'number' ? v * 1000 : v).toLocaleTimeString(bcp47(), { hour: 'numeric', minute: '2-digit', timeZone: tz() })
const Status = ({ s }: { s?: string }) => s === 'live' ? <Pill level="ok">LIVE</Pill> : <Pill level="warn">{s === 'stale' ? 'Delayed data' : 'Not available'}</Pill>
const Line = ({ name, color, text }: { name: string; color?: string | null; text?: string | null }) =>
  <span className="tag" style={{ background: color ?? undefined, color: text ?? '#fff', fontWeight: 700 }}>{name}</span>

export function RailCards({ focus }: { focus: (c: [number, number]) => void }) {
  const on = isUS()
  const ref = usePoll<Any>(on ? '/api/v1/portal/reference' : null, 'all', 0).data
  const t = usePoll<Any>(on ? '/api/v1/portal/transit' : null, 'all', 30000).data
  const [pick, setPick] = useState<string | null>(null)
  const id = pick ?? ref?.default_station
  const dep = usePoll<Any>(on && id ? `/api/v1/portal/departures/${id}` : null, 'all' + id, 30000).data
  if (!on || !ref) return null
  const choose = (v: string) => { setPick(v); const s = ref.stations.find((x: Any) => x.id === v); if (s) focus([s.lon, s.lat]) }
  return (
    <>
      <Section title="LIRR departures" right={<Status s={dep?.status} />} note="Data from the MTA, stored and redistributed by this server. Not licensed or endorsed by the MTA.">
        <label className="field">Station<select value={id} onChange={e => choose(e.target.value)}>{ref.stations.map((s: Any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
        <table className="tbl"><thead><tr><th>Time</th><th>To</th><th>Branch</th><th>Status</th></tr></thead><tbody>
          {(dep?.departures ?? []).slice(0, 8).map((d: Any) => <tr key={d.trip_id}>
            <td><b>{clock(d.time)}</b></td><td>{d.destination ?? '—'}</td><td><b style={{ color: d.color }}>━</b> {d.branch ?? '—'}</td>
            <td><Pill level={d.cancelled ? 'crit' : (d.delay_min ?? 0) > 3 ? 'warn' : 'ok'}>{d.cancelled ? 'Canceled' : d.delay_min == null ? 'Scheduled' : d.delay_min > 1 ? `${d.delay_min} min late` : 'On time'}</Pill></td></tr>)}
        </tbody></table>
        {dep && !dep.departures.length && <p className="note">No upcoming departures in the feed.</p>}
      </Section>
      <Section title="Subway connections in Queens" right={<Status s={t?.subway?.[0]?.status} />}>
        <table className="tbl"><thead><tr><th>Station</th><th>Next trains</th></tr></thead><tbody>
          {(t?.subway ?? []).map((h: Any) => <tr key={h.stop}><td>{h.name}</td><td style={{ whiteSpace: 'normal' }}>{h.trains.slice(0, 3).map((x: Any, i: number) =>
            <span key={i} style={{ display: 'inline-block', marginRight: 10, whiteSpace: 'nowrap' }}><Line name={x.line} color={x.color} text={x.text_color} /> {clock(x.time)}</span>)}{!h.trains.length && '—'}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="LIRR service alerts" right={<Status s={t?.alerts?.status} />}>
        <ul className="feed">{(t?.alerts?.items ?? []).slice(0, 6).map((a: Any) => <li key={a.id}><div><b>{a.title}</b>{a.branches.length > 0 && <small>{a.branches.join(', ')}</small>}</div></li>)}</ul>
        {t && !t.alerts.items.length && <p className="note">No active alerts.</p>}
      </Section>
    </>
  )
}

const useConditions = () => usePoll<Any>(isUS() ? '/api/v1/portal/conditions' : null, 'all', 300000).data

export function TideCards({ focus }: { focus: (c: [number, number]) => void }) {
  const d = useConditions()
  if (!d) return null
  const t = d.tides.data
  return (
    <>
      <Section title="Coastal water level" right={<Status s={d.tides.status} />} note={d.tides.attribution}>
        {t && <div className="compare">
          <div><span>{t.station.name}</span><b>{t.level_ft.toFixed(1)} ft</b><small>measured {clock(t.at)}</small></div>
          <div><span>Predicted tide</span><b>{t.predicted_ft?.toFixed(1) ?? '—'} ft</b><small>MLLW datum</small></div>
          <div><span>Difference</span><b className={(t.above_predicted_ft ?? 0) > 1.5 ? 'lv-warn' : ''}>{t.above_predicted_ft != null ? `${t.above_predicted_ft > 0 ? '+' : ''}${t.above_predicted_ft.toFixed(1)} ft` : '—'}</b><small>storm surge check</small></div>
        </div>}
      </Section>
      <Section title="Streams and groundwater" right={<Status s={d.water.status} />} note={d.water.attribution}>
        <table className="tbl"><thead><tr><th>Site</th><th>Measure</th><th>Value</th></tr></thead><tbody>
          {(d.water.data ?? []).slice(0, 10).map((w: Any) => <tr key={w.site + w.measure} onClick={() => focus([w.lon, w.lat])}><td>{w.name}<small>{clock(w.at)}</small></td><td>{w.measure}</td><td><b>{w.value}</b> {w.unit}</td></tr>)}
        </tbody></table>
      </Section>
    </>
  )
}

export function ForecastCard() {
  const d = useConditions()
  if (!d) return null
  return (
    <Section title="7-day forecast, Mineola" right={<Status s={d.forecast.status} />} note={d.forecast.attribution}>
      <table className="tbl"><thead><tr><th>Period</th><th>Temp</th><th>Rain</th><th>Conditions</th></tr></thead><tbody>
        {(d.forecast.data ?? []).slice(0, 8).map((p: Any) => <tr key={p.name}><td>{p.name}</td><td><b>{`${p.temp} °${p.unit}`}</b></td><td>{p.rain_pct == null ? '—' : `${p.rain_pct} %`}</td><td>{p.short}<small>{p.wind}</small></td></tr>)}
      </tbody></table>
    </Section>
  )
}

export function HazardCards() {
  const d = useConditions()
  if (!d) return null
  const al = d.alerts.data ?? []
  return (
    <>
      <Section title="Weather alerts" right={<Status s={d.alerts.status} />} note={d.alerts.attribution}>
        {al.length ? <ul className="feed">{al.map((a: Any) => <li key={a.id}><div><b>{a.event}</b><small>{a.headline}</small></div></li>)}</ul> : d.alerts.status !== 'unavailable' && <p className="note">No active alerts for the county.</p>}
      </Section>
      <Section title="FEMA disaster declarations" right={<Status s={d.disasters.status} />} note={d.disasters.attribution}>
        <table className="tbl"><thead><tr><th>Declared</th><th>Incident</th><th>Number</th></tr></thead><tbody>
          {(d.disasters.data ?? []).slice(0, 6).map((x: Any) => <tr key={x.number}><td>{new Date(x.declared).toLocaleDateString(bcp47(), { month: 'short', year: 'numeric', timeZone: 'UTC' })}</td><td>{x.title}<small>{x.incident}</small></td><td><a href={x.url} target="_blank" rel="noreferrer">{x.type}-{x.number}</a></td></tr>)}
        </tbody></table>
      </Section>
    </>
  )
}
