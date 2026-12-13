// Saha ekipleri: ekip telefonundaki uygulamanın canlı önizlemesi ve ekiplerin anlık durumu.
import { useState } from 'react'
import type { FC } from '../api'
import { n0 } from '../format'
import { Kpi, Pill, Section } from '../ui'

const ST: Record<string, [string, string]> = { available: ['ok', 'Müsait'], en_route: ['warn', 'Yolda'], on_site: ['warn', 'Sahada'], off_duty: ['ok', 'Mesai dışı'] }

export default function Field({ teams, focus }: { teams: FC | null; focus: (c: [number, number]) => void }) {
  const L = (teams?.features ?? []).map(f => ({ ...f.properties, coords: f.geometry.coordinates as [number, number] }))
  const [sel, setSel] = useState<string | null>(null)
  const team = L.find(t => t.id === sel) ?? L.find(t => t.active > 0) ?? L[0]
  if (!team) return <div className="empty">Yükleniyor…</div>
  const busy = L.filter(t => t.status !== 'available').length
  return (
    <>
      <div className="kpis">
        <Kpi label="Ekip" value={n0(L.length)} sub={`${busy} ekip görevde`} />
        <Kpi label="Aktif iş" value={n0(L.reduce((a, t) => a + t.active, 0))} sub={`bugün ${n0(L.reduce((a, t) => a + t.done_24h, 0))} iş kapandı`} />
      </div>
      <Section title="Ekip telefonu (canlı)" right={<select value={team.id} onChange={e => { setSel(e.target.value); const t = L.find(x => x.id === e.target.value); if (t) focus(t.coords) }}>{L.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select>}
        note={<>Bu, ekiplerin telefonuna kurulan uygulamanın kendisidir; butonlar gerçek kaydı değiştirir. Telefonda doğrudan açmak için: <a href="/saha.html" target="_blank" rel="noreferrer">/saha.html</a> (ana ekrana eklenebilir, internet yokken çalışır).</>}>
        <div className="phone-wrap"><div className="phone-frame"><iframe key={team.id} title="Saha uygulaması" src={`/saha.html?team=${team.id}&embed=1`} /></div></div>
      </Section>
      <Section title="Uygulamanın yaptıkları">
        <ul className="incidents">
          <li><b>İş telefona anında düşer</b><small>ALO 153, Beyaz Masa ve sosyal hizmet görevleri; en yakın uygun ekip önerilir ya da ekip bekleyen işi üstlenir.</small></li>
          <li><b>Yola çıktım, vardım</b><small>Vatandaşa "ekibiniz yola çıktı" bildirimi gider; varış konumla kaydedilir, kayda uzaklık hesaplanır.</small></li>
          <li><b>Fotoğrafsız iş kapanmaz</b><small>Fotoğraf konum ve saatle damgalanır, iş yerine 300 m'den uzaksa kabul edilmez, özeti (SHA-256) denetim için saklanır.</small></li>
          <li><b>İnternet yokken çalışır</b><small>Eylemler telefonda gerçek zamanıyla sırada bekler, bağlantı gelince gönderilir; aynı eylem iki kez işlenmez.</small></li>
          <li><b>Sosyal hizmet ziyaretleri</b><small>Kişinin adı ve adresi yalnız görevli ekibin telefonunda görünür; iş kapanınca telefondan silinir.</small></li>
        </ul>
      </Section>
      <Section title="Ekipler">
        <table className="tbl"><thead><tr><th>Ekip</th><th>Durum</th><th>Şu anki iş</th><th>Bugün</th></tr></thead><tbody>
          {L.map(t => (
            <tr key={t.id} onClick={() => { setSel(t.id); focus(t.coords) }} style={{ cursor: 'pointer', background: t.id === team.id ? 'rgba(51,140,237,.14)' : undefined }}>
              <td>{t.name}</td><td><Pill level={ST[t.status][0]}>{ST[t.status][1]}</Pill></td><td><small>{t.current_job ?? '—'}</small></td><td>{t.done_24h}</td></tr>
          ))}
        </tbody></table>
      </Section>
    </>
  )
}
