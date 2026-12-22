// Ücretsiz çevre kaynakları: hava tahmini ve ekip uyarıları (Open-Meteo), uydudan hava kirliliği (Sentinel-5P),
// yaz ısı adası (Landsat). Uydu kartları CDSE hesabı yoksa nasıl açılacağını söyler.
import { useState } from 'react'
import { bcp47, tz } from '../i18n'
import type { Any } from '../api'
import { LineChart } from '../charts'
import { latLon, n0, n1 } from '../format'
import { usePoll } from '../hooks'
import { degreeDiff, degrees, imperial } from '../units'
import { Pill, Section } from '../ui'

const deg = (v: number) => n0(Math.round(v) || 0)   // -0 yerine 0
const LV: Record<string, 'warn' | 'crit'> = { watch: 'warn', alert: 'crit' }
const hhTR = (ts: string) => new Date(ts).toLocaleString(bcp47(), { weekday: 'short', hour: '2-digit', minute: '2-digit', timeZone: tz() })
const dTR = (d: string) => new Date(d + 'T12:00:00').toLocaleDateString(bcp47(), { weekday: 'short', day: 'numeric', month: 'short' })

// Aynı uyarı birden çok noktada çıkarsa tek satır: en kötü değer, etkilenen yerler, en erken başlangıç
function group(ws: Any[]) {
  const m = new Map<string, Any>()
  for (const x of ws) {
    const g = m.get(x.key)
    if (!g) { m.set(x.key, { ...x, points: [x.point] }); continue }
    g.points.push(x.point)
    if (x.level === 'alert') g.level = 'alert'
    g.value = x.key === 'buzlanma' || x.key === 'don' ? Math.min(g.value, x.value) : Math.max(g.value, x.value)
    if (x.at < g.at) g.at = x.at
  }
  return [...m.values()].sort((a, b) => (a.level === 'alert' ? 0 : 1) - (b.level === 'alert' ? 0 : 1))
}

export function WeatherCard({ tenant }: { tenant: string }) {
  const w = usePoll<Any>('/api/v1/env/weather', tenant, 600000).data
  const [pid, setPid] = useState('merkez')
  const p = w?.points?.find((x: Any) => x.id === pid) ?? w?.points?.[0]
  return (
    <Section title="Hava tahmini ve ekip uyarıları (72 saat)" note={`${w?.source ?? 'Open-Meteo'}. Uyarılar önümüzdeki 24 saate bakar: kar ≥ 2 cm, sıfır altı ve ıslak zemin (buzlanma), yağışsız -3 °C altı (kuru don), rüzgâr hamlesi ≥ 50 km/sa, yağış ≥ 15 mm.`}
      right={w?.points?.length ? <select value={p?.id} onChange={e => setPid(e.target.value)}>{w.points.map((x: Any) => <option key={x.id} value={x.id}>{x.name}</option>)}</select> : undefined}>
      {!w ? <p className="muted">Yükleniyor…</p> : !w.points.length ? <p className="muted">Tahmin henüz alınmadı (env-feed servisi saatte bir çeker).</p> : (
        <>
          <ul className="incidents">
            {(p?.warnings ?? []).length === 0 && <li><Pill level="ok">Uyarı yok</Pill><small>{p?.name}: önümüzdeki 24 saatte ekip gerektiren hava beklenmiyor.</small></li>}
            {(p?.warnings ?? []).map((x: Any) => (
              <li key={x.key}><Pill level={LV[x.level]}>{x.label}</Pill> {p.name} · {x.key === 'buzlanma' || x.key === 'don' ? 'en düşük' : 'en çok'} <b>{n1(x.value)} {x.unit}</b>
                <small>{hhTR(x.at)} civarı başlıyor · {x.team}</small></li>))}
          </ul>
          {w.warnings.length > 0 && <p className="muted"><small><b>Kent genelinde:</b> {group(w.warnings).map((g: Any) =>
            `${g.label} ${n1(g.value)} ${g.unit} (${g.points.join(', ')})`).join(' · ')}</small></p>}
          {p && <>
            <table className="tbl" style={{ marginTop: 8 }}><thead><tr><th>Gün</th><th>En düşük / yüksek</th><th>Kar</th><th>Yağış</th><th>Rüzgâr hamlesi</th></tr></thead><tbody>
              {p.days.map((d: Any) => <tr key={d.date}><td>{dTR(d.date)}</td><td>{deg(degrees(d.tmin))}° / {deg(degrees(d.tmax))}°</td><td>{d.snow_cm ? `${n1(d.snow_cm)} cm` : '—'}</td>
                <td>{d.precip_mm ? `${n1(d.precip_mm)} mm` : '—'}</td><td>{n0(d.gust_kmh)} km/sa</td></tr>)}
            </tbody></table>
            <LineChart height={140} unit={imperial() ? '°F' : '°C'} thresholds={[{ v: degrees(0), label: 'Don' }]}
              series={[{ name: 'Sıcaklık', points: p.hours.map((h: Any) => ({ t: h.ts, v: degrees(h.temp_c) })) }]} />
          </>}
        </>
      )}
    </Section>
  )
}

