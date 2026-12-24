// Grid yönetimi (Pekin modeli). Varsayılan: her mahalle bir hücre, sorumlusu mahalle muhtarı (belediye sitesinden).
// Eski kip (GRID_MODE=kare): 500 m hücreler ve TEMSİLİ grid görevlileri; görevli dolaşır, bildirir, teyit eder.
import { useEffect, useState } from 'react'
import { bcp47, tenantName } from '../i18n'
import { api, type Any, type FC } from '../api'
import { n0 } from '../format'
import { GRID_COLORS } from '../MapView'
import { Kpi, Mock, Pill, Section } from '../ui'

const STATE: Record<string, [string, string]> = { ok: ['ok', 'Düzenli'], watch: ['warn', 'İzlenmeli'], alert: ['crit', 'Uyarı'] }
const since = (h: number | null) => (h == null ? 'kayıt yok' : h < 1 ? `${Math.round(h * 60)} dk önce` : `${h.toLocaleString(bcp47())} sa önce`)

export default function Grid({ tenant, cells, officers, focus }: {
  tenant: string; cells: FC | null; officers: FC | null; focus: (c: [number, number] | [number, number, number]) => void
}) {
  const [s, setS] = useState<Any>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [cell, setCell] = useState<Any>(null)
  const [phone, setPhone] = useState<string>('')
  const [q, setQ] = useState('')
  useEffect(() => {
    let on = true
    const load = () => api.get<Any>('/api/v1/grid/summary').then(d => on && setS(d)).catch(() => {})
    load(); const i = setInterval(load, 30000)
    return () => { on = false; clearInterval(i) }
  }, [tenant])
  useEffect(() => { if (sel) api.get<Any>(`/api/v1/grid/cells/${sel}`).then(setCell).catch(() => setCell(null)); else setCell(null) }, [sel])
  const offs = (officers?.features ?? []).map(f => f.properties)
  useEffect(() => { if (!phone && offs.length) setPhone((offs.find(o => o.status !== 'off_duty') ?? offs[0]).id) }, [offs.length]) // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (id: string) => {
    setSel(id)
    const f = cells?.features.find(x => x.id === id)
    if (f) focus(center(f.geometry))
  }
  if (!s) return <div className="empty">Yükleniyor…</div>
  const loopMax = Math.max(1, ...s.loop_today.map((x: Any) => x.n))
  const mh = s.mode === 'mahalle'
  if (mh) return <Mahalle s={s} cell={cell} offs={offs} q={q} setQ={setQ} pick={pick} close={() => setSel(null)} loopMax={loopMax} />
  return (
    <>
      <div className="kpis">
        <Kpi label="Grid hücresi" value={n0(s.cells)} sub={<>{s.states.alert} uyarı · {s.states.watch} izlenmeli</>} level={s.states.alert ? 'warn' : 'ok'} />
        <Kpi label="Görevli" value={`${s.on_duty}/${s.officers}`} sub={`${s.patrolling} görevli şu an devriyede`} />
        <Kpi label="Devriye kapsaması" value={`%${s.coverage_24h}`} sub={`son 8 saatte %${s.coverage_8h}`} level={s.coverage_24h >= 90 ? 'ok' : s.coverage_24h >= 70 ? 'warn' : 'crit'} />
        <Kpi label="Görevli bildirimi" value={n0(s.grid_reports_today)} sub={`son 24 saatteki yeni kayıtların %${s.proactive_share} kadarı vatandaş aramadan bulundu`} />
        <Kpi label="Kapalı döngü" value={`%${s.closed_loop_rate}`} sub={`${s.pending_verify} iş teyit bekliyor · yeniden açılma %${s.reopen_rate}`} level={s.closed_loop_rate >= 90 ? 'ok' : 'warn'} />
        <Kpi label="Sevk süresi" value={s.dispatch_median_min == null ? '—' : `${s.dispatch_median_min} dk`} sub="görevli bildiriminden birime (medyan, 7 gün)" />
      </div>

      <Section title="Bugünkü kapalı döngü" right={<Mock />}
        note="Bulma, kayıt, sevk, işlem, çözüm, teyit, kapanış. Çözüldü denen her işe hücrenin görevlisi yerinde bakar; sorun sürüyorsa kayıt yeniden açılır.">
        <ol className="loop">{s.loop_today.map((x: Any, i: number) => (
          <li key={x.step}><span>{i + 1}. {x.step}</span><i style={{ width: `${(x.n / loopMax) * 100}%` }} /><b>{x.n}</b></li>
        ))}</ol>
      </Section>

      {cell && (
        <Section title={`Hücre ${cell.id} · ${cell.neighborhood ?? ''}`} right={<button className="btn ghost" onClick={() => setSel(null)}>Kapat</button>}>
          <p><Pill level={STATE[cell.state][0]}>{STATE[cell.state][1]}</Pill> {cell.officer} · {n0(cell.buildings)} bina · yaklaşık {n0(cell.population_est)} kişi <Mock /></p>
          <p className="muted">Son devriye {since(cell.hours_since)} · 24 saatte {cell.patrols_24h} devriye · {cell.open} açık iş{cell.overdue ? `, ${cell.overdue} SLA aşımı` : ''}</p>
          {cell.complaints.length > 0 && <table className="tbl"><thead><tr><th>Kayıt</th><th>Konu</th><th>Kaynak</th><th>Durum</th></tr></thead><tbody>
            {cell.complaints.slice(0, 8).map((k: Any) => <tr key={k.id}><td>{k.id}</td><td>{k.category_tr}</td><td>{k.channel === 'grid' ? 'Görevli' : 'Vatandaş'}</td>
              <td>{k.status_tr}{k.verify_status === 'pending' ? ' · teyit bekliyor' : k.verify_status === 'confirmed' ? ' · teyitli' : k.reopen_count ? ' · yeniden açıldı' : ''}</td></tr>)}
          </tbody></table>}
        </Section>
      )}

      <Section title="Uğranmayan hücreler" note={`Kural: ${s.rules.watch_h} saattir uğranmayan hücre izlenir, ${s.rules.alert_h} saattir uğranmayan ya da SLA'sı aşan hücre uyarı verir.`}>
        <CellTable rows={s.stale_cells} onPick={pick} />
      </Section>
      {s.hot_cells.length > 0 && <Section title="Açık işi en çok olan hücreler"><CellTable rows={s.hot_cells} onPick={pick} /></Section>}

      <Section title="Görevli ligi (son 24 saat)" right={<Mock />}>
        <table className="tbl"><thead><tr><th>Görevli</th><th>Kapsama</th><th>Devriye</th><th>Bildirim</th><th>Teyit</th></tr></thead><tbody>
          {s.league_top.map((o: Any) => <Officer key={o.id} o={o} />)}
          {s.league_bottom.length > 0 && <tr><td colSpan={5} className="muted"><small>En düşük kapsama</small></td></tr>}
          {s.league_bottom.map((o: Any) => <Officer key={o.id} o={o} />)}
        </tbody></table>
      </Section>

      <Section title="Grid görevlisinin telefonu (canlı)" right={offs.length > 0 && <select value={phone} onChange={e => setPhone(e.target.value)}>{offs.map(o => <option key={o.id} value={o.id}>{o.id} · {o.name.replace('Grid görevlisi ', '')}</option>)}</select>}
        note={<>Görevli hücresine girişi, fotoğraflı bildirimi ve teyidi buradan yapar. Telefonda doğrudan: <a href={`/saha.html?team=${phone}`} target="_blank" rel="noreferrer">/saha.html</a></>}>
        {phone && <div className="phone-wrap"><div className="phone-frame"><iframe key={phone} title="Grid görevlisi uygulaması" src={`/saha.html?team=${phone}&embed=1`} /></div></div>}
      </Section>

      <Section title="Nasıl çalışır">
        <ul className="incidents">
          <li><b>Şehir hücrelere bölündü</b><small>Gerçek bina verisinden 500 m x 500 m'lik {n0(s.cells)} kentsel hücre çıkarıldı; her hücrenin bir sorumlusu var.</small></li>
          <li><b>Sorun aranmadan bulunur</b><small>Görevli hücresini dolaşır, çöp, çukur, işgal, arızayı görünce konumlu fotoğrafla bildirir. Kayıt ilçe ya da Büyükşehir'in ilgili birimine kendiliğinden gider.</small></li>
          <li><b>İş teyitsiz kapanmaz</b><small>Birim "çözüldü" dediğinde iş hücrenin görevlisine düşer; görevli yerinde bakıp onaylar ya da gerekçesiyle yeniden açar.</small></li>
          <li><b>Boşluk görünür</b><small>Hücre rengi devriye sıklığını ve açık işleri gösterir: yeşil düzenli, sarı izlenmeli, kırmızı uyarı.</small></li>
        </ul>
        <div className="legend-row">{Object.entries(GRID_COLORS).map(([k, c]) => <span key={k}><i style={{ background: c }} />{STATE[k][1]}</span>)}</div>
      </Section>
      <p className="note">{s.note}</p>
    </>
  )
}

