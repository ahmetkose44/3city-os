// İhbar ve şikâyet panosu: ALO 153, Beyaz Masa, mobil, web, CİMER, sosyal medya; ekip atama ve çözüm durumu.
import { useState } from 'react'
import { usePoll } from '../hooks'
import { metro } from '../i18n'
import { api, type Any, type FC } from '../api'
import { Bars, LineChart, SERIES } from '../charts'
import { dt, n0, n1 } from '../format'
import { Kpi, Mock, Pill, Section } from '../ui'

const ST_LEVEL: Record<string, string> = { received: 'crit', assigned: 'warn', in_progress: 'warn', resolved: 'ok', rejected: 'ok' }
const TEAM_ST: Record<string, [string, string]> = { available: ['ok', 'Müsait'], en_route: ['warn', 'Yolda'], on_site: ['warn', 'Sahada'], off_duty: ['ok', 'Mesai dışı'] }
const STEPS = ['received', 'assigned', 'in_progress', 'resolved']
const STEP_TR = ['Alındı', 'Atandı', 'Çalışılıyor', 'Çözüldü']
const UNIT_OF: Record<string, string> = { su_ariza: 'su', kanalizasyon: 'su', yol_kaldirim: 'fen', temizlik: 'temizlik', aydinlatma: 'fen', gurultu: 'zabita', zabita: 'zabita', park: 'park', ulasim: 'ulasim', diger: 'fen' }

