// Vatandaş süper uygulaması: belediye tarafı. Başvurular, randevular, memnuniyetsiz puanlar ve canlı telefon önizlemesi.
import { useCallback, useEffect, useState } from 'react'
import { bcp47, tz } from '../i18n'
import { api, type Any } from '../api'
import { n0 } from '../format'
import { Kpi, Pill, Section } from '../ui'

const fmt = (iso: string) => new Date(iso).toLocaleString(bcp47(), { timeZone: tz(), day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
const ST: Record<string, string> = { received: 'warn', review: 'warn', approved: 'ok', completed: 'ok', rejected: 'crit' }

export default function CitizenApp({ tenant, notify }: { tenant: string; notify: (m: string) => void }) {
  const [d, setD] = useState<Any>(null)
  const load = useCallback(() => api.get<Any>('/api/v1/citizen-admin/summary').then(setD).catch(() => setD(null)), [])
  useEffect(() => { load(); const i = setInterval(load, 20000); return () => clearInterval(i) }, [load, tenant])
  const set = (id: string, status: string) => api.post(`/api/v1/citizen-admin/applications/${id}/status`, { status })
    .then(() => { notify(`${id} güncellendi; vatandaş uygulamasında görünür`); load() }).catch(e => notify(String(e.message ?? e)))
  return (
    <>
      {d && <div className="kpis">
        <Kpi label="Kayıtlı vatandaş" value={n0(d.citizens)} sub={`son 7 günde ${n0(d.new_citizens_7d)} yeni`} />
        <Kpi label="Uygulamadan talep" value={n0(d.app30)} sub="son 30 gün" />
        <Kpi label="Memnuniyet" value={d.rating30 ? `${d.rating30.toLocaleString(bcp47())}/5` : '—'} sub={`${n0(d.rated30)} puan · ${n0(d.unhappy30)} memnun değil`} level={d.rating30 >= 4 ? 'ok' : 'warn'} />
        <Kpi label="Bekleyen başvuru" value={n0(d.applications.filter((a: Any) => a.status === 'received' || a.status === 'review').length)} sub={`${d.appointments.length} yaklaşan randevu`} />
      </div>}
      <Section title="Vatandaşın telefonu (canlı)" note={<>Talep, takip, puanlama, e-belediye başvurusu, randevu, mahalle karnesi ve toplanma alanı tek uygulamada. Doğrudan açmak için: <a href="/vatandas.html" target="_blank" rel="noreferrer">/vatandas.html</a> (deneme kodu 123456).</>}>
        <div className="phone-wrap"><div className="phone-frame"><iframe title="Vatandaş uygulaması" src="/vatandas.html?embed=1" /></div></div>
      </Section>
      {d && <>
        <Section title="e-Belediye başvuruları">
          {d.applications.length === 0 ? <p className="muted">Henüz başvuru yok.</p> :
            <table className="tbl"><thead><tr><th>No</th><th>Hizmet</th><th>Durum</th><th>Hedef</th><th></th></tr></thead><tbody>
              {d.applications.map((a: Any) => <tr key={a.id}><td>{a.id}</td><td>{a.service}</td><td><Pill level={ST[a.status]}>{a.status_tr}</Pill></td><td><small>{a.due_at ? fmt(a.due_at) : '—'}</small></td>
                <td>{a.status === 'received' && <button className="btn ghost" onClick={() => set(a.id, 'review')}>İncele</button>}
                  {a.status === 'review' && <><button className="btn ghost" onClick={() => set(a.id, 'approved')}>Onayla</button> <button className="btn ghost" onClick={() => set(a.id, 'rejected')}>Reddet</button></>}
                  {a.status === 'approved' && <button className="btn ghost" onClick={() => set(a.id, 'completed')}>Tamamla</button>}</td></tr>)}
            </tbody></table>}
        </Section>
        <Section title="Yaklaşan randevular">
          {d.appointments.length === 0 ? <p className="muted">Yaklaşan randevu yok.</p> :
            <table className="tbl"><tbody>{d.appointments.map((a: Any) => <tr key={a.id}><td>{fmt(a.slot_at)}</td><td>{a.service}</td><td><small>{a.tenant_id}</small></td></tr>)}</tbody></table>}
        </Section>
        <Section title="Memnun olmayan vatandaşlar" note="2 ve altı puan verilen kayıt amire düşer. Pekin 12345 modelinde bu geri dönüş birimin aylık puanını etkiler; burada mahalle karnesine yansır.">
          {d.unhappy.length === 0 ? <p className="muted">Son 30 günde düşük puan yok.</p> :
            <table className="tbl"><tbody>{d.unhappy.map((k: Any) => <tr key={k.id}><td>{k.id}</td><td>{k.category_tr}</td><td>{'★'.repeat(k.citizen_rating)}</td><td><small>{k.citizen_comment ?? ''}</small></td></tr>)}</tbody></table>}
        </Section>
      </>}
    </>
  )
}