function CellTable({ rows, onPick }: { rows: Any[]; onPick: (id: string) => void }) {
  return <table className="tbl"><thead><tr><th>Hücre</th><th>Mahalle</th><th>Son devriye</th><th>Açık</th><th>Durum</th></tr></thead><tbody>
    {rows.map(r => <tr key={r.id} onClick={() => onPick(r.id)} style={{ cursor: 'pointer' }}>
      <td>{r.id}</td><td>{r.neighborhood}</td><td>{since(r.hours_since)}</td><td>{r.open}{r.overdue ? ` (${r.overdue} gecikmiş)` : ''}</td>
      <td><Pill level={STATE[r.state][0]}>{STATE[r.state][1]}</Pill></td></tr>)}
  </tbody></table>
}

function Officer({ o }: { o: Any }) {
  return <tr><td>{o.name.replace('Grid görevlisi ', '')} <small className="muted">{o.id}</small></td>
    <td><Pill level={o.coverage >= 90 ? 'ok' : o.coverage >= 60 ? 'warn' : 'crit'}>%{o.coverage}</Pill> <small>{o.covered}/{o.cells}</small></td>
    <td>{o.patrols}</td><td>{o.reports}</td><td>{o.verified}</td></tr>
}

// GeoJSON (Polygon / MultiPolygon) için kaba merkez: sınır kutusunun ortası
function center(g: Any): [number, number, number] {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
  const walk = (c: Any) => { if (typeof c[0] === 'number') { x0 = Math.min(x0, c[0]); x1 = Math.max(x1, c[0]); y0 = Math.min(y0, c[1]); y1 = Math.max(y1, c[1]) } else c.forEach(walk) }
  walk(g.coordinates)
  const span = Math.max(x1 - x0, (y1 - y0) * 1.27, 0.002)
  return [(x0 + x1) / 2, (y0 + y1) / 2, Math.min(16, Math.max(10, Math.log2(360 / span) - 1.2))]
}

