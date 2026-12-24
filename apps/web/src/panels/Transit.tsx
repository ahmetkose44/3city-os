// Ulaşım ve toplu taşıma: hatlar, canlı araçlar, gecikme ve doluluk; şehre gelişler (Maşti terminali, Malatya Havalimanı)
// ve güncel ulaşım haberleri.
import { useState } from 'react'
import type { Any, FC } from '../api'
import { usePoll } from '../hooks'
import { city } from '../i18n'
import { n0, n1 } from '../format'
import { RailCards } from './LiveUS'
import { VEHICLE_KINDS } from '../MapView'
import { Kpi, Mock, Pill, Section, Tabs } from '../ui'

// Havaalanları ayrı bölümse (canlı veri) bu ekranda yalnız otogar gelişleri kalır
const noAir = () => !!city()?.ui?.airports

export default function Transit({ tenant, fleet, lines, focus }: { tenant: string; fleet: Any; lines: FC | undefined; focus: (c: [number, number]) => void }) {
  const arr = usePoll<Any>('/api/v1/city/arrivals', tenant, 30000).data
  const [line, setLine] = useState<string | null>(null)
  const [tab, setTab] = useState<'news' | 'air' | 'bus'>('news')
  const V: Any[] = (fleet?.features ?? []).map((f: Any) => ({ ...f.properties, coords: f.geometry.coordinates }))
  const pt = V.filter(v => v.kind === 'tram' || v.kind === 'bus')
  const L = (lines?.features ?? []).map(f => f.properties)
  const late = pt.filter(v => v.delay_min > 3).length
  const avgLoad = pt.reduce((a, v) => a + (v.load_pct ?? 0), 0) / Math.max(1, pt.length)
  const sel = L.find(l => l.id === line)
  return (
    <>
      <div className="kpis">
        <Kpi label="Seferdeki araç" value={`${pt.length}`} sub={`${L.length} hat · trambüs ve otobüs`} />
        <Kpi label="Gecikmeli" value={n0(late)} sub="3 dk üstü" level={late > 4 ? 'warn' : undefined} />
        <Kpi label="Ortalama doluluk" value={`%${n0(avgLoad)}`} sub="araç içi sayaç" />
        <Kpi label="Bugün gelen yolcu" value={n0(arr?.pax_today)} sub={noAir() ? arr?.places?.terminal?.name : 'havalimanı + Maşti'} />
      </div>
      <RailCards focus={focus} />
      <Section title="Haritadaki araçlar" note="Her araç türü ayrı renkte yanıp sönen bir ışıktır. Üzerine tıklayınca hangi araç ya da hangi hat olduğu görünür.">
        <div className="legend-row">{VEHICLE_KINDS.map(([k, l, c]) => {
          const s = fleet?.summary?.find((x: Any) => x.kind === k)
          return <span key={k}><i className="dot" style={{ background: c, boxShadow: `0 0 6px ${c}` }} />{l} {s ? `${s.active}/${s.total}` : ''}</span>
        })}</div>
      </Section>
      <Section title="Hatlar" right={lines?.features.some(f => f.properties.is_mock) ? <Mock /> : undefined}
        note={city()?.country === 'US' ? 'LIRR trains are live (MTA). NICE bus routes and stops are real; bus positions are simulated until NICE provides a live feed.' : 'T1 trambüs güzergâhı ve durakları gerçektir (OSM). Otobüs hatları temsilidir; belediyenin GTFS verisi gelince değişir.'}>
        <table className="tbl"><thead><tr><th>Hat</th><th>Araç</th><th>Gecikme</th><th>Doluluk</th></tr></thead><tbody>
          {L.map(l => {
            const vs = pt.filter(v => v.line_id === l.id)
            const d = vs.reduce((a, v) => a + (v.delay_min ?? 0), 0) / Math.max(1, vs.length)
            const ld = vs.reduce((a, v) => a + (v.load_pct ?? 0), 0) / Math.max(1, vs.length)
            return <tr key={l.id} className={line === l.id ? 'sel' : ''} onClick={() => { setLine(line === l.id ? null : l.id); if (vs[0]) focus(vs[0].coords) }}>
              <td><b style={{ color: l.color }}>━</b> {l.name}<small>{n1(l.km)} km{l.is_mock ? ' · temsili' : ''}</small></td>
              <td>{vs.length}</td><td className={d > 3 ? 'lv-warn' : ''}>{n1(d)} dk</td>
              <td><span className="lvl" style={{ width: 60 }}><span style={{ width: `${ld}%`, background: ld > 85 ? 'var(--critical)' : ld > 65 ? 'var(--warning)' : 'var(--good)' }} /></span> %{n0(ld)}</td>
            </tr>
          })}
        </tbody></table>
      </Section>
      {sel && (
        <Section title={`${sel.name}: araçlar`}>
          <table className="tbl"><thead><tr><th>Araç</th><th>Sonraki durak</th><th>Hız</th><th>Doluluk</th><th>Gecikme</th></tr></thead><tbody>
            {pt.filter(v => v.line_id === sel.id).map(v => <tr key={v.id} onClick={() => focus(v.coords)}>
              <td>{v.name}<small>{v.plate}</small></td><td>{v.next_stop ?? '—'}</td><td>{n0(v.speed_kmh)} km/sa</td><td>%{n0(v.load_pct)}</td>
              <td className={v.delay_min > 3 ? 'lv-warn' : ''}>{n1(v.delay_min)} dk</td></tr>)}
          </tbody></table>
        </Section>
      )}
      <Section title="Şehre gelişler ve ulaşım haberleri" right={arr?.flights_live ? <Pill level="ok">Uçuşlar canlı · OpenSky</Pill> : <Mock />}
        note={<>{arr?.source} {!noAir() && arr?.live_status && <>Canlı kaynak durumu: uçaklar {arr.live_status.aircraft}; havalimanı gelişleri {arr.live_status.arrivals}.</>}</>}>
        <Tabs items={[['news', 'Güncel haberler'], ...(noAir() ? [] : [['air', arr?.places?.airport?.name ?? 'Malatya Havalimanı'] as ['air', string]]), ['bus', arr?.places?.terminal?.name ?? 'Maşti terminali']]} value={tab} onChange={setTab} />
        <div style={{ marginTop: 8 }}>
          {tab === 'news' && <ul className="news">{(arr?.news ?? []).map((n: Any, i: number) => (
            <li key={i}><time>{n.t}</time><span>{n.kind === 'ucak' ? '✈' : '🚌'}</span><div>{n.text}<small>{n.sub}</small></div></li>
          ))}{arr && !arr.news.length && <li><time /> <span /> <div>Son saatlerde geliş yok.</div></li>}</ul>}
          {tab === 'air' && <table className="tbl"><thead><tr><th>Plan</th><th>Havayolu</th><th>Nereden</th><th>Tahmini</th><th>Durum</th></tr></thead><tbody>
            {(arr?.flights ?? []).map((f: Any) => <tr key={f.id} onClick={() => focus([arr.places.airport.lon, arr.places.airport.lat])}>
              <td>{f.planned || '—'}</td><td>{f.callsign ?? f.airline}</td><td>{f.from}</td><td>{f.eta}</td>
              <td><Pill level={f.landed ? 'ok' : f.delay_min ? 'warn' : 'ok'}>{f.status}</Pill></td></tr>)}
          </tbody></table>}
          {tab === 'bus' && <table className="tbl"><thead><tr><th>Plan</th><th>Nereden</th><th>Firma</th><th>Tahmini</th><th>Durum</th></tr></thead><tbody>
            {(arr?.buses ?? []).map((b: Any) => <tr key={b.id} onClick={() => focus([arr.places.terminal.lon, arr.places.terminal.lat])}>
              <td>{b.planned}</td><td>{b.from}</td><td>{b.firm}</td><td>{b.eta}</td>
              <td><Pill level={b.delay_min && !b.arrived ? 'warn' : 'ok'}>{b.status}</Pill></td></tr>)}
          </tbody></table>}
        </div>
      </Section>
    </>
  )
}
