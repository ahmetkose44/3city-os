// Havaalanları (ABD paketleri): FAA gecikme durumu ve canlı uçaklar. Yalnız gerçek veri; kaynak yoksa öyle yazar.
import type { Any } from '../api'
import { bcp47, tz } from '../i18n'
import { Kpi, Pill, Section } from '../ui'

const EVENT: Record<string, string> = {
  ground_stop: 'Ground stop', ground_delay: 'Ground delay program', arrival_delay: 'Arrival delays',
  departure_delay: 'Departure delays', closure: 'Closure or restriction', other: 'FAA notice',
}
const time = (v?: string | null) => v ? new Date(v).toLocaleTimeString(bcp47(), { hour: 'numeric', minute: '2-digit', second: '2-digit', timeZone: tz() }) : '—'
const Live = ({ s }: { s?: string }) => <Pill level={s === 'live' ? 'ok' : 'warn'}>{s === 'live' ? 'LIVE' : s === 'stale' ? 'Delayed data' : 'Not available'}</Pill>
const level = (e: Any[]) => e.some(x => x.type === 'ground_stop') ? 'crit' : 'warn'

export default function Airports({ data, focus }: { data: Any; focus: (c: [number, number, number]) => void }) {
  if (!data) return <p className="note">Loading…</p>
  const all: Any[] = data.airports
  const main = all.filter(a => a.kind === 'airport'), other = all.filter(a => a.kind !== 'airport')
  const planes = (k: 'arriving' | 'departing') => main.flatMap(a => a[k].map((p: Any) => ({ ...p, code: a.code })))
  const sky = data.aircraft, known = sky.count != null
  const count = (v: number) => known ? String(v) : '—'
  const go = (a: Any) => focus([a.lon, a.lat, a.kind === 'airport' ? 12.5 : 15])
  return (
    <>
      <div className="kpis">
        <Kpi label="Aircraft in the area" value={count(sky.count)} sub="live positions" />
        <Kpi label="Arriving now" value={count(planes('arriving').length)} sub="on approach" />
        <Kpi label="Departing now" value={count(planes('departing').length)} sub="just took off" />
        <Kpi label="FAA delays" value={data.faa.updated ? String(main.filter(a => a.faa?.length).length) : '—'} sub="airports affected" />
      </div>
      <Section title="Airports" right={<Live s={data.faa.status} />} note={<><span>{data.faa.attribution}</span>. <span>Last update</span>: <span>{time(data.faa.fetched_at)}</span></>}>
        <table className="tbl"><thead><tr><th>Airport</th><th>FAA status</th><th>Arriving</th><th>Departing</th></tr></thead><tbody>
          {[...main].sort((a, b) => Number(b.faa_status) - Number(a.faa_status)).map(a => <tr key={a.code} onClick={() => go(a)}>
            <td><b>{a.code}</b><small>{a.name}</small></td>
            <td>{a.faa == null ? <small>{a.faa_status ? 'Not available' : 'Not covered by FAA delay reports'}</small>
              : a.faa.length ? <Pill level={level(a.faa)}>{EVENT[a.faa[0].type]}</Pill> : <Pill level="ok">No delays reported</Pill>}</td>
            <td>{count(a.arriving.length)}</td><td>{count(a.departing.length)}</td></tr>)}
        </tbody></table>
        {main.filter(a => a.faa?.length).map(a => <ul className="feed" key={a.code}>{a.faa.map((e: Any, i: number) => <li key={i}><div>
          <b><span>{a.code}</span> · <span>{EVENT[e.type]}</span></b>
          <small>{e.reason}</small>
          {e.average && <small><span>Average delay</span>: <span>{e.average}</span></small>}
          {(e.min || e.max) && <small><span>Delay range</span>: <span>{[e.min, e.max].filter(Boolean).join(' – ')}</span></small>}
          {e.until && <small><span>Expected end</span>: <span>{e.until}</span></small>}
        </div></li>)}</ul>)}
      </Section>
      {(['arriving', 'departing'] as const).map(k => (
        <Section key={k} title={k === 'arriving' ? 'Arriving now' : 'Departing now'} right={<Live s={sky.status} />}
          note={<><span>Estimated from live aircraft positions, height and course; not an airline schedule.</span> <span>{sky.attribution}</span>. <span>Last update</span>: <span>{time(sky.fetched_at)}</span></>}>
          {planes(k).length ? <table className="tbl"><thead><tr><th>Flight</th><th>Airport</th><th>Distance</th><th>Altitude</th></tr></thead><tbody>
            {planes(k).map(p => <tr key={p.id} onClick={() => focus([p.lon, p.lat, 12])}><td><b>{p.callsign}</b><small>{p.model}</small></td><td>{p.code}</td>
              <td>{`${p.distance_km} km`}</td><td>{p.alt_m == null ? '—' : `${p.alt_m} m`}</td></tr>)}
          </tbody></table> : <p className="note">{known ? 'No aircraft right now.' : 'Aircraft positions are not available right now.'}</p>}
        </Section>
      ))}
      <Section title="Seaplane bases and emergency heliports" note="Airport list: Federal Aviation Administration (NASR). Nassau County itself has no public-use airport.">
        <table className="tbl"><tbody>{other.map(a => <tr key={a.code} onClick={() => go(a)}><td><b>{a.code}</b></td><td>{a.name}</td></tr>)}</tbody></table>
      </Section>
    </>
  )
}