function SatOff({ what }: { what: string }) {
  return <p className="muted">{what} için ücretsiz Copernicus Data Space hesabı gerekiyor. <code>.env</code> dosyasına <code>CDSE_CLIENT_ID</code> ve <code>CDSE_CLIENT_SECRET</code> eklenince otomatik açılır (docs/cevre-kaynaklari.md).</p>
}

export function AirSatCard({ tenant, focus }: { tenant: string; focus: (c: [number, number]) => void }) {
  const [gas, setGas] = useState<'NO2' | 'SO2'>('NO2')
  const d = usePoll<Any>(`/api/v1/env/air?gas=${gas}`, tenant, 1800000).data
  const st = usePoll<Any>('/api/v1/env/status', tenant, 600000).data
  const zones: Any[] = d?.zones?.features ?? []
  const high = zones.filter(z => z.properties.ratio != null).sort((a, b) => b.properties.ratio - a.properties.ratio).slice(0, 6)
  return (
    <Section title="Uydudan hava kirliliği (Sentinel-5P)" note={d?.note}
      right={<select value={gas} onChange={e => setGas(e.target.value as 'NO2' | 'SO2')}><option value="NO2">NO₂ (trafik, ısınma)</option><option value="SO2">SO₂ (kömür)</option></select>}>
      {st && !st.cdse.enabled && !d?.series?.length ? <SatOff what="Uydu hava kirliliği" /> : !d?.series?.length ? <p className="muted">İlk veriler bekleniyor.</p> : (
        <>
          {d.coverage?.asked > 0 && <p className="muted"><small>Kapsama (son 30 gün): ölçümlerin %{n0(d.coverage.pct)}'i dolu, {d.coverage.days}/{d.coverage.days_asked} günde en az bir bölgede değer var.
            {d.coverage.pct < 50 ? ' Boş günler bulut, kar ve kalite elemesinden; kışın olağan.' : ''}</small></p>}
          <LineChart height={140} unit={d.unit} series={[{ name: `${gas} kent ortalaması`, points: d.series.map((s: Any) => ({ t: s.day + 'T12:00:00Z', v: s.mean })) }]} />
          <table className="tbl"><thead><tr><th>Bölge (≈ 10 km)</th><th>{dTR(d.day)}</th><th>30 gün ortancası</th><th>Oran</th></tr></thead><tbody>
            {high.map(z => { const c = z.geometry.coordinates[0]; const lon = (c[0][0] + c[2][0]) / 2, lat = (c[0][1] + c[2][1]) / 2
              return <tr key={z.id} onClick={() => focus([lon, lat])} style={{ cursor: 'pointer' }}><td>{latLon(lat, lon)}</td><td>{n1(z.properties.value)}</td>
                <td>{n1(z.properties.baseline)}</td><td><Pill level={z.properties.ratio >= 1.5 ? 'crit' : z.properties.ratio >= 1.2 ? 'warn' : 'ok'}>×{n1(z.properties.ratio)}</Pill></td></tr> })}
          </tbody></table>
        </>
      )}
      {st?.cdse?.enabled && <p className="muted"><small>Copernicus kotası bu ay: {n0(st.cdse.used)} / {n0(st.cdse.budget)} istek · {n0(st.cdse.pu_used)} / {n0(st.cdse.pu_budget)} işlem birimi (PU){Object.values(st.cdse.errors ?? {}).length ? ` · son hata: ${Object.values(st.cdse.errors)[0]}` : ''}</small></p>}
    </Section>
  )
}

export function HeatCard({ tenant, focus }: { tenant: string; focus: (c: [number, number]) => void }) {
  const d = usePoll<Any>('/api/v1/env/heat', tenant, 3600000).data
  const st = usePoll<Any>('/api/v1/env/status', tenant, 600000).data
  return (
    <Section title={`Yaz ısı adası (Landsat)${d?.period ? ' · ' + d.period.replace('-yaz', ' yazı') : ''}`} note={d?.note}>
      {st && !st.cdse.enabled && !d?.period ? <SatOff what="Isı adası haritası" /> : !d?.period ? <p className="muted">Yaz bileşimi hesaplanıyor.</p> : (
        <>
          {d.total > 0 && d.measured < d.total && <p className="muted"><small>{d.measured}/{d.total} mahallenin değeri var; kalanlar sırayla alınıyor (dakika sınırına göre).</small></p>}
          <p>Kent ortalaması <b>{n1(d.city_mean_c)} °C</b>. Ağaçlandırma, gölgelik ve açık renkli çatı için öncelikli mahalleler:</p>
          <table className="tbl"><thead><tr><th>En sıcak mahalleler</th><th>Ortalama</th><th>Fark</th></tr></thead><tbody>
            {d.hottest.map((r: Any) => <tr key={r.id} onClick={() => focus([r.lon, r.lat])} style={{ cursor: 'pointer' }}><td>{r.name}</td><td>{n1(r.mean_c)} °C</td>
              <td><Pill level={r.anomaly >= 3 ? 'crit' : 'warn'}>+{n1(degreeDiff(r.anomaly))}</Pill></td></tr>)}
          </tbody></table>
          <p className="muted"><small>En serin: {d.coolest.map((r: Any) => `${r.name} (${n1(r.anomaly)})`).join(', ')}</small></p>
        </>
      )}
    </Section>
  )
}