export default function Complaints({ tenant, live, data, reload, teams, reloadTeams, neighborhoods, focus, notify }: {
  tenant: string; live: boolean; data: Any; reload: () => void; teams: FC | null; reloadTeams: () => void; neighborhoods: FC | null
  focus: (c: [number, number]) => void; notify: (m: string) => void
}) {
  const [filter, setFilter] = useState<'open' | 'overdue' | 'all'>('open')
  const [form, setForm] = useState({ channel: 'alo153', category: 'su_ariza', description: '', nb: '', priority: 2 })
  const health = usePoll<Any>('/api/v1/intake/health', tenant, 30000).data
  if (!data) return <div className="empty">Yükleniyor…</div>
  const s = data.stats, cat = data.catalog
  const list: Any[] = data.complaints.filter((k: Any) => filter === 'all' || (filter === 'open' ? !['resolved', 'rejected'].includes(k.status) : k.sla_breached && !['resolved', 'rejected'].includes(k.status)))
  const tm = (teams?.features ?? []).map(f => ({ ...f.properties, coords: f.geometry.coordinates }))

  const assign = async (id: string, team: string) => {
    try { await api.post(`/api/v1/complaints/${id}/assign`, { team_id: team }); reload(); reloadTeams() } catch (e) { notify((e as Error).message) }
  }
  const status = async (id: string, st: string) => {
    try { await api.post(`/api/v1/complaints/${id}/status`, { status: st, note: st === 'resolved' ? 'Pano üzerinden kapatıldı' : undefined }); reload(); reloadTeams() } catch (e) { notify((e as Error).message) }
  }
  const submit = async () => {
    const nb = neighborhoods?.features.find(f => f.properties.id === form.nb)
    const c = nb ? centroid(nb.geometry) : null
    try {
      const r = await api.post<Any>('/api/v1/complaints', { channel: form.channel, category: form.category, description: form.description, priority: form.priority, lon: c?.[0], lat: c?.[1] })
      notify(`${r.id} kaydedildi, sorumlu: ${r.tenant_id}`); setForm({ ...form, description: '' }); reload()
    } catch (e) { notify((e as Error).message) }
  }

  return (
    <>
      <div className="kpis">
        <Kpi label="Açık kayıt" value={n0(s.open)} sub={`${n0(s.waiting)} ekip bekliyor`} level={s.waiting > 10 ? 'warn' : undefined} />
        <Kpi label="Süre aşımı" value={n0(s.overdue)} level={s.overdue ? 'crit' : 'ok'} sub="hedef çözüm süresi geçti" onClick={() => setFilter('overdue')} />
        <Kpi label="Son 24 saat" value={`${n0(s.new_24h)} yeni`} sub={`${n0(s.resolved_24h)} çözüldü`} />
        <Kpi label="Ort. çözüm süresi" value={`${n1(s.avg_resolve_h)} sa`} sub={`hedefte çözülen %${n1(s.sla_met_pct)}`} level={s.sla_met_pct < 80 ? 'warn' : 'ok'} />
      </div>

      <Section title="Çağrı merkezi bağlantısı" right={<Pill level={live ? 'ok' : 'warn'}>{live ? 'Anlık bağlı' : 'Yeniden bağlanıyor'}</Pill>}
        note="ALO 153 ve Beyaz Masa yazılımı kaydı açtığı an imzalı web kancasıyla gönderir; kayıt saniyeler içinde bu panoya ve haritaya düşer, en yakın uygun ekip önerilir.">
        {health?.sources?.length ? (
          <table className="tbl"><thead><tr><th>Kaynak</th><th>Son kayıt</th><th>24 sa yeni</th><th>Mükerrer</th><th>Reddedilen</th><th>Gecikme (medyan)</th></tr></thead>
            <tbody>{health.sources.map((h: Any) => (
              <tr key={h.source_system}><td>{cat.channels[h.source_system] ?? h.source_system} <small>({h.last_transport === 'poll' ? 'çekme' : 'web kancası'})</small></td>
                <td>{h.seconds_ago < 120 ? `${h.seconds_ago} sn önce` : dt(h.last_seen)}</td><td>{n0(h.created_24h)}</td><td>{n0(h.duplicate_24h)}</td>
                <td>{h.rejected_24h ? <span className="tag bad" title={h.last_error ?? ''}>{h.rejected_24h}</span> : 0}</td>
                <td>{h.p50_latency_ms == null ? '–' : `${n1(h.p50_latency_ms / 1000)} sn`}</td></tr>
            ))}</tbody></table>
        ) : <small>Henüz entegrasyondan kayıt gelmedi. Tanımlı kaynaklar: {health?.configured?.join(', ') || 'yok'}. Deneme için: <code>docker compose exec api python -m app.intake.simulate</code></small>}
      </Section>

      <Section title="Gelen kayıtlar, son 48 saat" right={<Mock />}>
        <LineChart series={[{ name: 'Yeni kayıt (2 saatlik)', points: data.timeline.map((p: Any) => ({ t: p.t, v: p.n })) }]} unit="kayıt" height={140} />
      </Section>

      <Section title="Saha ekipleri, anlık durum" right={<Mock />} note="Ekip konumları araç takip sistemine (GPS) bağlanınca gerçek olacak.">
        <div className="teams">{tm.map(t => (
          <div key={t.id} className="team" onClick={() => focus(t.coords)}>
            <div className="row"><b>{t.name}</b><Pill level={TEAM_ST[t.status][0]}>{TEAM_ST[t.status][1]}</Pill></div>
            <small>{t.active} aktif iş · bugün {t.done_24h} çözüm</small>
            {t.current_job && <small className="job">{t.current_job}</small>}
          </div>
        ))}</div>
      </Section>

      <Section title="Kayıtlar" right={
        <div className="seg small-seg">{([['open', 'Açık'], ['overdue', 'Süresi geçen'], ['all', 'Tümü']] as const).map(([k, l]) => <button key={k} className={filter === k ? 'on' : ''} onClick={() => setFilter(k)}>{l}</button>)}</div>
      }>
        <ul className="incidents">{list.slice(0, 40).map((k: Any) => {
          const i = STEPS.indexOf(k.status)
          const fits = tm.filter(t => t.unit === UNIT_OF[k.category] && (t.tenant_id === k.tenant_id))
            .sort((a, b) => Number(b.id === k.suggested_team_id) - Number(a.id === k.suggested_team_id))
          return (
            <li key={k.id}>
              <div className="inc-head" onClick={() => { const f = data.map.features.find((f: Any) => f.properties.id === k.id); if (f) focus(f.geometry.coordinates) }}>
                <Pill level={ST_LEVEL[k.status]}>{k.status_tr}</Pill><b>{k.id} · {k.category_tr}</b>
                {k.sla_breached && <span className="tag bad">süre aşımı</span>}{k.priority === 3 && <span className="tag bad">acil</span>}
                <small>{n1(k.age_h)} sa</small>
              </div>
              <small>{k.description} · {k.neighborhood ?? 'konum yok'} · {k.channel_tr}{k.external_id && ` #${k.external_id}`} · sorumlu {k.tenant_id}{k.is_mock && <> · <Mock /></>}</small>
              <ol className="stepper">{STEP_TR.map((s, n) => <li key={s} className={n <= i ? 'done' : ''}>{s}</li>)}</ol>
              {k.team && <small>Ekip: <b>{k.team}</b>{k.resolution_note && ` · ${k.resolution_note}`}</small>}
              {!['resolved', 'rejected'].includes(k.status) && (
                <div className="row">
                  {k.status === 'received' && (fits.length ? fits.map(t => <button key={t.id} className={t.id === k.suggested_team_id ? 'primary' : ''} style={{ marginTop: 0 }} title={t.id === k.suggested_team_id ? 'En yakın uygun ekip' : undefined} onClick={() => assign(k.id, t.id)}>{t.name} ata{t.id === k.suggested_team_id && ' (önerilen)'}</button>) : <small>Bu kiracıda uygun ekip yok</small>)}
                  {k.status === 'assigned' && <button onClick={() => status(k.id, 'in_progress')}>Çalışma başladı</button>}
                  {k.status !== 'received' && <button className="primary" style={{ marginTop: 0 }} onClick={() => status(k.id, 'resolved')}>Çözüldü</button>}
                  <button onClick={() => status(k.id, 'rejected')}>Reddet</button>
                </div>
              )}
            </li>
          )
        })}{!list.length && <li className="empty">Kayıt yok.</li>}</ul>
      </Section>

      <div className="grid2">
        <Section title="Kategoriye göre (7 gün)">
          <Bars rows={data.by_category.map((c: Any) => ({ label: cat.categories[c.category] ?? c.category, value: c.n, note: `${c.open} açık`, color: SERIES[0] }))} format={n0} />
        </Section>
        <Section title="Kanala göre (7 gün)">
          <Bars rows={data.by_channel.map((c: Any) => ({ label: cat.channels[c.channel] ?? c.channel, value: c.n, color: SERIES[2] }))} format={n0} />
        </Section>
      </div>

      <Section title="Yeni kayıt gir (çağrı merkezi)" note="Gerçek kurulumda ALO 153 ve Beyaz Masa yazılımı kayıtları POST /api/v1/complaints ucuna otomatik gönderir. Su, kanalizasyon ve toplu ulaşım Büyükşehir'e, diğerleri mahallenin ilçesine düşer.">
        <div className="grid2">
          <label className="field">Kanal<select value={form.channel} onChange={e => setForm({ ...form, channel: e.target.value })}>{Object.entries(cat.channels).map(([k, v]) => <option key={k} value={k}>{String(v)}</option>)}</select></label>
          <label className="field">Kategori<select value={form.category} onChange={e => setForm({ ...form, category: e.target.value })}>{Object.entries(cat.categories).map(([k, v]) => <option key={k} value={k}>{String(v)}</option>)}</select></label>
          <label className="field">Mahalle<select value={form.nb} onChange={e => setForm({ ...form, nb: e.target.value })}><option value="">Seçin</option>{(neighborhoods?.features ?? []).filter(f => tenant === metro() || f.properties.tenant_id === tenant).sort((a, b) => a.properties.name.localeCompare(b.properties.name, 'tr')).map(f => <option key={f.properties.id} value={f.properties.id}>{f.properties.name}</option>)}</select></label>
          <label className="field">Öncelik<select value={form.priority} onChange={e => setForm({ ...form, priority: +e.target.value })}><option value={1}>Düşük</option><option value={2}>Normal</option><option value={3}>Acil</option></select></label>
        </div>
        <label className="field">Açıklama<textarea rows={2} value={form.description} onChange={e => setForm({ ...form, description: e.target.value })} /></label>
        <button className="primary" disabled={form.description.length < 5 || !form.nb} onClick={submit}>Kaydet</button>
      </Section>
      <p className="note">Son güncelleme: {dt(new Date().toISOString())}</p>
    </>
  )
}

function centroid(g: Any): [number, number] {
  const ring: number[][] = g.type === 'Polygon' ? g.coordinates[0] : g.coordinates[0][0]
  const x = ring.reduce((a, p) => a + p[0], 0) / ring.length, y = ring.reduce((a, p) => a + p[1], 0) / ring.length
  return [x, y]
}
