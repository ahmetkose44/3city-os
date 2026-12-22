// Nüfus ve sosyal modül: mahalle düzeyinde yaş-cinsiyet, engelli, bakıma muhtaç, yalnız yaşayan yaşlı, memnuniyet;
// kural tabanlı çıkarımlar; KVKK: toplulaştırma, 10 kişi altı gizleme, amaçlı ve süreli kişi düzeyi erişim.
import { useEffect, useState } from 'react'
import { api, type Any, type FC } from '../api'
import { Bars } from '../charts'
import { n0, n1 } from '../format'
import { usePoll } from '../hooks'
import { Kpi, Mock, Pill, Section } from '../ui'

const LV: Record<string, string> = { critical: 'crit', warning: 'warn', info: 'ok' }
const fmtK = (v: number | null) => (v == null ? '<10' : n0(v))

export default function Social({ tenant, role, neighborhoods, onValues, focus, go, notify }: {
  tenant: string; role: string; neighborhoods: FC | null
  onValues: (v: Record<string, number> | null) => void; focus: (c: [number, number]) => void; go: (v: string) => void; notify: (m: string) => void
}) {
  const [nb, setNb] = useState<string | null>(null)
  const [metric, setMetric] = useState('elderly_pct')
  const all = usePoll<Any>('/api/v1/social/overview', tenant, 0).data
  const one = usePoll<Any>(nb ? `/api/v1/social/overview?neighborhood=${nb}` : null, tenant + nb, 0).data
  const insights = usePoll<Any[]>('/api/v1/social/insights', tenant, 60000).data
  const data = nb ? one : all

  useEffect(() => {
    if (!all) return
    onValues(Object.fromEntries(all.neighborhoods.filter((r: Any) => r[metric] != null).map((r: Any) => [r.id, metric === 'satisfaction' ? 100 - r[metric] : r[metric]])))
    return () => onValues(null)
  }, [all, metric]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => setNb(null), [tenant])

  if (!data || !all) return <div className="empty">Yükleniyor…</div>
  const k = data.kpis
  const [mName, mUnit] = all.metrics[metric]
  const ranked = [...all.neighborhoods].filter((r: Any) => r[metric] != null)
    .sort((a: Any, b: Any) => metric === 'satisfaction' ? a[metric] - b[metric] : b[metric] - a[metric]).slice(0, 8)
  const pick = (id: string) => {
    setNb(id)
    const f = neighborhoods?.features.find(f => f.properties.id === id)
    if (f) focus(centroid(f.geometry))
  }

  return (
    <>
      <p className="lead">{nb ? <><b>{data.neighborhoods[0]?.name} Mahallesi</b> · <button className="lnk" onClick={() => setNb(null)}>tüm kapsama dön</button></> : 'Bir mahalleyi listeden seçin; harita seçilen göstergeye göre renklenir.'} {data.is_mock && <Mock />}</p>
      <div className="kpis">
        <Kpi label="Nüfus" value={n0(k.population)} sub={`kadın %${n1(k.female_pct)} · erkek %${n1(100 - k.female_pct)}`} />
        <Kpi label="65 yaş üstü" value={`%${n1(k.elderly_pct)}`} sub={`80+ %${n1(k.over80_pct)}`} />
        <Kpi label="Engelli" value={`%${n1(k.disabled_pct)}`} sub={`${fmtK(k.disabled)} kişi`} />
        <Kpi label="Bakıma muhtaç" value={fmtK(k.care_dependent)} sub="evde bakım kaydı" level="warn" />
        <Kpi label="Yalnız yaşayan 65+" value={fmtK(k.elderly_alone)} sub="kışta öncelikli" />
        <Kpi label="Yaşam memnuniyeti" value={`${n0(k.satisfaction)}/100`} sub={`belediye anketi, n=${n0(k.satisfaction_n)}`} level={k.satisfaction < 55 ? 'warn' : 'ok'} />
      </div>

      <Section title="Yaş ve cinsiyet" note="Kadın ve erkek ayrı gösterilir; çubuğun üzerinde durunca kişi sayısı çıkar. 10 kişinin altındaki gruplar gizlenir.">
        <Pyramid rows={data.pyramid} />
      </Section>

      <Section title="Haritada göster" right={<select value={metric} onChange={e => setMetric(e.target.value)}>{Object.entries(all.metrics).map(([kk, v]: [string, Any]) => <option key={kk} value={kk}>{v[0]}</option>)}</select>}
        note={metric === 'satisfaction' ? 'Memnuniyette düşük olan mahalleler koyu renkte.' : 'Koyu renk yüksek değer.'}>
        <Bars rows={ranked.map((r: Any) => ({ label: r.name, value: r[metric], note: undefined, color: 'var(--s7)', onClick: () => pick(r.id) }))} format={v => `${mUnit === '%' ? '%' : ''}${mUnit === 'kişi' ? n0(v) : n1(v)}${mUnit === '/100' ? '/100' : ''}`} />
        <div className="chips">{ranked.map((r: Any) => <button key={r.id} className={nb === r.id ? 'on' : ''} onClick={() => pick(r.id)}>{r.name}</button>)}</div>
        <small>{mName}: {metric === 'satisfaction' ? 'en düşük' : 'en yüksek'} 8 mahalle</small>
      </Section>

      <Section title="Sistemin çıkarımları" note="Kurallar gerçek kurum konumlarını (sağlık, park, ibadethane), bina risk sınıflarını ve şikâyetleri mahalle göstergeleriyle birleştirir.">
        <ul className="incidents">{(insights ?? []).map((r, i) => (
          <li key={i}><div className="inc-head"><Pill level={LV[r.level]}>{r.level === 'critical' ? 'Öncelikli' : r.level === 'warning' ? 'Önerilen' : 'Bilgi'}</Pill><b>{r.title}</b></div>
            <small>{r.why}</small>
            <div className="row">{r.neighborhoods.slice(0, 3).map((id: string) => <button key={id} onClick={() => pick(id)}>{all.neighborhoods.find((x: Any) => x.id === id)?.name}</button>)}
              {['complaints', 'emergency', 'alerts', 'field'].includes(r.module) && <button onClick={() => go(r.module === 'uyari' ? 'alerts' : r.module === 'saha' ? 'field' : r.module)}>Modülü aç</button>}</div></li>
        ))}</ul>
      </Section>

      <Sensitive role={role} nb={nb ?? [...all.neighborhoods].sort((a: Any, b: Any) => (b.care_dependent ?? 0) - (a.care_dependent ?? 0))[0]?.id}
        nbName={(nb ? data.neighborhoods[0]?.name : [...all.neighborhoods].sort((a: Any, b: Any) => (b.care_dependent ?? 0) - (a.care_dependent ?? 0))[0]?.name) ?? ''}
        purposes={all.purposes} notify={notify} />

      <Section title="Veri nereden gelir">
        <table className="tbl"><thead><tr><th>Veri</th><th>Kaynak</th><th>Nasıl bağlanır</th></tr></thead><tbody>
          <tr><td>Nüfus, yaş, cinsiyet</td><td>MERNİS ve Adrese Dayalı Nüfus Kayıt Sistemi</td><td>Kimlik Paylaşım Sistemi protokolü; panoya yalnız mahalle toplamı yansır</td></tr>
          <tr><td>Engelli, yaşlı, bakıma muhtaç</td><td>Belediye engelli ve evde bakım birimleri; Aile ve Sosyal Hizmetler Bakanlığı</td><td>Belediye kaydı doğrudan; bakanlık verisi protokolle</td></tr>
          <tr><td>Yaşam memnuniyeti</td><td>TÜİK yalnız il ve ülke düzeyinde yayımlar</td><td>Mahalle düzeyi için belediye anketi (uygulama, SMS, muhtarlık)</td></tr>
          <tr><td>Sağlık, okul, park, ibadethane konumları</td><td>Overture Maps / OpenStreetMap (gerçek, 1.305 nokta)</td><td>Hazır; müftülük, il sağlık ve MEB listeleriyle doğrulanır</td></tr>
        </tbody></table>
      </Section>
    </>
  )
}

