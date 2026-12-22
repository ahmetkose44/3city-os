// Public portal of a US county. The city pack decides the county, stations and sources; the page is the same for any pack.
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import PortalMap from './PortalMap'
import { useLive, type Conditions, type Departures, type Reference, type Status, type Transit } from './data'

const STATE_TEXT: Record<Status, string> = { live: 'Live', stale: 'Delayed', unavailable: 'Unavailable' }

export default function Portal() {
  const ref = useLive<Reference>('/api/v1/portal/reference', 0)
  const transit = useLive<Transit>('/api/v1/portal/transit', 30000)
  const cond = useLive<Conditions>('/api/v1/portal/conditions', 60000)
  const [station, setStation] = useState(() => new URLSearchParams(location.search).get('station') ?? '')
  const r = ref.data
  const known = r?.stations.some(s => s.id === station)
  const sel = known ? station : r?.default_station ?? ''
  const board = useLive<Departures>(sel ? `/api/v1/portal/departures/${sel}` : null, 30000)
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 10000); return () => clearInterval(t) }, [])
  useEffect(() => { if (r) document.title = `${r.name} Live` }, [r])
  const choose = (id: string) => { setStation(id); history.replaceState(null, '', `?station=${id}${location.hash}`) }

  const tz = r?.timezone ?? 'America/New_York'
  const time = (v: number | string) => new Date(typeof v === 'number' ? v * 1000 : v).toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', timeZone: tz })
  const day = (v: string) => new Date(v).toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit', timeZone: tz })
  // MTA terms: tell riders when the data is more than a minute old
  const old = (iso: string | null) => iso != null && now - new Date(iso).getTime() > 90000

  const c = cond.data, tr = transit.data
  const sites = useMemo(() => {
    const m = new Map<string, NonNullable<Conditions['water']['data']>>()
    c?.water.data?.forEach(w => m.set(w.site, [...(m.get(w.site) ?? []), w]))
    return [...m.values()].sort((a, b) => a[0].name.localeCompare(b[0].name))
  }, [c?.water.data])

  if (!r) return <p className="boot">{ref.failed ? 'The portal can’t reach its server right now. Please try again in a few minutes.' : 'Loading county data…'}</p>
  const surge = c?.tides.data?.above_predicted_ft
  const active = c?.alerts.data ?? []

  return <>
    <p className="notice">Demonstration by 3City OS. This is not an official {r.name} website.</p>
    <header className="top">
      <a className="brand" href="#top">{r.name} <span>Live</span></a>
      <nav aria-label="Sections"><a href="#transit">Transit</a><a href="#weather">Weather &amp; coast</a><a href="#emergency">Emergency</a></nav>
      <time>{new Date(now).toLocaleString('en-US', { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: tz })}</time>
    </header>

    <main id="top">
      {active.map(a => <a key={a.id} className={`alertbar ${a.level}`} href="#weather"><b>{a.event}</b>{a.area && ` for ${a.area.replaceAll('; ', ', ')}`}{a.expires && `, until ${day(a.expires)}`}</a>)}

      <section className="now" aria-label="Right now">
        <Fact label="Weather alerts" value={!c ? '…' : c.alerts.data ? active.length || 'None' : '–'} sub={c && !c.alerts.data ? 'National Weather Service is not responding' : active.length ? active[0].event : `No active alerts in ${r.name}`} />
        <Fact label="LIRR trains running" value={!tr ? '…' : tr.rail.running ?? '–'} sub={!tr ? '' : tr.rail.late == null ? 'The MTA feed is not responding' : tr.rail.late === 0 ? 'None 5 or more minutes late' : `${tr.rail.late} running 5 or more minutes late`} warn={!!tr?.rail.late && tr.rail.late >= (tr.rail.running ?? 0) / 10} />
        <Fact label={`Tide at ${c?.tides.data?.station.name ?? 'the coast'}`} value={c?.tides.data ? `${c.tides.data.level_ft.toFixed(1)} ft` : c ? '–' : '…'} sub={surge == null ? (c && !c.tides.data ? 'NOAA is not responding' : '') : Math.abs(surge) < 0.05 ? 'As predicted' : `${Math.abs(surge).toFixed(1)} ft ${surge > 0 ? 'above' : 'below'} the predicted tide`} warn={(surge ?? 0) >= 1.5} />
        <Fact label={`${c?.forecast.data?.[0]?.name ?? 'Forecast'} in ${r.forecast_place}`} value={c?.forecast.data ? `${c.forecast.data[0].temp}°${c.forecast.data[0].unit}` : c ? '–' : '…'} sub={c?.forecast.data?.[0].short ?? ''} />
      </section>

      <section id="transit">
        <h2>Transit</h2>
        <div className="split">
          <div>
            <div className="pick">
              <label htmlFor="st">LIRR departures from</label>
              <select id="st" value={sel} onChange={e => choose(e.target.value)}>{r.stations.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
            </div>
            <Board b={board.data} failed={board.failed} now={now} time={time} />
            <p className="fresh">{board.data?.fetched_at && <><State s={board.data.status} /> Updated {time(board.data.fetched_at)}. {(old(board.data.fetched_at) || board.failed) && 'These times may not be real time.'}</>}</p>
          </div>
          <PortalMap reference={r} trains={tr?.rail.trains ?? []} gauges={c?.water.data ?? []} station={sel} onStation={choose} />
        </div>
        <ul className="key">{Object.entries(r.routes).filter(([id]) => r.lines.features.some(f => f.properties.id === id) && !['11', '12', '13'].includes(id)).map(([id, x]) => <li key={id}><i style={{ background: x.color }} />{x.name.replace(' Branch', '')}</li>)}<li><i className="gauge" />Water gauge</li></ul>

        <h3>Subway connections in Queens</h3>
        <div className="hubs">{tr?.subway.map(h => <article key={h.stop}>
          <h4>{h.name}</h4>
          {h.trains.length === 0 ? <p className="quiet">{h.status === 'unavailable' ? 'The MTA feed is not responding.' : 'No trains listed right now.'}</p>
            : <ul>{h.trains.map((t, i) => <li key={i}><b className="bullet" style={{ background: t.color ?? '#555', color: t.text_color ?? '#fff' }}>{t.line}</b><span>{t.destination}</span><strong>{mins(t.time, now)}</strong></li>)}</ul>}
        </article>)}</div>

        <h3>LIRR service notices</h3>
        {!tr ? <p className="quiet">Loading…</p> : tr.alerts.status === 'unavailable' ? <p className="quiet">The MTA notice feed is not responding.</p>
          : tr.alerts.items.length === 0 ? <p className="quiet">No notices right now.</p>
            : <ul className="notices">{tr.alerts.items.map(a => <li key={a.id}>{a.branches.length > 0 && <small>{a.branches.join(', ')}</small>}<b>{a.title}</b></li>)}</ul>}
      </section>

      <section id="weather">
        <h2>Weather &amp; coast</h2>
        {active.map(a => <article key={a.id} className={`warn ${a.level}`}><h3>{a.event}</h3><p>{a.headline}</p>{a.instruction && <p>{a.instruction}</p>}</article>)}
        <Block s={c?.forecast.status} what="The National Weather Service forecast">
          <ol className="forecast">{c?.forecast.data?.slice(0, 6).map(p => <li key={p.name} className={p.day ? '' : 'night'}><h4>{p.name}</h4><strong>{p.temp}°</strong><p>{p.short}</p><small>{p.rain_pct ? `${p.rain_pct}% chance of precipitation. ` : ''}Wind {p.wind}</small></li>)}</ol>
        </Block>
        <h3>Water levels</h3>
        <Block s={c?.water.status} what="The USGS gauge data">
          <div className="scroll"><table>
            <thead><tr><th>Gauge</th><th>Reading</th><th>Measured</th></tr></thead>
            <tbody>{sites.map(s => <tr key={s[0].site}><td>{s[0].name}</td><td>{s.map(w => <div key={w.measure}><b>{w.value.toLocaleString('en-US')}</b> {w.unit === 'ft^3/s' ? 'ft³/s' : w.unit} <small>{w.measure}</small></div>)}</td><td>{time(s[0].at)}</td></tr>)}</tbody>
          </table></div>
        </Block>
      </section>

      <section id="emergency">
        <h2>Emergency</h2>
        <p className="call">In an emergency, call <a href="tel:911">911</a>.</p>
        <p className="quiet">Live police, fire and ambulance calls are not shown: we have found no open data source for them in {r.name}.</p>
        <h3>Federal disaster declarations</h3>
        <Block s={c?.disasters.status} what="The FEMA list">
          <div className="scroll"><table>
            <thead><tr><th>Declared</th><th>Event</th><th>Type</th></tr></thead>
            <tbody>{c?.disasters.data?.slice(0, 8).map(d => <tr key={d.number}><td>{new Date(`${d.declared}T12:00:00Z`).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })}</td><td><a href={d.url}>{sentence(d.title)}</a></td><td>{({ DR: 'Major disaster', EM: 'Emergency', FM: 'Fire management' } as Record<string, string>)[d.type] ?? d.type}</td></tr>)}</tbody>
          </table></div>
        </Block>
      </section>
    </main>

    <footer>
      <h2>Where this comes from</h2>
      <p>Trains and notices: data from the MTA, stored and redistributed by this server. Not licensed or endorsed by the MTA. Arrival times are estimates.</p>
      <p>Weather: National Weather Service. Tides: NOAA Tides &amp; Currents. {c?.water.attribution} {c?.disasters.attribution}</p>
    </footer>
  </>
}

