// Kaza, kapanma ve yol çalışması (New York paketleri): 511NY ve TomTom, her olay bir kez, kaynağı ve saatiyle. Yalnız gerçek veri.
import { useState } from 'react'
import type { Any } from '../api'
import { bcp47, tz } from '../i18n'
import { ROAD_EVENT } from '../roadEvents'
import { Pill, Section } from '../ui'

const FEW = 12
const when = (v?: string | null) => {
  if (!v) return '—'
  const d = new Date(v), day = (x: Date) => x.toLocaleDateString('en-CA', { timeZone: tz() })
  return d.toLocaleString(bcp47(), { ...(day(d) === day(new Date()) ? {} : { month: 'short', day: 'numeric' }), hour: 'numeric', minute: '2-digit', timeZone: tz() })
}
const STATE: Record<string, [string, string]> = {
  live: ['ok', 'LIVE'], stale: ['warn', 'Delayed data'], unavailable: ['warn', 'Not available'], not_configured: ['warn', '511NY not connected'],
}
const GROUPS: [string, string, string[]][] = [['all', 'All', []], ['crash', 'Crashes', ['crash', 'incident']], ['closure', 'Closures', ['closure', 'lane']], ['roadwork', 'Roadwork', ['roadwork']]]

export default function RoadEvents({ data, focus }: { data: Any; focus: (c: [number, number]) => void }) {
  const [group, setGroup] = useState('all')
  const [more, setMore] = useState(false)
  if (!data) return null
  const kinds = GROUPS.find(g => g[0] === group)![2]
  const rows: Any[] = data.events.filter((e: Any) => !kinds.length || kinds.includes(e.kind))
  const [level, label] = STATE[data.state.status] ?? STATE.unavailable
  return (
    <Section title="Road incidents" right={<Pill level={level}>{label}</Pill>} note={<>
      {data.state.data_shown && <><a href="https://511ny.org" target="_blank" rel="noreferrer">powered by 511NY</a>. <span>Provided as is, without warranty. Restrictions posted on the road take precedence.</span> <span>Last update</span>: <span>{when(data.state.fetched_at)}</span>. </>}<span>TomTom last update</span>: <span>{when(data.tomtom.updated)}</span></>}>
      {data.state.status === 'not_configured' && <p className="note">Only TomTom records are shown until 511NY access is added to the settings file.</p>}
      {data.state.status === 'unavailable' && <p className="note">511NY is not answering right now. Only TomTom records are shown.</p>}
      <div className="seg">{GROUPS.map(([k, l, ks]) => <button key={k} className={group === k ? 'on' : ''} onClick={() => { setGroup(k); setMore(false) }}>
        <span>{l}</span> <span>{String(ks.length ? data.events.filter((e: Any) => ks.includes(e.kind)).length : data.events.length)}</span></button>)}</div>
      {rows.length ? <ul className="feed">{rows.slice(0, more ? 200 : FEW).map(e => <li key={e.id} onClick={() => focus([e.lon, e.lat])} style={{ cursor: 'pointer' }}>
        <b><span style={{ color: ROAD_EVENT[e.kind][1] }}>●</span> <span>{ROAD_EVENT[e.kind][0]}</span>{e.road && <> · <span>{e.road}</span></>}{e.direction && <> <span>{e.direction}</span></>}</b>
        {e.text && <small>{e.text}</small>}
        {e.lanes && <small>{e.lanes}</small>}
        <small><span>{[e.source, ...e.also].join(' + ')}</span> · <span>updated</span> <span>{when(e.updated)}</span>{e.end && <> · <span>until</span> <span>{when(e.end)}</span></>}</small>
      </li>)}</ul> : <p className="note">No records right now.</p>}
      {rows.length > FEW && <button className="link" onClick={() => setMore(!more)}>{more ? 'Show less' : 'Show all'}</button>}
    </Section>
  )
}