const tr = (s: string) => s.toLocaleLowerCase(bcp47())

// Mahalle kipi: hücre = mahalle, sorumlu = muhtar. Muhtar adına devriye ya da bildirim üretilmez.
function Mahalle({ s, cell, offs, q, setQ, pick, close, loopMax }: {
  s: Any; cell: Any; offs: Any[]; q: string; setQ: (v: string) => void; pick: (id: string) => void; close: () => void; loopMax: number
}) {
  const list = offs.filter(o => !q || tr(`${o.name} ${o.person_name ?? ''}`).includes(tr(q)))
  return (
    <>
      <div className="kpis">
        <Kpi label="Mahalle hücresi" value={n0(s.cells)} sub={<>{s.states.alert} uyarı · {s.states.watch} izlenmeli</>} level={s.states.alert ? 'warn' : 'ok'} />
        <Kpi label="Muhtar" value={n0(s.officers)} sub="belediye sitelerinden" />
        <Kpi label="Açık iş" value={n0(s.hot_cells.reduce((a: number, r: Any) => a + r.open, 0))} sub="en yoğun mahallelerde" />
        <Kpi label="Kapalı döngü" value={`%${s.closed_loop_rate}`} sub={`${s.pending_verify} iş muhtar teyidi bekliyor`} level={s.closed_loop_rate >= 90 ? 'ok' : 'warn'} />
      </div>

      {cell && (
        <Section title={`${cell.neighborhood ?? cell.id} Mahallesi`} right={<button className="btn ghost" onClick={close}>Kapat</button>}>
          {cell.person_hidden
            ? <p><Pill level={STATE[cell.state][0]}>{STATE[cell.state][1]}</Pill> <Mock /> <small className="muted">İş sayıları temsili olduğu için muhtarın adı burada gösterilmiyor; iletişim için aşağıdaki muhtar rehberine bakın.</small></p>
            : <p><Pill level={STATE[cell.state][0]}>{STATE[cell.state][1]}</Pill> Muhtar <b>{cell.muhtar ?? '—'}</b>
              {cell.officer_phone && <> · <a href={`tel:${cell.officer_phone.replace(/\s/g, '')}`}>{cell.officer_phone}</a></>}</p>}
          <p className="muted"><small>{n0(cell.buildings)} bina{cell.population_est ? ` · yaklaşık ${n0(cell.population_est)} kişi` : ''} · sınır: {cell.geom_source}
            {cell.officer_source && <> · kaynak: <a href={cell.officer_source} target="_blank" rel="noreferrer">belediye sitesi</a> ({cell.officer_source_date})</>}</small></p>
          <p className="muted">{cell.open} açık iş{cell.overdue ? `, ${cell.overdue} SLA aşımı` : ''}{cell.pending_verify ? ` · ${cell.pending_verify} iş muhtar teyidi bekliyor` : ''}</p>
          {cell.complaints.length > 0 && <table className="tbl"><thead><tr><th>Kayıt</th><th>Konu</th><th>Durum</th></tr></thead><tbody>
            {cell.complaints.slice(0, 8).map((k: Any) => <tr key={k.id}><td>{k.id}</td><td>{k.category_tr}</td>
              <td>{k.status_tr}{k.verify_status === 'pending' ? ' · teyit bekliyor' : k.verify_status === 'confirmed' ? ' · teyitli' : k.reopen_count ? ' · yeniden açıldı' : ''}</td></tr>)}
          </tbody></table>}
        </Section>
      )}

      {s.hot_cells.length > 0 && <Section title="Açık işi en çok olan mahalleler" right={s.metrics_mock ? <Mock /> : undefined}
        note={s.metrics_mock ? 'İş kayıtları TEMSİLİ (deneme verisi). Bu sayılar muhtarların gerçek performansını göstermez; bu yüzden tabloda kişi adı yok.' : undefined}>
        <table className="tbl"><thead><tr><th>Mahalle</th><th>Açık</th><th>Durum</th></tr></thead><tbody>
          {s.hot_cells.map((r: Any) => <tr key={r.id} onClick={() => pick(r.id)} style={{ cursor: 'pointer' }}>
            <td>{r.neighborhood}</td><td>{r.open}{r.overdue ? ` (${r.overdue} gecikmiş)` : ''}</td>
            <td><Pill level={STATE[r.state][0]}>{STATE[r.state][1]}</Pill></td></tr>)}
        </tbody></table>
      </Section>}

      <Section title="Muhtar rehberi" right={<input placeholder="Mahalle ya da muhtar ara" value={q} onChange={e => setQ(e.target.value)} style={{ width: 170 }} />}
        note="Adlar ve telefonlar Battalgazi ve Yeşilyurt belediyelerinin sitelerinden alındı; tarih ve kaynak her satırda. Seçim ya da değişiklik sonrası güncellenmeli.">
        <div style={{ maxHeight: 340, overflow: 'auto' }}>
          <table className="tbl"><thead><tr><th>Mahalle</th><th>Muhtar</th><th>Telefon</th></tr></thead><tbody>
            {list.map(o => <tr key={o.id} onClick={() => pick(o.id.replace(/^MHT-/, 'M-'))} style={{ cursor: 'pointer' }}>
              <td>{o.name.replace(/ Muhtarı .*$/, '')}<small className="muted"> {tenantName(o.tenant_id)}</small></td>
              <td>{o.person_name}</td>
              <td>{o.phone ? <a href={`tel:${o.phone.replace(/\s/g, '')}`} onClick={e => e.stopPropagation()}>{o.phone}</a> : <small className="muted">yok</small>}</td></tr>)}
          </tbody></table>
        </div>
      </Section>

      <Section title="Bugünkü kapalı döngü"
        note="Bulma, kayıt, sevk, işlem, çözüm, teyit, kapanış. Çözüldü denen iş mahallenin muhtarına teyit için düşer; muhtar saha uygulamasından onaylar ya da yeniden açar.">
        <ol className="loop">{s.loop_today.map((x: Any, i: number) => (
          <li key={x.step}><span>{i + 1}. {x.step}</span><i style={{ width: `${(x.n / loopMax) * 100}%` }} /><b>{x.n}</b></li>
        ))}</ol>
      </Section>

      <Section title="Nasıl çalışır">
        <ul className="incidents">
          <li><b>Her mahalle bir hücre</b><small>{n0(s.cells)} mahalle; kentte gerçek mahalle sınırı, kırsalda Overture köy/mahalle alanı kullanıldı. Sınırı olmayanlar yaklaşık çizildi.</small></li>
          <li><b>Sorumlu muhtar</b><small>İş bitince teyit mahallenin muhtarına düşer. Muhtar, saha uygulamasına kendi koduyla girip fotoğraflı bildirim de yapabilir.</small></li>
          <li><b>Renk</b><small>Yeşil düzenli, sarı açık iş ya da teyit bekliyor, kırmızı SLA aşımı.</small></li>
        </ul>
        <div className="legend-row">{Object.entries(GRID_COLORS).map(([k, c]) => <span key={k}><i style={{ background: c }} />{STATE[k][1]}</span>)}</div>
      </Section>
      <p className="note">{s.note}</p>
    </>
  )
}
