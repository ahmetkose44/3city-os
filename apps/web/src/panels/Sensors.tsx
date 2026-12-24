// Akıllı sensörler: mikro hava sensör ağı (sıcak nokta → denetim), akıllı aydınlatma direkleri, bağlantılı araç (V2X).
import { useEffect, useState } from 'react'
import { bcp47, tz } from '../i18n'
import { api, type Any } from '../api'
import { LineChart } from '../charts'
import { n0 } from '../format'
import { AIR_COLORS } from '../MapView'
import { Kpi, Mock, Pill, Section, Tabs } from '../ui'

const fmt = (iso: string) => new Date(iso).toLocaleString(bcp47(), { timeZone: tz(), hour: '2-digit', minute: '2-digit', day: 'numeric', month: 'short' })
const HS: Record<string, [string, string]> = { open: ['crit', 'Açık'], dispatched: ['warn', 'Denetim gönderildi'], closed: ['ok', 'Kapandı'] }

export default function Sensors({ air, poles, reload, focus, notify }: {
  air: Any; poles: Any; reload: () => void; focus: (c: [number, number]) => void; notify: (m: string) => void
}) {
  const [tab, setTab] = useState<'air' | 'poles' | 'v2x'>('air')
  return (<>
    <Tabs items={[['air', 'Hava mikro sensörleri'], ['poles', 'Akıllı direkler'], ['v2x', 'Bağlantılı araç']]} value={tab} onChange={setTab} />
    {tab === 'air' && <Air d={air} reload={reload} focus={focus} notify={notify} />}
    {tab === 'poles' && <Poles d={poles} reload={reload} focus={focus} notify={notify} />}
    {tab === 'v2x' && <V2X notify={notify} focus={focus} />}
  </>)
}

function Air({ d, reload, focus, notify }: { d: Any; reload: () => void; focus: (c: [number, number]) => void; notify: (m: string) => void }) {
  if (!d) return <div className="empty">Yükleniyor…</div>
  const feats = d.sensors.features.map((f: Any) => f.properties)
  const open = d.hotspots.filter((h: Any) => h.status === 'open')
  const worst = [...feats].sort((a: Any, b: Any) => b.pm25 - a.pm25).slice(0, 6)
  const send = (h: Any) => api.post<Any>(`/api/v1/sensors/air/hotspots/${h.id}/dispatch`).then(r => { notify(`Denetim kaydı ${r.complaint_id} açıldı, zabıtaya yönlendirildi`); reload() }).catch(e => notify(String(e.message ?? e)))
  return (<>
    <div className="kpis">
      <Kpi label="Sensör" value={n0(feats.length)} sub="mikro PM2.5 / PM10 / NO₂, 5 dk'da bir" />
      <Kpi label="Şehir medyanı" value={d.city_median != null ? `${d.city_median} µg/m³` : '—'} sub={d.city_level} level={d.city_median <= 35 ? 'ok' : d.city_median <= 55 ? 'warn' : 'crit'} />
      <Kpi label="Sıcak nokta" value={n0(open.length)} sub={`${d.hotspots.filter((h: Any) => h.status === 'dispatched').length} noktaya denetim gitti`} level={open.length ? 'crit' : 'ok'} />
    </div>
    <Section title="Şehir PM2.5 (son 24 saat)" right={<Mock />}>
      <LineChart series={[{ name: 'Medyan', points: d.hourly.map((p: Any) => ({ t: p.h, v: p.med })) }, { name: 'En yüksek sensör', points: d.hourly.map((p: Any) => ({ t: p.h, v: p.max })), dashed: true }]} unit="µg/m³" height={150} thresholds={[{ v: 55, label: 'Sağlıksız' }]} />
    </Section>
    <Section title="Sıcak noktalar ve denetim" note={`Kural: sensör, ${(d.rules.radius_m / 1000).toLocaleString(bcp47())} km içindeki sensörlerin medyanının ${d.rules.ratio} katını ve ${d.rules.min} µg/m³'ü aşarsa yerel kaynak vardır. ${d.rules.auto} µg/m³ üstünde denetim kendiliğinden gider. Pekin'de bu yöntem kaynağı sokak düzeyinde bulur.`}>
      {d.hotspots.length === 0 ? <p className="muted">Son 24 saatte sıcak nokta yok.</p> :
        <table className="tbl"><thead><tr><th>Sensör</th><th>PM2.5</th><th>Çevresi</th><th>Olası kaynak</th><th>Durum</th><th></th></tr></thead><tbody>
          {d.hotspots.map((h: Any) => <tr key={h.id} onClick={() => focus([h.lon, h.lat])} style={{ cursor: 'pointer' }}>
            <td>{h.sensor_id}<br /><small className="muted">{h.neighborhood} · {fmt(h.detected_at)}</small></td><td><b>{Math.round(h.pm25)}</b></td><td>{Math.round(h.background)}</td>
            <td><small>{h.likely_source}</small></td><td><Pill level={HS[h.status][0]}>{HS[h.status][1]}</Pill>{h.complaint_id && <small className="muted"> {h.complaint_id}</small>}</td>
            <td>{h.status === 'open' && <button className="btn ghost" onClick={e => { e.stopPropagation(); send(h) }}>Denetim gönder</button>}</td></tr>)}
        </tbody></table>}
    </Section>
    <Section title="En yüksek ölçümler">
      <table className="tbl"><tbody>{worst.map((s: Any) => <tr key={s.id}><td>{s.id}</td><td>{s.neighborhood}</td><td><b>{s.pm25}</b> µg/m³</td><td><small>{s.level_tr}</small></td></tr>)}</tbody></table>
      <div className="legend-row">{d.bands.map((b: Any) => <span key={b.key}><i className="dot" style={{ background: (AIR_COLORS as Any)[b.key] }} />{b.label}</span>)}</div>
    </Section>
    <p className="note">{d.note}</p>
  </>)
}