const mins = (t: number, now: number) => { const m = Math.max(0, Math.round((t * 1000 - now) / 60000)); return m === 0 ? 'Now' : `${m} min` }
const sentence = (s: string) => s.toLowerCase().replace(/(hurricane|tropical storm) \w|^\w/g, m => m.replace(/\b\w/g, x => x.toUpperCase())).replace(/covid/i, 'COVID')

function State({ s }: { s: Status }) { return <span className={`state ${s}`}>{STATE_TEXT[s]}</span> }

function Fact({ label, value, sub, warn }: { label: string; value: ReactNode; sub: string; warn?: boolean }) {
  return <div className={warn ? 'fact warn' : 'fact'}><span>{label}</span><strong>{value}</strong><small>{sub}</small></div>
}

function Block({ s, what, children }: { s?: Status; what: string; children: ReactNode }) {
  if (!s) return <p className="quiet">Loading…</p>
  if (s === 'unavailable') return <p className="quiet">{what} is not available right now.</p>
  return <>{s === 'stale' && <p className="quiet">{what} is delayed. Showing the last update.</p>}{children}</>
}

function Board({ b, failed, now, time }: { b: Departures | null; failed: boolean; now: number; time: (v: number) => string }) {
  if (!b) return <p className="quiet">{failed ? 'Departures are not available right now.' : 'Loading departures…'}</p>
  if (b.status === 'unavailable') return <p className="quiet">The MTA feed is not responding. Check the TrainTime app.</p>
  const rows = b.departures.filter(d => d.time * 1000 > now - 30000)
  if (!rows.length) return <p className="quiet">No upcoming departures are listed for {b.station}.</p>
  return <table className="board"><thead><tr><th>Leaves</th><th>To</th><th>Status</th></tr></thead><tbody>{rows.map(d => (
    <tr key={d.trip_id} className={d.cancelled ? 'off' : ''}>
      <td><b>{time(d.time)}</b><small>{mins(d.time, now)}</small></td>
      <td style={{ borderLeftColor: d.color ?? undefined }}><b>{d.destination}</b><small>{d.branch}</small></td>
      <td className={d.cancelled || (d.delay_min ?? 0) >= 5 ? 'late' : ''}>{d.cancelled ? 'Canceled' : d.delay_min == null ? 'Scheduled' : d.delay_min >= 1 ? `${d.delay_min} min late` : 'On time'}</td>
    </tr>))}</tbody></table>
}