function Pyramid({ rows }: { rows: Any[] }) {
  const max = Math.max(...rows.flatMap(r => [r.male_pct, r.female_pct])) * 1.1 || 1
  const W = 380, cx = 190, bw = 140, rh = 24
  return (
    <>
      <svg viewBox={`0 0 ${W} ${rows.length * rh + 6}`} width="100%" role="img" aria-label="Yaş ve cinsiyet piramidi">
        {[...rows].reverse().map((r, i) => {
          const wm = (r.male_pct / max) * bw, wf = (r.female_pct / max) * bw, y = 3 + i * rh
          return (
            <g key={r.band}>
              <rect x={cx - 24 - wm} y={y} width={wm} height={rh - 6} rx={4} fill="var(--s1)"><title>{`${r.band} yaş · erkek ${fmtK(r.male)} (%${n1(r.male_pct)})`}</title></rect>
              <rect x={cx + 24} y={y} width={wf} height={rh - 6} rx={4} fill="var(--s5)"><title>{`${r.band} yaş · kadın ${fmtK(r.female)} (%${n1(r.female_pct)})`}</title></rect>
              <text x={cx} y={y + 13} textAnchor="middle" fontSize="11" fill="var(--ink)">{r.band}</text>
              <text x={cx - 28 - wm} y={y + 13} textAnchor="end" fontSize="10.5" fill="var(--ink-2)">%{n1(r.male_pct)}</text>
              <text x={cx + 28 + wf} y={y + 13} fontSize="10.5" fill="var(--ink-2)">%{n1(r.female_pct)}</text>
            </g>
          )
        })}
      </svg>
      <ul className="legend-list inline"><li><i style={{ background: 'var(--s1)' }} />Erkek</li><li><i style={{ background: 'var(--s5)' }} />Kadın</li></ul>
    </>
  )
}