function Poles({ d, reload, focus, notify }: { d: Any; reload: () => void; focus: (c: [number, number]) => void; notify: (m: string) => void }) {
  if (!d) return <div className="empty">Yükleniyor…</div>
  const feats = d.poles.features
  const act = (e: Any, action: string) => api.post<Any>(`/api/v1/sensors/poles/events/${e.id}/handle`, { action })
    .then(r => { notify(r.incident_id ? 'Olay kaydı açıldı, zabıta ve 112 bilgilendirildi' : 'Olay kapatıldı'); reload() }).catch(x => notify(String(x.message ?? x)))
  const at = (id: string) => { const f = feats.find((x: Any) => x.id === id); if (f) focus(f.geometry.coordinates) }
  const open = d.events.filter((e: Any) => e.status === 'open')
  return (<>
    <div className="kpis">
      <Kpi label="Akıllı direk" value={n0(feats.length)} sub={`${d.on} yanıyor · ${d.fault} arızalı`} level={d.fault ? 'warn' : 'ok'} />
      <Kpi label="Bugünkü enerji" value={`${d.kwh_today.toLocaleString(bcp47())} kWh`} sub={`eski armatürle ${d.kwh_old_today.toLocaleString(bcp47())} kWh · %${d.saving_pct} tasarruf`} level="ok" />
      <Kpi label="Açık olay" value={n0(open.length)} sub={`${open.filter((e: Any) => e.kind === 'sos').length} acil çağrı`} level={open.some((e: Any) => e.kind === 'sos') ? 'crit' : 'ok'} />
    </div>
    <Section title="Direk olayları" right={<Mock />} note="Acil çağrı butonuna basılınca kamera görüntüsü ve iki yönlü ses operatöre açılır; operatör olay kaydı açıp zabıta ve 112'yi bilgilendirir.">
      {d.events.length === 0 ? <p className="muted">Son 24 saatte olay yok.</p> :
        <table className="tbl"><tbody>{d.events.map((e: Any) => <tr key={e.id} onClick={() => at(e.pole_id)} style={{ cursor: 'pointer' }}>
          <td><Pill level={e.status === 'open' ? (e.kind === 'sos' ? 'crit' : 'warn') : 'ok'}>{e.kind_tr}</Pill></td>
          <td>{e.pole_id} · {e.road_name}<br /><small className="muted">{fmt(e.ts)} · {e.detail}</small></td>
          <td>{e.status === 'open' ? (e.kind === 'sos' ? <><button className="btn ghost" onClick={x => { x.stopPropagation(); act(e, 'dispatch') }}>Ekip gönder</button> <button className="btn ghost" onClick={x => { x.stopPropagation(); act(e, 'false_alarm') }}>Yanlış alarm</button></>
            : e.kind === 'fault' ? <button className="btn ghost" onClick={x => { x.stopPropagation(); act(e, 'repair') }}>Onarıldı</button> : <button className="btn ghost" onClick={x => { x.stopPropagation(); act(e, 'false_alarm') }}>Kapat</button>)
            : <small className="muted">{e.handled_by}</small>}</td></tr>)}</tbody></table>}
    </Section>
    <Section title="Direklerdeki donanım">
      <ul className="incidents">
        <li><b>Uyarlanır LED aydınlatma</b><small>Gün batımından 23:00'e %100, gece %40 (hareket algılanınca %100), gündüz kapalı.</small></li>
        <li><b>{d.capabilities.camera} kamera · {d.capabilities.air} hava · {d.capabilities.noise} gürültü sensörü</b><small>Kamera analitiği kalabalık ve kazayı, gürültü sensörü gece eşik aşımını bildirir.</small></li>
        <li><b>{d.capabilities['5g']} 5G küçük hücre · {d.capabilities.ev} şarj noktası · {d.capabilities.sos} acil çağrı butonu</b><small>Operatörler direğe kira öder; şarj ücretli.</small></li>
      </ul>
    </Section>
    <p className="note">{d.note}</p>
  </>)
}

