import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import SmartRouting from './SmartRouting'
import { ForecastCard } from './LiveUS'
import { AirSatCard, HeatCard, WeatherCard } from './EnvSat'
import { Bars, LineChart } from '../charts'
import { n0, n1, tl } from '../format'
import { usePoll } from '../hooks'
import { Mock, Pill, Section } from '../ui'

const LOS_LEVEL: Record<string, string> = { A: 'ok', B: 'ok', C: 'ok', D: 'warn', E: 'crit', F: 'crit' }
const BAND_COLOR: Record<string, string> = { ok: 'var(--good)', warn: 'var(--warning)', crit: 'var(--critical)' }

/** part verilirse yalnız hava ya da yalnız trafik bölümü çizilir. */
export default function Mobility({ part, tenant, notify, onPlan, focus }: { part?: 'weather' | 'traffic'; tenant: string; notify: (m: string) => void; onPlan: (fc: FC | null) => void; focus: (c: [number, number]) => void }) {
  const air = usePoll<Any>('/api/v1/mobility/air', tenant, 30000).data
  const jn = usePoll<Any>('/api/v1/mobility/junctions', tenant, 30000)
  const [sel, setSel] = useState<string | null>(null)
  const [ts, setTs] = useState<Any[]>([])
  const stations: Any[] = air?.stations ?? []
  const cur = stations.find(s => s.id === sel) ?? stations[0]

  useEffect(() => {
    if (!cur) return
    Promise.all(['pm10', 'pm25', 'no2'].map(a => api.get<Any>(`/api/v1/timeseries?entity=${encodeURIComponent(cur.id)}&attr=${a}&hours=48`)))
      .then(([a, b, c]) => setTs([{ name: 'PM10', points: a.points }, { name: 'PM2.5', points: b.points }, { name: 'NO₂', points: c.points }]))
  }, [cur?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const propose = async (on: boolean) => {
    try {
      const r = await api.post<Any>('/api/v1/actions', { action: 'signal_plan', target: 'Kent merkezi sinyalize kavşaklar', params: { on }, reason: on ? 'Zirve saat gecikmesini azaltmak için uyarlanabilir plan' : 'Sabit plana dönüş' })
      notify(r.message)
    } catch (e) { notify(String((e as Error).message)) }
  }

  const j = jn.data
  return (
    <>
      {part !== 'traffic' && <><ForecastCard />
      <WeatherCard tenant={tenant} /></>}
      {part !== 'weather' && <SmartRouting tenant={tenant} notify={notify} onPlan={onPlan} />}
      {part !== 'traffic' && <><AirSatCard tenant={tenant} focus={focus} />
      <HeatCard tenant={tenant} focus={focus} />
      <Section title="Hava kalitesi istasyonları, anlık PM10" right={<Mock />} note={air?.source}>
        <Bars rows={stations.filter(s => s.values.pm10 != null).map(s => ({ label: s.name.replace('Hava istasyonu ', ''), value: s.values.pm10, color: BAND_COLOR[s.status.level], status: s.status.level, note: s.status.label }))}
          unit="µg/m³" format={n0} />
      </Section>
      </>}
      {cur && part !== 'traffic' && (
        <Section title={`${cur.name}: 48 saat`} right={
          <select value={cur.id} onChange={e => setSel(e.target.value)}>{stations.map(s => <option key={s.id} value={s.id}>{s.name.replace('Hava istasyonu ', '')}</option>)}</select>
        }>
          <LineChart series={ts} unit="µg/m³" thresholds={[{ v: 50, label: 'PM10 HKİ İyi' }]} />
        </Section>
      )}
      {j && part !== 'weather' && (
        <>
          <Section title="Uyarlanabilir sinyal planı" right={j.adaptive_on ? <Pill level="ok">Açık</Pill> : <Pill level="warn">Kapalı</Pill>} note={j.model}>
            <div className="compare">
              <div><span>Zaman tasarrufu</span><b>{n0(j.adaptive_total.veh_hours_saved_year)}</b><small>araç-saat/yıl</small></div>
              <div><span>Ekonomik fayda</span><b>{tl(j.adaptive_total.tl_saved_year)}</b><small>yıllık</small></div>
              <div><span>CO₂ azaltımı</span><b>{n1(j.adaptive_total.co2_t_saved_year)}</b><small>ton/yıl</small></div>
            </div>
            <button className="primary" onClick={() => propose(!j.adaptive_on)}>{j.adaptive_on ? 'Sabit plana dönüşü onaya gönder' : 'Uyarlanabilir planı onaya gönder'}</button>
          </Section>
          <Section title="Kavşak hizmet düzeyleri (HCM)" right={<Mock />}>
            <table className="tbl">
              <thead><tr><th>Kavşak</th><th>Hacim araç/sa</th><th>Gecikme sn</th><th>LOS</th><th>Planla</th></tr></thead>
              <tbody>{j.junctions.map((x: Any) => (
                <tr key={x.id}><td>{x.name}</td><td>{n0(x.volume_veh_h)}</td><td>{n1(x.delay_s)}</td>
                  <td><Pill level={LOS_LEVEL[x.los]}>{x.los}</Pill></td>
                  <td>{x.adaptive_benefit.los_before} → {x.adaptive_benefit.los_after}</td></tr>
              ))}</tbody>
            </table>
          </Section>
        </>
      )}
    </>
  )
}
