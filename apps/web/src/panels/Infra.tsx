// Altyapı haritası: elektrik, iletişim (gerçek, OSM); içme suyu, kanalizasyon, doğalgaz, fiber (şematik) ve
// AYKOME kazı izni çakışma kontrolü.
import type { Any } from '../api'
import { usePoll } from '../hooks'
import { n0 } from '../format'
import { NETWORKS, NTL_COLORS } from '../MapView'
import { Kpi, Pill, Section } from '../ui'

export default function Infra({ tenant, nets, setNets, infra, focus }: {
  tenant: string; nets: string[]; setNets: (n: string[]) => void; infra: Any; focus: (c: [number, number]) => void
}) {
  const ay = usePoll<Any>('/api/v1/city/aykome', tenant, 60000).data
  const ops = usePoll<Any>('/api/v1/city/ops', tenant, 60000).data
  const ntl = usePoll<Any>('/api/v1/ntl/summary', tenant, 600000).data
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
      <NightLights d={ntl} focus={focus} />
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
// NASA Black Marble: her gece ≈ 01:30'da uydunun ölçtüğü ışık, aynı mahallenin son 30 açık gecesiyle kıyaslanır.
function NightLights({ d, focus }: { d: Any; focus: (c: [number, number]) => void }) {
  const c = d?.counts ?? {}
  const order = ['olasi_kesinti', 'dusus', 'normal', 'bulutlu', 'karli', 'karanlik', 'veri_az']
  const total = order.reduce((a, k) => a + (c[k] ?? 0), 0)
  const note = 'Uydu her gece yaklaşık 01:30\'da ışığı ölçer (NASA Black Marble, 500 m). Bir mahallenin ışığı son 30 açık gecesinin ortancasının yarısının altına düşerse "olası kesinti", dörtte üçünün altına düşerse "düşüş" denir. Bulutlu gecelerde karar verilmez. Kesinti teyidi için Fırat EDAŞ arıza kaydına bakılmalıdır.'
  return (
    <Section title="Gece ışığı ve olası elektrik kesintisi" note={note}>
      {!d ? <p className="muted">Yükleniyor…</p> : !d.enabled && !d.nights ? (
        <p className="muted">NASA Earthdata jetonu eklenmemiş. <code>.env</code> dosyasına <code>EARTHDATA_TOKEN=…</code> satırını ekleyip sistemi yeniden başlatın.</p>
      ) : (
        <>
          <div className="kpis">
            <Kpi label="Olası kesinti" value={n0(c.olasi_kesinti ?? 0)} sub={d.affected_pop ? `≈ ${n0(d.affected_pop)} kişi` : 'mahalle'} level={c.olasi_kesinti ? 'crit' : undefined} />
            <Kpi label="Işıkta düşüş" value={n0(c.dusus ?? 0)} sub="mahalle" level={c.dusus ? 'warn' : undefined} />
            <Kpi label="Son gece" value={d.night ? fmt(d.night) : '—'} sub={`${n0(d.nights)} gece arşivde`} />
          </div>
          {total > 0 && <div className="stackbar" role="img" aria-label="Mahallelerin durumu">{order.filter(k => c[k]).map(k => (
            <span key={k} title={`${d.labels?.[k]}: ${c[k]}`} style={{ flex: c[k], background: NTL_COLORS[k] }} />))}</div>}
          {total > 0 && <ul className="legend-list">{order.filter(k => c[k]).map(k => (
            <li key={k}><i style={{ background: NTL_COLORS[k] }} />{d.labels?.[k]} <b>{c[k]}</b></li>))}</ul>}
          {d.sources && <table className="tbl" style={{ marginTop: 6 }}><thead><tr><th>Kaynak</th><th>Dosya</th><th>Son gece</th></tr></thead><tbody>
            {(['nrt', 'archive'] as const).map(k => { const src = d.sources[k]; const link = src.error?.match(/https:\/\/\S+?(?=\)|$)/)?.[0]
              return <tr key={k}><td>{src.label}{src.error && <small style={{ color: 'var(--critical, #ec4647)' }}>{src.error.replace(/\s*\(https:\/\/\S+\)/, '')}{link && <> · <a href={link} target="_blank" rel="noreferrer">lisansı onayla</a></>}</small>}</td>
                <td>{n0(src.ok)}</td><td>{src.last_night ? fmtD(src.last_night) : '—'}</td></tr> })}
          </tbody></table>}
          {d.nights > 0 && !d.nrt_ok && <p className="muted"><b>Bugünkü kesintiyi göremiyoruz:</b> arşiv verisi haftalar sonra yayımlanıyor ve yalnız karşılaştırma tabanını kuruyor. Kesinti tespiti için hızlı (NRT) dosyalar gerekli.</p>}
          {d.nrt_ok && d.stale_days > 2 && <p className="muted">Son ölçüm {d.stale_days} gün önce; bulutlu geceler ya da gecikme olabilir.</p>}
          {d.enabled && !d.nights && !d.last_error && <p className="muted">İlk dosyalar indiriliyor; karşılaştırma için en az 5 açık gece gerekir.</p>}
          {d.flagged?.length > 0 && <table className="tbl" style={{ marginTop: 8 }}><thead><tr><th>Mahalle</th><th>Durum</th><th>Normale göre</th><th>Açık gök</th></tr></thead><tbody>
            {d.flagged.map((f: Any) => <tr key={f.id} onClick={() => focus([f.lon, f.lat])}>
              <td>{f.name}</td><td><i className="dot" style={{ background: NTL_COLORS[f.status] }} /> {f.label}</td>
              <td>%{Math.round(f.ratio * 100)}<small>{f.radiance?.toFixed(1)} / {f.baseline?.toFixed(1)} nW</small></td><td>%{Math.round(f.valid_frac * 100)}</td></tr>)}
          </tbody></table>}
        </>
      )}
    </Section>
  )
}
const fmtD = (d: string) => `${d.slice(8, 10)}.${d.slice(5, 7)}.${d.slice(2, 4)}`
const fmt = (d: string) => (d ? `${d.slice(8, 10)}.${d.slice(5, 7)}` : '')
