// Mahalle karnesi (Pekin 12345 modeli): her kaydın yanıt, çözüm ve memnuniyet sonucuyla mahalleler sıralanır.
import { useEffect, useState } from 'react'
import { api, type Any } from '../api'
import { n0 } from '../format'
import { Kpi, Mock, Pill, Section, Tabs } from '../ui'

const lv = (s: number | null) => (s == null ? 'warn' : s >= 75 ? 'ok' : s >= 55 ? 'warn' : 'crit')
const W_TR: Record<string, string> = { sla: 'Hedef sürede çözüm', speed: 'Çözüm hızı', response: 'İlk yanıt', rating: 'Vatandaş puanı', reopen: 'Yeniden açılmama' }

export default function Performance({ tenant, onValues, focus, neighborhoods }: {
  tenant: string; onValues: (v: Record<string, number> | null) => void; focus: (c: [number, number]) => void; neighborhoods: Any
}) {
  const [days, setDays] = useState<'30' | '7' | '90'>('30')
  const [d, setD] = useState<Any>(null)
  const [units, setUnits] = useState<Any[]>([])
  const [tab, setTab] = useState<'nb' | 'units'>('nb')
  const [sel, setSel] = useState<string | null>(null)
  useEffect(() => {
    api.get<Any>(`/api/v1/performance/neighborhoods?days=${days}`).then(x => { setD(x); onValues(x.values) }).catch(() => setD(null))
    api.get<Any[]>(`/api/v1/performance/units?days=${days}`).then(setUnits).catch(() => setUnits([]))
  }, [tenant, days]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onValues(null), []) // eslint-disable-line react-hooks/exhaustive-deps
  if (!d) return <div className="empty">Yükleniyor…</div>
  const L: Any[] = d.neighborhoods
  const scored = L.filter(o => o.score != null)
  const nb = L.find(o => o.id === sel)
  const go = (id: string) => {
    setSel(id)
    const f = neighborhoods?.features?.find((x: Any) => x.id === id)
    if (f) { const ring = (f.geometry.type === 'MultiPolygon' ? f.geometry.coordinates[0][0] : f.geometry.coordinates[0]) as number[][]; const xs = ring.map(p => p[0]), ys = ring.map(p => p[1]); focus([(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]) }
  }
  const best = scored.slice(0, 8), worst = scored.slice(-8).reverse()
  return (
    <>
      <div className="kpis">
        <Kpi label="Şehir ortalaması" value={d.city.score ?? '—'} sub={`${d.days} gün · 100 üzerinden`} level={lv(d.city.score)} />
        <Kpi label="Değerlendirilen kayıt" value={n0(d.city.complaints)} sub={`${d.city.scored} mahalle puanlandı, ${d.city.unscored} mahallede kayıt az`} />
        <Kpi label="En iyi" value={best[0]?.name ?? '—'} sub={best[0] ? `${best[0].score} puan` : ''} onClick={() => best[0] && go(best[0].id)} />
        <Kpi label="En geride" value={worst[0]?.name ?? '—'} sub={worst[0] ? `${worst[0].score} puan` : ''} level="crit" onClick={() => worst[0] && go(worst[0].id)} />
      </div>
      <div className="row-between"><Tabs items={[['nb', 'Mahalleler'], ['units', 'Birimler ve ekipler']]} value={tab} onChange={setTab} />
        <Tabs items={[['7', '7 gün'], ['30', '30 gün'], ['90', '90 gün']]} value={days} onChange={setDays} /></div>

      {nb && (
        <Section title={`${nb.name} karnesi`} right={<button className="btn ghost" onClick={() => setSel(null)}>Kapat</button>}>
          {nb.score == null ? <p className="muted">Bu dönemde {nb.n} kayıt var; puan için en az {d.min_n} kayıt gerekir.</p> : <>
            <p><Pill level={lv(nb.score)}>{nb.score} puan</Pill> {nb.rank}. sıra / {scored.length} · {nb.trend != null && (nb.trend >= 0 ? `önceki döneme göre +${nb.trend}` : `önceki döneme göre ${nb.trend}`)}</p>
            <table className="tbl"><tbody>
              {Object.entries(nb.parts).map(([k, v]) => <tr key={k}><td>{W_TR[k]} <small className="muted">(%{Math.round(d.weights[k] * 100)})</small></td><td><span className="bar"><i style={{ width: `${(v as number) * 100}%` }} /></span></td><td>{Math.round((v as number) * 100)}</td></tr>)}
            </tbody></table>
            <p className="muted">{nb.n} kayıt · binde {nb.per_1000} · hedef sürede çözüm %{nb.sla_pct} · çözüm medyanı {nb.resolve_median_h} sa · ilk yanıt {nb.response_median_min ?? '—'} dk · vatandaş puanı {nb.rating ?? '—'} ({nb.ratings} oy) · en sık konu: {nb.top_category ?? '—'}</p>
          </>}
        </Section>
      )}

      {tab === 'nb' && <>
        <Section title="En iyi mahalleler" right={<Mock />}><NbTable rows={best} onPick={go} /></Section>
        <Section title="En geride kalan mahalleler" note="Haritada mahalleler puana göre renklendi: kırmızı düşük, yeşil yüksek."><NbTable rows={worst} onPick={go} /></Section>
        <Section title="Tüm sıralama"><NbTable rows={scored} onPick={go} /></Section>
      </>}
      {tab === 'units' && <Section title="Birim ve ekip sıralaması" right={<Mock />}>
        <table className="tbl"><thead><tr><th>Ekip</th><th>Puan</th><th>Kayıt</th><th>Hedefte</th><th>Medyan</th><th>Puan (vatandaş)</th></tr></thead><tbody>
          {units.map(u => <tr key={u.id}><td>{u.name}</td><td><Pill level={lv(u.score)}>{u.score ?? '—'}</Pill></td><td>{u.n}</td><td>{u.sla_pct != null ? `%${u.sla_pct}` : '—'}</td><td>{u.resolve_median_h ?? '—'} sa</td><td>{u.rating ?? '—'}</td></tr>)}
        </tbody></table>
      </Section>}

      <Section title="Puan nasıl hesaplanır">
        <ul className="incidents">
          {Object.entries(d.weights).map(([k, w]) => <li key={k}><b>{W_TR[k]} · %{Math.round((w as number) * 100)}</b></li>)}
        </ul>
        <p className="note">Pekin'de 12345 hattına gelen her kayıt böyle değerlendirilir ve sokak yönetimleri her ay sıralanır. Burada ALO 153, Beyaz Masa, CİMER, mobil uygulama ve grid görevlisi kayıtlarının hepsi mahallesine göre sayılır; Büyükşehir işleri de mahallenin puanına girer. {d.note}</p>
      </Section>
    </>
  )
}

function NbTable({ rows, onPick }: { rows: Any[]; onPick: (id: string) => void }) {
  return <table className="tbl"><thead><tr><th>#</th><th>Mahalle</th><th>Puan</th><th>Eğilim</th><th>Kayıt</th><th>Hedefte</th><th>Vatandaş</th></tr></thead><tbody>
    {rows.map(o => <tr key={o.id} onClick={() => onPick(o.id)} style={{ cursor: 'pointer' }}>
      <td>{o.rank}</td><td>{o.name}</td><td><Pill level={lv(o.score)}>{o.score}</Pill></td>
      <td className={o.trend > 0 ? 'lv-ok' : o.trend < 0 ? 'lv-crit' : ''}>{o.trend == null ? '—' : o.trend > 0 ? `▲ ${o.trend}` : o.trend < 0 ? `▼ ${-o.trend}` : '='}</td>
      <td>{o.n}</td><td>%{o.sla_pct}</td><td>{o.rating ?? '—'}</td></tr>)}
  </tbody></table>
}