function Sensitive({ role, nb, nbName, purposes, notify }: { role: string; nb: string; nbName: string; purposes: string[]; notify: (m: string) => void }) {
  const [purpose, setPurpose] = useState(purposes[0])
  const [acc, setAcc] = useState<{ id: string; exp: number; nb: string } | null>(null)
  const [list, setList] = useState<Any[]>([])
  const [sent, setSent] = useState<Record<string, string>>({})
  const [left, setLeft] = useState(0)
  useEffect(() => {
    if (!acc) return
    const t = setInterval(() => {
      const s = Math.max(0, Math.round((acc.exp - Date.now()) / 1000)); setLeft(s)
      if (!s) { setAcc(null); setList([]); notify('Erişim süresi doldu, kayıtlar kapandı') }
    }, 1000)
    return () => clearInterval(t)
  }, [acc]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (acc && acc.nb !== nb) close() }, [nb]) // eslint-disable-line react-hooks/exhaustive-deps

  if (role !== 'sosyal') return (
    <Section title="Kişi düzeyinde kayıtlar kilitli">
      <p className="note">Yaşlı, engelli ve bakıma muhtaç vatandaşların kişi kayıtları sağlık ve engellilik bilgisi içerir; KVKK'da özel nitelikli kişisel veridir. Bu bölüm yalnız <b>Sosyal hizmetler uzmanı</b> rolüne, bir amaç seçilerek ve denetim kaydına yazılarak açılır. Denemek için üstteki rol seçiciden bu rolü seçin.</p>
    </Section>
  )
  const open = async () => {
    try {
      const a = await api.post<Any>('/api/v1/social/access', { neighborhood_id: nb, purpose })
      const p = await api.get<Any>(`/api/v1/social/access/${a.access_id}/persons`)
      setAcc({ id: a.access_id, exp: new Date(a.expires_at).getTime(), nb }); setList(p.persons); setSent({})
      notify('Erişim denetim kaydına yazıldı, 15 dakika açık')
    } catch (e) { notify((e as Error).message) }
  }
  async function close() {
    if (acc) await api.post(`/api/v1/social/access/${acc.id}/close`).catch(() => null)
    setAcc(null); setList([])
  }
  const visit = async (pid: string) => {
    try {
      const r = await api.post<Any>(`/api/v1/social/access/${acc!.id}/visit`, { person_id: pid })
      setSent({ ...sent, [pid]: r.id }); notify(r.assigned ? `Ziyaret görevi ${r.id} ekibin telefonuna gönderildi` : `Ziyaret görevi ${r.id} sıraya alındı`)
    } catch (e) { notify((e as Error).message) }
  }
  return (
    <Section title={`Kişi düzeyinde kayıtlar · ${nbName}`} right={acc ? <Pill level="warn">{Math.floor(left / 60)}:{String(left % 60).padStart(2, '0')} kaldı</Pill> : undefined}
      note="Adlar ve adresler maskeli. Tam bilgi yalnız ziyaret görevi verilen ekibin telefonuna gider. Her açılış, okuma ve görev denetim zincirine yazılır.">
      {!acc ? (
        <div className="row"><select value={purpose} onChange={e => setPurpose(e.target.value)}>{purposes.map(p => <option key={p}>{p}</option>)}</select>
          <button className="primary" style={{ marginTop: 0 }} onClick={open}>Amacı kaydet ve aç</button></div>
      ) : (
        <>
          <table className="tbl"><thead><tr><th>Kayıt</th><th>Yaş</th><th>Durum</th><th>İhtiyaç</th><th /></tr></thead><tbody>
            {list.map(r => (
              <tr key={r.id}><td><b>{r.masked_name}</b><br /><small>{r.id} · {r.address_masked}</small></td><td>{r.age}</td><td>{r.condition}</td><td>{r.need}</td>
                <td>{sent[r.id] ? <small>{sent[r.id]}</small> : <button onClick={() => visit(r.id)}>Ziyaret görevi</button>}</td></tr>
            ))}
          </tbody></table>
          <div className="row"><span className="mock">SENTETİK ÖRNEK</span><button onClick={close}>Kayıtları kapat</button></div>
        </>
      )}
    </Section>
  )
}

function centroid(g: Any): [number, number] {
  const ring = g.type === 'MultiPolygon' ? g.coordinates[0][0] : g.coordinates[0]
  const n = ring.length
  return [ring.reduce((a: number, c: number[]) => a + c[0], 0) / n, ring.reduce((a: number, c: number[]) => a + c[1], 0) / n]
}
