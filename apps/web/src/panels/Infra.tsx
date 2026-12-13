// Altyapı haritası: elektrik, iletişim (gerçek, OSM); içme suyu, kanalizasyon, doğalgaz, fiber (şematik) ve
// AYKOME kazı izni çakışma kontrolü.
import type { Any } from '../api'
import { usePoll } from '../hooks'
import { n0 } from '../format'
import { NETWORKS } from '../MapView'
import { Kpi, Pill, Section } from '../ui'

export default function Infra({ tenant, nets, setNets, infra, focus }: {
  tenant: string; nets: string[]; setNets: (n: string[]) => void; infra: Any; focus: (c: [number, number]) => void
}) {
  const ay = usePoll<Any>('/api/v1/city/aykome', tenant, 60000).data
  const ops = usePoll<Any>('/api/v1/city/ops', tenant, 60000).data
  const sum: Record<string, Any> = Object.fromEntries((infra?.summary ?? []).map((s: Any) => [s.kind, s]))
  const permits = ops?.works?.permits ?? []
  return (
    <>
      <div className="kpis">
        <Kpi label="Enerji nakil hattı" value={`${n0(sum.pl?.km)} km`} sub={`${n0(sum.pl?.count)} hat · OSM`} />
        <Kpi label="Trafo ve santral" value={n0((sum.ss?.count ?? 0) + (sum.pp?.count ?? 0) + (sum.gen?.count ?? 0))} sub={`${n0(sum.pt?.count)} direk`} />
        <Kpi label="İletişim kulesi" value={n0(sum.ct?.count)} sub="baz istasyonu ve kule" />
        <Kpi label="Kazı çakışması" value={n0(ay?.conflicts?.length)} sub="AYKOME kontrolü" level={ay?.conflicts?.some((c: Any) => c.level === 'crit') ? 'crit' : undefined} />
      </div>
      <Section title="Şebekeler" note="Elektrik ve iletişim altyapısı OpenStreetMap'ten gerçektir. Su, kanalizasyon, doğalgaz ve fiber güzergâhları MASKİ, doğalgaz dağıtım şirketi ve operatörlerin GIS verisi gelene kadar yol sınıfına göre şematik çizilir.">
        <ul className="legend-list">{NETWORKS.map(([k, l, c, cls]) => (
          <li key={k}><label><input type="checkbox" checked={nets.includes(k)} onChange={e => setNets(e.target.checked ? [...nets, k] : nets.filter(x => x !== k))} />
            <i style={{ background: c, height: cls ? 3 : 10, borderRadius: cls ? 1 : '50%' }} />{l}</label></li>
        ))}</ul>
      </Section>
      <Section title="Kazı izinleri ve çakışma kontrolü (AYKOME)" note="Kural: aynı yolda asfalt yenilemeden sonraki 120 gün içinde kazı kritik çakışmadır; tarihleri örtüşen kazılar ortak kanal fırsatıdır. Kaynak: AYKOME izin sistemi (temsili kayıtlar).">
        <ul className="incidents">{(ay?.conflicts ?? []).map((c: Any, i: number) => (
          <li key={i}><Pill level={c.level}>{c.level === 'crit' ? 'Kritik çakışma' : 'Ortak kanal fırsatı'}</Pill><small>{c.text}</small></li>
        ))}{ay && !ay.conflicts.length && <li>Çakışma yok.</li>}</ul>
        <table className="tbl" style={{ marginTop: 8 }}><thead><tr><th>İzin</th><th>Kurum</th><th>Cadde</th><th>Tarih</th></tr></thead><tbody>
          {permits.map((w: Any) => <tr key={w.id} onClick={() => focus([w.lon, w.lat])}><td>{w.id}<small>{w.work}</small></td><td>{w.owner_org}</td><td>{w.road_name}</td>
            <td>{fmt(w.starts_on)}–{fmt(w.ends_on)}</td></tr>)}
        </tbody></table>
      </Section>
      <Section title="Veri nereden gelir">
        <ul className="incidents">
          <li><b>Elektrik</b><small>OSM enerji hatları, direkler, trafo merkezleri; üretimde Fırat EDAŞ şebeke GIS ve arıza (OMS) verisi.</small></li>
          <li><b>İçme suyu ve kanalizasyon</b><small>MASKİ şebeke GIS (boru çapı, malzeme, yaş) ve SCADA; EPANET hidrolik modeli bu veriyle kurulur.</small></li>
          <li><b>Doğalgaz</b><small>Dağıtım şirketinin hat ve istasyon verisi, kazı öncesi zorunlu sorgu.</small></li>
          <li><b>İnternet / fiber</b><small>Operatörlerin kanal ve kabin verisi (Türk Telekom, belediye fiber).</small></li>
        </ul>
      </Section>
    </>
  )
}
const fmt = (d: string) => (d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : '')
