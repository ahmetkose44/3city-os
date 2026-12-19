import { useState } from 'react'
import { api, type Any } from '../api'
import { dt } from '../format'
import { usePoll } from '../hooks'
import { Pill, Section } from '../ui'

const STATUS: Record<string, [string, string]> = { pending: ['warn', 'Bekliyor'], approved: ['ok', 'Onaylandı'], rejected: ['crit', 'Reddedildi'] }

export default function Approvals({ tenant, role, user, notify }: { tenant: string; role: string; user: string; notify: (m: string) => void }) {
  const acts = usePoll<Any>('/api/v1/actions', tenant + role + user, 15000)
  const log = usePoll<Any>('/api/v1/audit?limit=40', tenant, 15000)
  const [ver, setVer] = useState<Any>(null)
  const decide = async (id: string, d: 'approve' | 'reject') => {
    try { await api.post(`/api/v1/actions/${id}/${d}`); acts.reload(); log.reload(); notify(d === 'approve' ? 'Onaylandı ve uygulandı' : 'Reddedildi') }
    catch (e) { notify((e as Error).message) }
  }
  return (
    <>
      <Section title="İki aşamalı onay kuyruğu" note="Öneren kişi kendi talebini onaylayamaz. Onay için 'Vardiya amiri' veya 'Belediye Başkanı' rolüne ve farklı bir kullanıcı adına geçin (üst çubuk). Büyükşehir yetkisindeki işlemler ilçeden gelince KOM kuyruğuna düşer.">
        <ul className="actions">
          {(acts.data?.actions ?? []).map((a: Any) => (
            <li key={a.id}>
              <div className="row"><Pill level={STATUS[a.status][0]}>{STATUS[a.status][1]}</Pill><b>{a.action_tr}</b><small>{dt(a.created_at)}</small></div>
              <small>Hedef: {a.target} · Gerekçe: {a.reason}</small>
              <small>Öneren: {a.proposed_by} ({a.origin_tenant}){a.origin_tenant !== a.tenant_id && ` → ${a.tenant_id} kuyruğu`}{a.approved_by && ` · Karar: ${a.approved_by}`}</small>
              {a.can_decide && (
                <div className="row"><button className="primary" onClick={() => decide(a.id, 'approve')}>Onayla ve uygula</button><button onClick={() => decide(a.id, 'reject')}>Reddet</button></div>
              )}
            </li>
          ))}
          {!acts.data?.actions.length && <li className="empty">Kuyruk boş. Su, trafik veya acil durum panelinden bir işlem önerin.</li>}
        </ul>
      </Section>
      <Section title="Denetim zinciri" right={<button onClick={() => api.get<Any>('/api/v1/audit/verify').then(setVer)}>Zinciri doğrula</button>}
        note="Her kayıt bir öncekinin SHA-256 özetini içerir; veritabanı güncelleme ve silmeyi reddeder.">
        {ver && (ver.ok ? <div className="okbox">Zincir sağlam: {ver.checked} kayıt doğrulandı. Son özet {ver.head?.slice(0, 16)}…</div>
          : <div className="warnbox">Zincir {ver.broken_at} numaralı kayıtta kırık!</div>)}
        <ul className="audit">{(log.data?.entries ?? []).map((e: Any) => (
          <li key={e.seq}><code>#{e.seq}</code><span>{dt(e.ts)}</span><b>{e.action}</b><small>{e.actor} · {e.tenant_id}</small><code className="hash">{e.hash.slice(0, 10)}</code></li>
        ))}</ul>
      </Section>
    </>
  )
}
