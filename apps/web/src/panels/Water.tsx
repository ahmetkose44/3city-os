import { quantity } from '../units'
import { useEffect, useState } from 'react'
import { api, type Any } from '../api'
import { Bars, LineChart } from '../charts'
import { n0, n1, tl } from '../format'
import { usePoll } from '../hooks'
import { Mock, Pill, Section } from '../ui'
import { TideCards } from './LiveUS'

export default function Water({ tenant, focus, notify }: { tenant: string; focus: (c: [number, number]) => void; notify: (m: string) => void }) {
  const { data } = usePoll<Any>('/api/v1/water/dmas', tenant, 60000)
  const [sel, setSel] = useState<string | null>(null)
  const [ts, setTs] = useState<Any[]>([])
  const [red, setRed] = useState(0.5)
  const [sc, setSc] = useState<Any>(null)
  const dmas: Any[] = data?.dmas ?? []
  const cur = dmas.find(d => d.id === sel) ?? dmas[0]

  useEffect(() => {
    if (!cur) return
    api.get<Any>(`/api/v1/timeseries?entity=${encodeURIComponent(cur.id)}&attr=flow&hours=48`).then(r => {
      setTs([{ name: 'Giriş debisi', points: r.points },
        { name: 'Gece min. debi (MNF)', color: 'var(--warning)', dashed: true, points: r.points.map((p: Any) => ({ t: p.t, v: cur.mnf_m3_h })) }])
    })
  }, [cur?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!cur) return
    const t = setTimeout(() => api.post<Any>('/api/v1/water/pressure-scenario', { dma_id: cur.id, reduction_bar: red }).then(setSc).catch(() => setSc(null)), 250)
    return () => clearTimeout(t)
  }, [cur?.id, red]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!data) return <div className="empty">Yükleniyor…</div>
  if (!dmas.length) return <div className="empty">Bu kiracının sınırında DMA yok.</div>

  const propose = async () => {
    try {
      const r = await api.post<Any>('/api/v1/actions', { action: 'pressure_setpoint', target: cur.code, params: { reduction_bar: red }, reason: `Gece basıncını ${red} bar düşür: yıllık ${n0(sc.saved_m3_year)} m³ tasarruf` })
      notify(r.message)
    } catch (e) { notify(String((e as Error).message)) }
  }

  return (
    <>
      <Section title="Gelir getirmeyen su, DMA bazında" right={<Mock />} note={data.method}>
        <Bars rows={dmas.map(d => ({ label: d.code + ' ' + d.name.split(' ').slice(1).join(' '), value: d.nrw_pct, color: d.nrw_pct > 25 ? 'var(--serious)' : 'var(--s1)', status: d.nrw_pct > 25 ? 'warn' : undefined, note: d.nrw_pct > 25 ? 'kaçak şüphesi' : undefined }))} unit="%" />
      </Section>

      <TideCards focus={focus} />

      <Section title="DMA'lar">
        <table className="tbl">
          <thead><tr><th>DMA</th><th>Giriş m³/gün</th><th>MNF m³/sa</th><th>Kaçak m³/sa</th><th>Basınç {quantity(1, 'bar')[1]}</th><th /></tr></thead>
          <tbody>
            {dmas.map(d => (
              <tr key={d.id} className={d.id === cur.id ? 'sel' : ''} onClick={() => { setSel(d.id); focus([d.lon, d.lat]) }}>
                <td><b>{d.code}</b> {d.new_network_ebrd && <span className="tag">yeni şebeke</span>}<small>{d.neighborhoods.join(', ')}</small></td>
                <td>{n0(d.inflow_m3_day)}</td><td>{n1(d.mnf_m3_h)}</td><td>{n1(d.leak_m3_h)}</td><td>{n1(quantity(d.pressure_avg_bar, 'bar', 1)[0])}</td>
                <td>{d.leak_alert ? <Pill level="warn">%{n1(d.nrw_pct)}</Pill> : <Pill level="ok">%{n1(d.nrw_pct)}</Pill>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title={`${cur.name}: giriş debisi, 48 saat`} right={<Mock />} note="Gece 02:00-04:00 arasındaki en düşük debi (MNF) kaçağın ve yasal gece tüketiminin toplamıdır.">
        <LineChart series={ts} unit="m³/sa" />
      </Section>

      <Section title="Basınç yönetimi senaryosu" note={sc?.note}>
        <label className="slider">Gece basıncını düşür: <b>{n1(red)} bar</b>
          <input type="range" min={0.1} max={2} step={0.1} value={red} onChange={e => setRed(+e.target.value)} />
        </label>
        {sc && (
          <>
            <div className="compare">
              <div><span>Kaçak (gece)</span><b>{n1(sc.leak_before_m3_h)} → {n1(sc.leak_after_m3_h)}</b><small>m³/sa</small></div>
              <div><span>Yıllık tasarruf</span><b>{n0(sc.saved_m3_year)}</b><small>m³</small></div>
              <div><span>Yıllık fayda</span><b>{tl(sc.saved_tl_year)}</b><small>varsayım: birim maliyet</small></div>
              <div><span>Kritik düğüm</span><b className={sc.feasible ? '' : 'lv-crit'}>{n1(sc.critical_node_bar)} bar</b><small>alt sınır 2 bar</small></div>
            </div>
            {!sc.feasible && <div className="warnbox">Kritik düğümde basınç 2 bar hizmet sınırının altına iniyor. Yüksek katlarda su kesilir; daha küçük bir düşüş seçin.</div>}
            <button className="primary" disabled={!sc.feasible} onClick={propose}>Basınç hedefini onaya gönder</button>
            <p className="note">{sc.model}</p>
          </>
        )}
      </Section>
    </>
  )
}
