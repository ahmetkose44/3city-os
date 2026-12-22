// Akıllı trafik yönlendirme: kavşak kamera analitiği → tahmin → yayılma etkisi denetlenmiş öneriler → iki aşamalı onay
import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import { n0, n1 } from '../format'
import { usePoll } from '../hooks'
import { ago, type DataStatus } from '../DataBadge'
import { Mock, Pill, Section, Slider } from '../ui'

const lvl = (x: number) => (x > 0.85 ? 'crit' : x > 0.7 ? 'warn' : 'ok')
const KIND: Record<string, [string, string]> = { reroute: ['Yönlendirme', 'ok'], signal: ['Sinyal süresi', 'ok'], heavy: ['Ağır araç', 'warn'], info: ['Bilgi', 'warn'] }
const SENS: Record<string, string> = { okul: 'okul bölgesi', mahalle: 'mahalle içi' }

export function planFC(r: Any | null): FC | null {
  if (!r) return null
  const line = (coords: number[][], props: Any) => ({ type: 'Feature', properties: props, geometry: { type: 'LineString', coordinates: coords } })
  const feats: Any[] = []
  for (const c of r.corridor_coords ?? []) feats.push(line(c, { role: 'corridor', name: r.road }))
  for (const rt of r.routes ?? []) for (const c of rt.coords ?? []) feats.push(line(c, { role: 'route', name: rt.name }))
  return { type: 'FeatureCollection', features: feats } as FC
}

function X({ v }: { v: number }) {
  return <Pill level={lvl(v)}>{n1(v * 100)}%</Pill>
}