function V2X({ notify, focus }: { notify: (m: string) => void; focus: (c: [number, number]) => void }) {
  const [d, setD] = useState<Any>(null)
  useEffect(() => { const load = () => api.get<Any>('/api/v1/v2x/spat').then(setD).catch(() => null); load(); const i = setInterval(load, 2000); return () => clearInterval(i) }, [])
  const prio = (j: Any, vehicle: string) => api.post('/api/v1/v2x/priority', { junction_id: j.junction_id, vehicle, approach: 'KG' })
    .then(() => notify(`${j.name}: ${vehicle} için kuzey-güney yönüne öncelik verildi`)).catch(e => notify(String(e.message ?? e)))
  if (!d) return <div className="empty">Yükleniyor…</div>
  const col = (s: string) => (s === 'yeşil' ? 'ok' : s === 'sarı' ? 'warn' : 'crit')
  return (<>
    <Section title="Kavşak sinyal yayını (SPaT)" right={<Mock />} note={<>Bağlantılı araçlar ve navigasyon uygulamaları her kavşağın anlık fazını ve değişime kalan süreyi alır. Yeşil dalga önerisi sürücüye kavşağa yeşilde varacağı hızı söyler. {d.standard}. {d.note}</>}>
      <table className="tbl"><thead><tr><th>Kavşak</th><th>K-G</th><th>D-B</th><th>Değişime</th><th>Öneri (250 m)</th><th>Öncelik</th></tr></thead><tbody>
        {d.junctions.map((j: Any) => <tr key={j.junction_id} onClick={() => focus([j.lon, j.lat])} style={{ cursor: 'pointer' }}>
          <td>{j.name}</td><td><Pill level={col(j.phase.KG)}>{j.phase.KG}</Pill></td><td><Pill level={col(j.phase.DB)}>{j.phase.DB}</Pill></td>
          <td><b>{j.change_in_s}</b> sn{j.priority && <small className="muted"> · {j.priority.vehicle} önceliği</small>}</td>
          <td><small>K-G: {j.glosa.KG.speed_kmh ? `${j.glosa.KG.speed_kmh} km/sa` : j.glosa.KG.advice}</small></td>
          <td><button className="btn ghost" onClick={e => { e.stopPropagation(); prio(j, 'ambulans') }}>🚑</button> <button className="btn ghost" onClick={e => { e.stopPropagation(); prio(j, 'otobus') }}>🚌</button></td></tr>)}
      </tbody></table>
    </Section>
    <Section title="Ne işe yarar">
      <ul className="incidents">
        <li><b>Acil araç önceliği</b><small>Ambulans ve itfaiye kavşağa yaklaşınca kendi yönüne 2 dakika yeşil verilir; diğer yönler bekletilir.</small></li>
        <li><b>Toplu taşıma önceliği</b><small>Gecikmeli otobüs ve trambüse yeşil 20 saniye uzatılır.</small></li>
        <li><b>Otonom ve bağlantılı araç desteği</b><small>Araç, sinyali kameradan okumak yerine doğrudan kavşaktan alır; MAP mesajı şerit yapısını verir.</small></li>
      </ul>
    </Section>
  </>)
}
