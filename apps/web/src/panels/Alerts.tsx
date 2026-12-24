// Vatandaş uyarıları: şablon seç, mahalle ve kanal seç, hedef kitleyi gör, iki aşamalı onaya gönder.
import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import { Bars, SERIES } from '../charts'
import { dt, n0 } from '../format'
import { usePoll } from '../hooks'
import { metro, tr } from '../i18n'
import { Mock, Pill, Section } from '../ui'

const CH: [string, string][] = [['sms', 'SMS'], ['push', 'Belediye uygulaması'], ['email', 'E-posta']]
const SEV: [string, string][] = [['Minor', 'Bilgi'], ['Moderate', 'Orta'], ['Severe', 'Ciddi'], ['Extreme', 'Olağanüstü']]
const ST: Record<string, [string, string]> = { queued: ['warn', 'Kuyrukta'], sending: ['warn', 'Gönderiliyor'], sent: ['ok', 'Gönderildi'], failed: ['crit', 'Hata'] }

export default function Alerts({ tenant, neighborhoods, notify }: { tenant: string; neighborhoods: FC | null; notify: (m: string) => void }) {
  const list = usePoll<Any>('/api/v1/alerts', tenant, 8000)
  // Şablon metni vatandaşa gider: forma ekrandaki dilde yazılır
  const tpls: Any[] = (list.data?.templates ?? []).map((t: Any) => ({ ...t, headline: tr(t.headline), body: tr(t.body) }))
  const [form, setForm] = useState<Any>({ event: 'water_outage', severity: 'Minor', headline: '', body: '', channels: ['sms', 'push', 'email'] })
  const [nbs, setNbs] = useState<string[]>([])
  const [filter, setFilter] = useState('')
  const [aud, setAud] = useState<Any>(null)

  useEffect(() => { if (tpls.length && !form.headline) setForm((f: Any) => ({ ...f, ...tpls[1] })) }, [tpls.length]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const t = setTimeout(() => api.post<Any>('/api/v1/alerts/audience', { neighborhoods: nbs, channels: form.channels }).then(setAud).catch(() => setAud(null)), 200)
    return () => clearTimeout(t)
  }, [nbs, form.channels, tenant])

  const mine = (neighborhoods?.features ?? []).filter(f => tenant === metro() || f.properties.tenant_id === tenant)
    .sort((a, b) => a.properties.name.localeCompare(b.properties.name, 'tr'))
  const shown = mine.filter(f => f.properties.name.toLocaleLowerCase('tr').includes(filter.toLocaleLowerCase('tr')))
  const toggle = (id: string) => setNbs(s => (s.includes(id) ? s.filter(x => x !== id) : [...s, id]))
  const submit = async () => {
    try {
      const names = nbs.length ? mine.filter(f => nbs.includes(f.properties.id)).map(f => f.properties.name).join(', ') : tr('Tüm hizmet alanı')
      const r = await api.post<Any>('/api/v1/actions', { action: 'mass_alert', target: names.slice(0, 190), params: { ...form, neighborhoods: nbs }, reason: `${form.headline} (${aud?.people ?? 0} kişi)` })
      notify(r.message + ' Onay ve denetim ekranından ikinci kişi onaylayınca gönderilir.')
    } catch (e) { notify((e as Error).message) }
  }
  const subs = list.data?.subscribers

  return (
    <>
      {subs && (
        <Section title="Uyarı aboneleri" right={<Mock />} note="Gerçekte belediye uygulaması ve e-Devlet üzerinden KVKK açık rızasıyla kayıt olunur.">
          <Bars rows={[{ label: 'SMS', value: subs.sms, color: SERIES[0] }, { label: 'Belediye uygulaması', value: subs.push, color: SERIES[1] }, { label: 'E-posta', value: subs.email, color: SERIES[2] }]} format={n0} unit="kişi" />
        </Section>
      )}
      <Section title="Yeni uyarı" note="Uyarı doğrudan gitmez: ikinci bir yetkili onaylayınca SMS, uygulama bildirimi ve e-posta olarak gönderilir ve OASIS CAP 1.2 iletisi üretilir.">
        <div className="tpls">{tpls.map(t => <button key={t.headline} onClick={() => setForm((f: Any) => ({ ...f, ...t }))} className={form.headline === t.headline ? 'on' : ''}>{t.headline}</button>)}</div>
        <label className="field">Başlık<input value={form.headline} onChange={e => setForm({ ...form, headline: e.target.value })} maxLength={120} /></label>
        <label className="field">Metin <small>({form.body.length}/300, SMS için kısa tutun)</small><textarea rows={3} value={form.body} onChange={e => setForm({ ...form, body: e.target.value })} maxLength={300} /></label>
        <label className="field">Önem<select value={form.severity} onChange={e => setForm({ ...form, severity: e.target.value })}>{SEV.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label>
        <div className="field">Kanallar<div className="row">{CH.map(([k, l]) => (
          <label key={k} className="chk"><input type="checkbox" checked={form.channels.includes(k)} onChange={e => setForm({ ...form, channels: e.target.checked ? [...form.channels, k] : form.channels.filter((c: string) => c !== k) })} />{l}</label>
        ))}</div></div>
        <div className="field">Hedef mahalleler <small>{nbs.length ? `${nbs.length} seçili` : 'seçilmezse tüm hizmet alanı'}</small>
          <input placeholder="Mahalle ara…" value={filter} onChange={e => setFilter(e.target.value)} />
          <div className="nb-pick">{shown.map(f => (
            <label key={f.properties.id} className={nbs.includes(f.properties.id) ? 'on' : ''}><input type="checkbox" checked={nbs.includes(f.properties.id)} onChange={() => toggle(f.properties.id)} />{f.properties.name}</label>
          ))}</div>
        </div>
        {aud && <div className="compare">
          <div><span>Ulaşılacak kişi</span><b>{n0(aud.people)}</b><small><Mock /></small></div>
          <div><span>Kanal başına</span><b style={{ fontSize: 13 }}>{CH.map(([k, l]) => `${l}: ${n0(aud.by_channel[k] ?? 0)}`).join(' · ')}</b></div>
        </div>}
        <button className="primary" disabled={!form.headline || !form.body || !form.channels.length} onClick={submit}>Onaya gönder</button>
      </Section>
      <Section title="Gönderilen uyarılar" note="Geliştirme ortamında SMS ve uygulama bildirimleri kayda yazılır; e-postalar http://localhost:8025 adresindeki Mailpit kutusunda görünür.">
        <ul className="actions">{(list.data?.alerts ?? []).map((a: Any) => (
          <li key={a.id}>
            <div className="row"><Pill level={ST[a.status][0]}>{ST[a.status][1]}</Pill><b>{a.headline}</b><small>{dt(a.created_at)}</small></div>
            <small>{a.body}</small>
            <small>{a.nb_count ? `${a.nb_count} mahalle` : 'Tüm hizmet alanı'} · {a.created_by} · {a.tenant_id}</small>
            {a.stats && <div className="row">{Object.entries(a.stats).map(([k, v]) => <span key={k} className={`tag ${k.endsWith('failed') ? 'bad' : ''}`}>{k.replace(':sent', ' ✓').replace(':failed', ' ✗')} {String(v)}</span>)}</div>}
            <a className="link" href={`/api/v1/alerts/${a.id}/cap`} target="_blank" rel="noreferrer" onClick={e => { e.preventDefault(); openCap(a.id) }}>CAP iletisini gör</a>
          </li>
        ))}{!list.data?.alerts.length && <li className="empty">Henüz uyarı gönderilmedi.</li>}</ul>
      </Section>
    </>
  )
}

async function openCap(id: string) {
  const s = JSON.parse(localStorage.getItem('3city.session') ?? '{}')
  const r = await fetch(`/api/v1/alerts/${id}/cap`, { headers: { 'X-Tenant': s.tenant ?? metro() } })
  const w = window.open('', '_blank')
  if (w) { w.document.body.innerText = await r.text(); w.document.title = 'CAP 1.2' }
}