export default function SmartRouting({ tenant, notify, onPlan }: { tenant: string; notify: (m: string) => void; onPlan: (fc: FC | null) => void }) {
  const rec = usePoll<Any>('/api/v1/traffic/recommendations', tenant, 30000)
  const fc = usePoll<Any>('/api/v1/traffic/forecast', tenant, 30000).data
  const [open, setOpen] = useState<string | null>(null)
  const [wiRoad, setWiRoad] = useState<string>('')
  const [shift, setShift] = useState(20)
  const [wi, setWi] = useState<Any>(null)
  const approaches: Any[] = fc?.approaches ?? []
  const recs: Any[] = rec.data?.recommendations ?? []

  useEffect(() => { if (!wiRoad && approaches.length) setWiRoad(`${approaches[0].camera_id}|${approaches[0].road_id}`) }, [approaches.length]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!wiRoad) return
    const [camera_id, road_id] = wiRoad.split('|')
    const t = setTimeout(() => api.post<Any>('/api/v1/traffic/scenario', { camera_id, road_id: Number(road_id), shift_pct: shift })
      .then(setWi).catch(e => setWi({ error: String((e as Error).message) })), 250)
    return () => clearTimeout(t)
  }, [wiRoad, shift])
  useEffect(() => () => onPlan(null), []) // eslint-disable-line react-hooks/exhaustive-deps

  const show = (r: Any) => { setOpen(r.id); onPlan(planFC(r)) }
  const propose = async (r: Any) => {
    try { notify((await api.post<Any>(`/api/v1/traffic/recommendations/${r.id}/propose`)).message) } catch (e) { notify(String((e as Error).message)) }
  }
  const flagged = approaches.filter(a => a.flag).length

  return (
    <>
      <Section title="Akıllı yönlendirme: kavşak kameraları" right={rec.data?.is_mock ? <Mock /> : undefined} note={rec.data?.method}>
        <div className="compare">
          <div><span>Ölçülen kavşak kolu</span><b>{approaches.length}</b><small>{new Set(approaches.map(a => a.camera_id)).size} kamera, 60 sn'de bir</small></div>
          <div><span>15 dk içinde sınırı aşacak</span><b style={{ color: flagged ? 'var(--critical)' : undefined }}>{flagged}</b><small>yük oranı %85 üstü</small></div>
          <div><span>Karar önerisi</span><b>{recs.filter(r => r.kind !== 'info').length}</b><small>{rec.data ? `${n0(rec.data.compute_ms)} ms'de hesaplandı` : ''}</small></div>
          <div><span>Yürürlükteki plan</span><b>{rec.data?.active_plans?.length ?? 0}</b><small>onaylı, 60 dk geçerli</small></div>
        </div>
        <table className="tbl">
          <thead><tr><th>Kavşak · kol</th><th>Şimdi</th><th>15 dk</th><th>30 dk</th><th>Kuyruk</th></tr></thead>
          <tbody>{approaches.slice(0, 8).map(a => (
            <tr key={`${a.camera_id}${a.road_id}`} onClick={() => setWiRoad(`${a.camera_id}|${a.road_id}`)}
              className={wiRoad === `${a.camera_id}|${a.road_id}` ? 'sel' : ''}>
              <td>{a.junction_name}<small>{a.road} · {a.heading} yönünden</small></td>
              <td><X v={a.x_now} /></td><td><X v={a.x_15} /></td><td><X v={a.x_30} /></td><td>{n0(a.queue_m)} m</td>
            </tr>))}</tbody>
        </table>
      </Section>

      <Section title="Önerilen kararlar" right={<>{rec.data?.is_mock && <Mock />} <span className="note">yayılma etkisi denetlendi</span></>}>
        {rec.data?.calibration && !rec.data.calibration.calibrated && recs.some(r => r.saving_veh_h != null) &&
          <p className="note" style={{ color: 'var(--warning)' }}>{rec.data.calibration.note}</p>}
        {!recs.length && <div className="empty">Şu an sınırı aşan kol yok; öneri gerekmiyor.</div>}
        {recs.map(r => (
          <div key={r.id} className={`rec ${open === r.id ? 'on' : ''}`}>
            <div className="rec-h" onClick={() => (open === r.id ? (setOpen(null), onPlan(null)) : show(r))}>
              <Pill level={KIND[r.kind]?.[1] ?? 'ok'}>{KIND[r.kind]?.[0] ?? r.kind}</Pill>
              <b>{r.title}</b>
              <small>{r.junction_name}{r.saving_veh_h != null ? ` · ${n1(r.saving_veh_h)} araç-saat/sa kazanç${rec.data?.calibration?.calibrated ? '' : ' (kalibre edilmedi)'}` : ''}</small>
            </div>
            {open === r.id && (
              <div className="rec-b">
                {r.kind === 'reroute' && <>
                  <div className="compare">
                    <div><span>Koridor yük oranı</span><b>{n0(r.x_now * 100)}% → {n0(r.corridor_x_after * 100)}%</b><small>{r.road}</small></div>
                    <div><span>Kaydırılan geçen trafik</span><b>%{r.shift_pct}</b><small>{n0(r.moved_pcu_h)} PCU/sa</small></div>
                    <div><span>Toplam kazanç</span><b>{n1(r.saving_veh_h)}</b><small>araç-saat / saat</small></div>
                    <div><span>Yönlenen araç başına</span><b>{n1(r.per_vehicle_min)} dk</b><small>{r.per_vehicle_min >= 0 ? 'daha kısa' : 'daha uzun'}</small></div>
                  </div>
                  <h4>Alternatif güzergâhlar</h4>
                  <ul className="plain">{r.routes.map((x: Any) => <li key={x.name}><span className="dot" style={{ background: '#22c55e' }} />{x.name} <small>· %{n0(x.share * 100)} · {n1(x.km)} km</small></li>)}</ul>
                  <h4>Ek yük alan yollar (yan etki)</h4>
                  <ul className="plain">{r.receiving.map((x: Any) => <li key={x.road_id}>{x.name}{x.sensitive ? <small> · {SENS[x.sensitive]}</small> : ''} <small>· yük {n0(x.x_before * 100)}% → {n0(x.x_after * 100)}%</small></li>)}</ul>
                  <p className="note">Pano ve uygulama mesajı: “{r.message}”</p>
                </>}
                {r.kind === 'signal' && <>
                  <table className="tbl"><thead><tr><th>Kol</th><th>Akış</th><th>Yeşil (sn)</th><th>Gecikme (sn/araç)</th></tr></thead>
                    <tbody>{r.approaches.map((a: Any) => <tr key={a.road_id}><td>{a.road}<small>{a.heading} yönünden</small></td><td>{n0(a.flow)}</td>
                      <td>{a.green_now} → <b>{a.green_new}</b></td><td>{n0(a.delay_now)} → {n0(a.delay_new)}</td></tr>)}</tbody></table>
                  <p className="note">{r.detail}</p>
                </>}
                {(r.kind === 'heavy' || r.kind === 'info') && <p>{r.detail}</p>}
                {r.rejected?.length > 0 && <>
                  <h4>Elenen alternatifler</h4>
                  <ul className="plain">{r.rejected.map((x: Any, i: number) => <li key={i}><Pill level="crit">elendi</Pill> {x.route}<small> · {x.reason}</small></li>)}</ul>
                </>}
                {r.kind !== 'info' && <button className="primary" onClick={() => propose(r)}>Onaya gönder (iki aşamalı)</button>}
              </div>
            )}
          </div>
        ))}
      </Section>

      <Section title="Ne olur? Trafik kaydırma denemesi" note="Seçili koldan geçen trafiğin bir kısmı alternatiflere kaydırılır; alıcı yollar sınırı aşarsa deneme reddedilir.">
        <select value={wiRoad} onChange={e => setWiRoad(e.target.value)} style={{ width: '100%', marginBottom: 8 }}>
          {approaches.map(a => <option key={`${a.camera_id}|${a.road_id}`} value={`${a.camera_id}|${a.road_id}`}>{a.junction_name} · {a.road} ({a.heading}) · %{n0(a.x_now * 100)}</option>)}
        </select>
        <Slider label="Kaydırılan geçen trafik" value={shift} min={0} max={50} step={5} unit="%" onChange={setShift} />
        {wi?.error && <div className="empty">{wi.error}</div>}
        {wi && !wi.error && <>
          <div className="compare">
            <div><span>Sonuç</span><b style={{ color: wi.ok ? 'var(--good)' : 'var(--critical)' }}>{wi.ok ? 'Uygulanabilir' : 'Reddedilir'}</b><small>{wi.ok ? 'hiçbir yol sınırı aşmıyor' : `${wi.violations.length} yolda aşım`}</small></div>
            <div><span>Toplam kazanç</span><b>{n1(wi.saving_veh_h)}</b><small>araç-saat / saat{wi.calibration?.calibrated ? '' : ' · kalibre edilmedi'}</small></div>
            <div><span>Koridor yük oranı</span><b>{n0(wi.corridor_x_before * 100)}% → {n0(wi.corridor_x_after * 100)}%</b></div>
            <div><span>Yönlenen araç başına</span><b>{n1(wi.per_vehicle_min)} dk</b></div>
          </div>
          {wi.violation_text?.length > 0 && <ul className="plain">{wi.violation_text.map((t: string, i: number) => <li key={i}><Pill level="crit">aşım</Pill> {t}</li>)}</ul>}
          <button onClick={() => { setOpen(null); onPlan(planFC(wi)) }}>Haritada göster</button>
        </>}
      </Section>
      <Sources tenant={tenant} />
    </>
  )
}

