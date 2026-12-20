// Grid yönetimi (Pekin modeli): şehir 500 m hücrelere bölünür, her hücrenin bir grid görevlisi vardır.
// Görevli hücresini dolaşır, sorunu vatandaş aramadan görür ve fotoğrafla bildirir; iş bitince yerinde teyit eder.
import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import { n0 } from '../format'
import { GRID_COLORS } from '../MapView'
import { Kpi, Mock, Pill, Section } from '../ui'

const STATE: Record<string, [string, string]> = { ok: ['ok', 'Düzenli'], watch: ['warn', 'İzlenmeli'], alert: ['crit', 'Uyarı'] }
const since = (h: number | null) => (h == null ? 'kayıt yok' : h < 1 ? `${Math.round(h * 60)} dk önce` : `${h.toLocaleString('tr-TR')} sa önce`)

export default function Grid({ tenant, cells, officers, focus }: {
  tenant: string; cells: FC | null; officers: FC | null; focus: (c: [number, number]) => void
}) {
  const [s, setS] = useState<Any>(null)
  const [sel, setSel] = useState<string | null>(null)
  const [cell, setCell] = useState<Any>(null)
  const [phone, setPhone] = useState<string>('')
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
    if (f) { const ring = f.geometry.coordinates[0] as number[][]; focus([(ring[0][0] + ring[2][0]) / 2, (ring[0][1] + ring[2][1]) / 2]) }
  }
  if (!s) return <div className="empty">Yükleniyor…</div>
  const loopMax = Math.max(1, ...s.loop_today.map((x: Any) => x.n))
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