const PRODUCT: Record<string, string> = { flow_tile: 'Akış karosu', incidents: 'Olay ayrıntısı', flow_segment: 'Kavşak kolu hızı', routing: 'Güzergâh kontrolü' }
const SRC: Record<string, string> = { tomtom_tile: 'TomTom karo', tomtom_segment: 'TomTom segment', tomtom_feed: 'TomTom kurumsal akış', tomtom_datex: 'TomTom DATEX II' }

function Sources({ tenant }: { tenant: string }) {
  const d = usePoll<Any>('/api/v1/traffic/sources', tenant, 60000).data
  const ds = usePoll<DataStatus>('/api/v1/data-status', tenant, 60000).data
  if (!d) return null
  const tt = d.tomtom
  const cal = d.calibration
  return (
    <Section title="Veri kaynakları"
      note={tt.enabled ? `TomTom ${tt.family === 'orbis' ? 'Orbis' : 'klasik'} uçları açık. Kamerası olmayan yollarda hız TomTom'dan gelir; güven düşükse gün içi profil ağır basar.`
        : 'TomTom anahtarı girilmedi: kamerası olmayan yollar gün içi profil ile tahmin ediliyor. Ücretsiz anahtar eklenince canlı hız otomatik gelir.'}>
      {ds && <div className="srcs">
        {ds.sources.map(s => <div key={s.key} style={{ display: 'contents' }}>
          <span>{s.name}</span>
          <span>{s.state === 'canli' ? <span className="live-tag">CANLI{s.provider ? ` · ${s.provider}` : ''}</span> : s.state === 'temsili' ? <Mock /> : <small>veri yok</small>}</span>
          <small>{s.state === 'canli' ? ago(s.last) : ''}{s.detail ? ` · ${s.detail}` : ''}</small>
        </div>)}
      </div>}
      <div className="compare">
        <div><span>Kavşak kamerası</span><b>{d.camera?.cameras ?? 0} {d.camera?.all_mock && <Mock />}</b><small>{d.camera?.note}</small></div>
        <div><span>TomTom</span><b>{tt.enabled ? 'açık' : 'kapalı'}</b><small>{tt.enterprise_feed ? 'kurumsal akış bağlı' : 'ücretsiz katman'}</small></div>
        <div><span>Canlı hız gelen yol</span><b>{n0((tt.recent ?? []).reduce((a: number, r: Any) => a + r.roads, 0))}</b><small>son 15 dk{tt.recent?.length ? ` · ${ago(tt.recent.map((r: Any) => r.last_ts).sort().at(-1))}` : ''}</small></div>
        <div><span>Trafik olayı</span><b>{tt.incidents}</b><small>kaza, kapanma, çalışma</small></div>
      </div>
      {(tt.quota_month ?? []).length > 0 && <table className="tbl"><thead><tr><th>Bu ay</th><th>Kullanılan</th><th>Bütçe</th><th>Son hata</th></tr></thead><tbody>
        {tt.quota_month.map((q: Any) => <tr key={q.product}><td>{PRODUCT[q.product] ?? q.product}</td><td>{n0(q.used)} (%{n1(q.used_pct)})</td><td>{n0(q.budget)}</td><td>{q.last_error ?? '—'}</td></tr>)}
      </tbody></table>}
      {(tt.recent ?? []).length > 0 && <p className="note">{tt.recent.map((r: Any) => `${SRC[r.source] ?? r.source}: ${n0(r.roads)} yol, ortalama güven %${n0(r.mean_conf * 100)}`).join(' · ')}</p>}
      {cal && <div className="compare">
        <div><span>Model ↔ TomTom hatası</span><b style={{ color: cal.calibrated ? 'var(--good)' : 'var(--warning)' }}>{cal.live_mape != null ? `%${n0(cal.live_mape)}` : '—'}</b><small>son 48 sa, hedef %{n0(cal.target_mape)} altı</small></div>
        <div><span>Kalibrasyon</span><b>{cal.calibrated ? 'tamam' : 'sürüyor'}</b><small>{cal.n_samples} ölçüm (en az {cal.min_samples}){cal.n_mismatch ? ` · ${cal.n_mismatch} yol eşleşmedi` : ''}</small></div>
        <div><span>Serbest akış hatası</span><b>{cal.mape_after != null ? `%${n0(cal.mape_after)}` : '—'}</b><small>kalibrasyondan önce {cal.mape_before != null ? `%${n0(cal.mape_before)}` : '—'}</small></div>
        <div><span>Kavşak gecikmesi</span><b>{n0(cal.junction_delay_s)} sn</b><small>{Object.entries(cal.factors ?? {}).map(([k, v]) => `${k} ×${n1(v as number)}`).join(', ') || 'sınıf çarpanı yok'}</small></div>
      </div>}
      {(d.route_checks ?? []).length > 0 && <table className="tbl"><thead><tr><th>Koridor</th><th>TomTom süre</th><th>Model / TomTom</th><th>Uzunluk (model / TomTom)</th></tr></thead><tbody>
        {d.route_checks.map((c: Any) => <tr key={c.corridor}><td>{c.corridor}</td><td>{n0(c.tomtom_s / 60)} dk{c.tomtom_delay_s ? ` (+${n0(c.tomtom_delay_s / 60)} gecikme)` : ''}</td><td>{c.model_vs_tomtom ?? '—'}</td>
          <td>{c.model_len_m ? `${n1(c.model_len_m / 1000)} / ${n1(c.length_m / 1000)} km` : '—'}{c.path_matched === false && <small style={{ color: 'var(--warning)' }}> farklı yol</small>}</td></tr>)}
      </tbody></table>}
    </Section>
  )
}
