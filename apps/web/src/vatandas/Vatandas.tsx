// Malatya Belediyem: vatandaş süper uygulaması. Talep aç ve takip et, sonucu puanla, e-belediye başvurusu,
// randevu, mahalle karnesi, uyarılar ve yakındaki toplanma alanı / durak / kurumlar tek uygulamada.
import { useCallback, useEffect, useRef, useState } from 'react'
import { bcp47, tz, city } from '../i18n'

type Any = any // eslint-disable-line @typescript-eslint/no-explicit-any
const q = new URLSearchParams(location.search)
const EMBED = q.get('embed') === '1'
const TK = 'vatandas.token'

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const t = localStorage.getItem(TK)
  const r = await fetch(`/api/v1/citizen${path}`, { method, headers: { 'Content-Type': 'application/json', ...(t ? { 'X-Citizen-Token': t } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) })
  const d = await r.json().catch(() => ({}))
  if (r.status === 401 && t && path !== '/verify') { localStorage.removeItem(TK); location.reload() }
  if (!r.ok) throw new Error(d.detail ?? `HTTP ${r.status}`)
  return d as T
}

const fmt = (iso: string, o: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) =>
  new Date(iso).toLocaleString(bcp47(), { timeZone: tz(), ...o })
const lv = (s: number | null) => (s == null ? '' : s >= 75 ? '' : s >= 55 ? 'warn' : 'crit')
const CAT_ICON: Record<string, string> = { su_ariza: '💧', kanalizasyon: '🕳', yol_kaldirim: '🚧', temizlik: '🗑', aydinlatma: '💡', gurultu: '🔊', zabita: '🛑', park: '🌳', ulasim: '🚌', diger: '📝' }
const POI_TR: Record<string, string> = { saglik: 'Sağlık', emniyet: 'Emniyet', belediye: 'Belediye', okul: 'Okul', park: 'Park', ibadet: 'İbadethane' }

async function shrink(file: Blob): Promise<string> {
  const img = await createImageBitmap(file)
  const k = Math.min(1, 1280 / Math.max(img.width, img.height))
  const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k)
  c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
  return c.toDataURL('image/jpeg', 0.75)
}
function where(fallback?: { lon: number; lat: number } | null): Promise<{ lon: number; lat: number } | null> {
  if (EMBED && fallback) return Promise.resolve({ lon: fallback.lon + (Math.random() - .5) * 0.003, lat: fallback.lat + (Math.random() - .5) * 0.002 })
  return new Promise(res => {
    if (!navigator.geolocation) return res(fallback ?? null)
    navigator.geolocation.getCurrentPosition(p => res({ lon: p.coords.longitude, lat: p.coords.latitude }), () => res(fallback ?? null), { timeout: 8000, maximumAge: 60000 })
  })
}

export default function Vatandas() {
  const [token, setToken] = useState(localStorage.getItem(TK))
  const [tab, setTab] = useState<'home' | 'new' | 'mine' | 'services' | 'near'>('home')
  const [msg, setMsg] = useState<string | null>(null)
  const toast = (m: string) => { setMsg(m); setTimeout(() => setMsg(null), 3500) }
  if (!token) return <Login onIn={t => { localStorage.setItem(TK, t); setToken(t) }} />
  return (
    <div className="saha vt">
      {tab === 'home' && <Home go={setTab} toast={toast} />}
      {tab === 'new' && <NewRequest toast={toast} done={() => setTab('mine')} />}
      {tab === 'mine' && <Mine toast={toast} />}
      {tab === 'services' && <Services toast={toast} />}
      {tab === 'near' && <Near />}
      <nav className="vt-nav"><div>
        {([['home', '🏠', 'Ana sayfa'], ['new', '➕', 'Bildir'], ['mine', '📋', 'Taleplerim'], ['services', '🏛', 'Hizmetler'], ['near', '📍', 'Yakınımda']] as const).map(([k, i, l]) =>
          <button key={k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}><span>{i}</span>{l}</button>)}
      </div></nav>
      {msg && <div className="saha-toast">{msg}</div>}
    </div>
  )
}

function Login({ onIn }: { onIn: (t: string) => void }) {
  const [phone, setPhone] = useState(EMBED ? '555 000 00 01' : '')
  const [code, setCode] = useState('')
  const [sent, setSent] = useState<Any>(null)
  const [consent, setConsent] = useState(EMBED)
  const [err, setErr] = useState<string | null>(null)
  const send = async () => {
    setErr(null)
    try { const r = await call<Any>('POST', '/otp', { phone }); setSent(r); if (r.dev_code && EMBED) setCode(r.dev_code) } catch (e) { setErr((e as Error).message) }
  }
  const verify = async () => {
    setErr(null)
    try { const r = await call<Any>('POST', '/verify', { phone, code, consent }); onIn(r.token) } catch (e) { setErr((e as Error).message) }
  }
  return (
    <div className="saha">
      <header className="saha-top"><div><b>{city()?.brand?.name ?? 'Malatya Belediyem'}</b><small>Büyükşehir, Battalgazi ve Yeşilyurt tek uygulamada</small></div></header>
      <div className="saha-card">
        <b>Giriş</b>
        <input className="saha-in" inputMode="tel" placeholder="Cep telefonu (5XX XXX XX XX)" value={phone} onChange={e => setPhone(e.target.value)} />
        {!sent ? <button className="saha-btn" onClick={send}>Kod gönder</button> : <>
          <input className="saha-in" inputMode="numeric" maxLength={6} placeholder="6 haneli kod" value={code} onChange={e => setCode(e.target.value)} />
          {sent.dev_code && <small>Deneme kipi: kod {sent.dev_code} (üretimde SMS ile gelir)</small>}
          <label className="saha-chk"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} /> KVKK aydınlatma metnini okudum. Telefon numaram saklanmaz, yalnız özeti tutulur.</label>
          <button className="saha-btn" disabled={code.length !== 6} onClick={verify}>Giriş yap</button>
        </>}
        {err && <small style={{ color: 'var(--critical)' }}>{err}</small>}
        <small>Üretimde e-Devlet Kapısı ile de giriş yapılabilir.</small>
      </div>
    </div>
  )
}

function Home({ go, toast }: { go: (t: Any) => void; toast: (m: string) => void }) {
  const [h, setH] = useState<Any>(null)
  const [nbs, setNbs] = useState<Any[]>([])
  const load = useCallback(() => call<Any>('GET', '/home').then(setH).catch(() => null), [])
  useEffect(() => { load() }, [load])
  useEffect(() => { if (h && !h.me.neighborhood_id) call<Any[]>('GET', '/neighborhoods').then(setNbs) }, [h])
  if (!h) return <p className="saha-note">Yükleniyor…</p>
  if (!h.me.neighborhood_id) return (
    <div className="saha-card"><b>Mahallenizi seçin</b><small>Uyarılar, mahalle karnesi ve ilçe hizmetleri mahallenize göre gelir.</small>
      <select className="saha-in" defaultValue="" onChange={e => call('PATCH', '/me', { neighborhood_id: e.target.value }).then(() => { toast('Mahalleniz kaydedildi'); load() })}>
        <option value="" disabled>Mahalle…</option>{nbs.map(n => <option key={n.id} value={n.id}>{n.name} ({n.district.replace(' Belediyesi', '')})</option>)}
      </select></div>
  )
  const m = h.mahallem
  return (<>
    <header className="saha-top"><div><b>Merhaba{h.me.full_name ? `, ${h.me.full_name.split(' ')[0]}` : ''}</b><small>{h.me.neighborhood} Mahallesi</small></div>
      <button className="lnk" onClick={() => call('POST', '/logout').finally(() => { localStorage.removeItem(TK); location.reload() })}>Çıkış</button></header>
    {h.alerts.map((a: Any) => <div key={a.id} className="saha-card vt-alert" style={{ marginBottom: 8 }}><b>⚠ {a.headline}</b><small>{fmt(a.created_at)}</small><p>{a.body}</p></div>)}
    {m && <div className="vt-hero">
      <div className={`vt-score ${lv(m.score)}`}>{m.score ?? '—'}</div>
      <div><b>Mahalle karnesi</b><small>{m.score != null ? `${m.of} mahalle içinde ${m.rank}. sırada · şehir ortalaması ${m.city}` : 'Puan için yeterli kayıt yok'}</small>
        {m.score != null && <small>Son 30 günde {m.n} talep · %{m.sla_pct}'i hedef sürede çözüldü · memnuniyet {m.rating ?? '—'}/5{m.trend ? ` · ${m.trend > 0 ? '▲' : '▼'} ${Math.abs(m.trend)}` : ''}</small>}</div>
    </div>}
    <div className="vt-grid">
      <button className="vt-tile" onClick={() => go('new')}><span>📸</span><b>Sorun bildir</b><small>Fotoğraf ve konumla, 1 dakikada</small></button>
      <button className="vt-tile" onClick={() => go('mine')}><span>📋</span><b>Taleplerim</b><small>{h.open_requests} açık{h.to_rate ? ` · ${h.to_rate} puan bekliyor` : ''}</small></button>
      <button className="vt-tile" onClick={() => go('services')}><span>📅</span><b>Randevu</b><small>{h.next_appointment ? `${h.next_appointment.name}, ${fmt(h.next_appointment.slot_at)}` : 'Nikâh, imar, halk günü'}</small></button>
      <button className="vt-tile" onClick={() => go('near')}><span>🧭</span><b>Toplanma alanım</b><small>Deprem için en yakın alan, durak, kurum</small></button>
    </div>
    {h.works.length > 0 && <><h4 className="saha-h">Mahallemdeki çalışmalar</h4>{h.works.map((w: Any, i: number) => <div key={i} className="saha-q"><div><b>{w.work}</b><small>{w.road_name} · {w.owner_org} · {w.m} m</small></div></div>)}</>}
    <p className="saha-note" style={{ marginTop: 14 }}>Acil durumda: 112 · Su arızası: ALO 185 · Belediye: ALO 153</p>
  </>)
}

function NewRequest({ toast, done }: { toast: (m: string) => void; done: () => void }) {
  const [cats, setCats] = useState<Any[]>([])
  const [cat, setCat] = useState('')
  const [desc, setDesc] = useState('')
  const [photo, setPhoto] = useState<string | null>(null)
  const [loc, setLoc] = useState<{ lon: number; lat: number } | null>(null)
  const [me, setMe] = useState<Any>(null)
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  useEffect(() => { call<Any[]>('GET', '/categories').then(setCats); call<Any>('GET', '/me').then(m => { setMe(m); where(m.lon ? m : null).then(setLoc) }) }, [])
  const demoPhoto = () => {
    const c = document.createElement('canvas'); c.width = 800; c.height = 600; const g = c.getContext('2d')!
    g.fillStyle = '#4b5563'; g.fillRect(0, 0, 800, 600); g.fillStyle = '#1f2937'; g.fillRect(0, 380, 800, 220)
    g.fillStyle = '#fbbf24'; g.fillRect(380, 120, 30, 260); g.fillStyle = 'rgba(0,0,0,.5)'; g.fillRect(0, 540, 800, 60)
    g.fillStyle = '#fff'; g.font = '24px sans-serif'; g.fillText(`${new Date().toLocaleString(bcp47())} · demo fotoğraf`, 20, 580)
    setPhoto(c.toDataURL('image/jpeg', 0.7))
  }
  const send = async () => {
    if (!cat) { toast('Konu seçin'); return }
    if (desc.trim().length < 5) { toast('Sorunu kısaca yazın'); return }
    setBusy(true)
    try {
      const r = await call<Any>('POST', '/requests', { category: cat, description: desc.trim(), photo: photo ?? undefined, ...(loc ?? {}) })
      toast(`${r.id} numaralı talebiniz alındı. Hedef çözüm süresi ${r.sla_h} saat.`); done()
    } catch (e) { toast((e as Error).message) } finally { setBusy(false) }
  }
  return (<>
    <header className="saha-top"><div><b>Sorun bildir</b><small>Talebiniz doğru belediyeye ve birime kendiliğinden gider</small></div></header>
    <div className="vt-grid" style={{ gridTemplateColumns: 'repeat(3, 1fr)', marginTop: 0 }}>
      {cats.map(c => <button key={c.code} className="vt-tile" style={cat === c.code ? { borderColor: 'var(--accent)', background: 'rgba(51,140,237,.15)' } : undefined} onClick={() => setCat(c.code)}><span>{CAT_ICON[c.code] ?? '📝'}</span><small style={{ color: 'var(--ink)' }}>{c.name}</small></button>)}
    </div>
    <div className="saha-card" style={{ marginTop: 10 }}>
      <textarea className="saha-in" rows={3} placeholder="Ne oldu? Nerede? (ör. 12. sokak başındaki lamba yanmıyor)" value={desc} onChange={e => setDesc(e.target.value)} />
      {photo && <img className="saha-prev" src={photo} alt="Eklenen fotoğraf" />}
      <button className="saha-btn ghost" onClick={() => (EMBED ? demoPhoto() : fileRef.current?.click())}>📷 {photo ? 'Fotoğrafı değiştir' : 'Fotoğraf ekle (isteğe bağlı)'}</button>
      <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden onChange={async e => { const f = e.target.files?.[0]; if (f) setPhoto(await shrink(f)); e.target.value = '' }} />
      <small>{loc ? `📍 Konum alındı${me?.neighborhood ? ` (${me.neighborhood} yakını)` : ''}` : '📍 Konum alınamadı: mahallenizin merkezi kullanılacak'}</small>
      <button className="saha-btn" disabled={busy} onClick={send}>Gönder</button>
    </div>
  </>)
}

const FLOW = ['received', 'assigned', 'in_progress', 'resolved']
const FLOW_TR = ['Alındı', 'Ekip atandı', 'Çalışılıyor', 'Çözüldü']

function Mine({ toast }: { toast: (m: string) => void }) {
  const [L, setL] = useState<Any[] | null>(null)
  const [apps, setApps] = useState<Any[]>([])
  const [appts, setAppts] = useState<Any[]>([])
  const [rate, setRate] = useState<Record<string, number>>({})
  const [note, setNote] = useState('')
  const load = useCallback(() => {
    call<Any[]>('GET', '/requests').then(setL); call<Any[]>('GET', '/applications').then(setApps); call<Any[]>('GET', '/appointments').then(setAppts)
  }, [])
  useEffect(() => { load(); const i = setInterval(load, 20000); return () => clearInterval(i) }, [load])
  const sendRate = async (id: string) => {
    try { await call('POST', `/requests/${id}/rate`, { rating: rate[id], comment: note || undefined }); toast(rate[id] <= 2 ? 'Teşekkürler. Talebiniz amire iletildi.' : 'Teşekkürler, puanınız mahalle karnesine yansır.'); setNote(''); load() } catch (e) { toast((e as Error).message) }
  }
  if (!L) return <p className="saha-note">Yükleniyor…</p>
  return (<>
    <header className="saha-top"><div><b>Taleplerim</b><small>{L.length} talep · {apps.length} başvuru · {appts.filter(a => a.status === 'booked').length} randevu</small></div></header>
    {L.length === 0 && <p className="saha-note">Henüz talebiniz yok.</p>}
    {L.map(k => {
      const at = FLOW.indexOf(k.status)
      return <div key={k.id} className="saha-card" style={{ marginBottom: 8 }}>
        <div className="saha-row"><b>{CAT_ICON[k.category] ?? '📝'} {k.category_tr}</b><small>{k.id}</small></div>
        <small>{fmt(k.created_at)} · {k.neighborhood ?? ''}</small>
        <p>{k.description}</p>
        <ol className="vt-tl">{FLOW_TR.map((s, i) => <li key={s} className={i <= at ? 'done' : ''}>{s}</li>)}</ol>
        {k.status === 'resolved' && <small>✔ {k.resolution_note ?? 'Çözüldü'}{k.verify_status === 'confirmed' ? ' · mahalle görevlisi yerinde teyit etti' : ''}</small>}
        {k.status === 'resolved' && !k.citizen_rating && <>
          <small>Sonuçtan memnun musunuz?</small>
          <div className="vt-stars">{[1, 2, 3, 4, 5].map(n => <button key={n} aria-label={`${n} yıldız`} className={n <= (rate[k.id] ?? 0) ? 'on' : ''} onClick={() => setRate({ ...rate, [k.id]: n })}>★</button>)}</div>
          {rate[k.id] && <><input className="saha-in" placeholder="Yorum (isteğe bağlı)" value={note} onChange={e => setNote(e.target.value)} /><button className="saha-btn" onClick={() => sendRate(k.id)}>Puanı gönder</button></>}
        </>}
        {k.citizen_rating && <small>Puanınız: {'★'.repeat(k.citizen_rating)}</small>}
      </div>
    })}
    {apps.length > 0 && <><h4 className="saha-h">Başvurularım</h4>{apps.map(a => <div key={a.id} className="saha-q"><div><b>{a.service}</b><small>{a.id} · {fmt(a.created_at, { day: 'numeric', month: 'short' })}{a.note ? ` · ${a.note}` : ''}</small></div><span className={`saha-tag ${a.status === 'rejected' ? 'bad' : ''}`}>{a.status_tr}</span></div>)}</>}
    {appts.length > 0 && <><h4 className="saha-h">Randevularım</h4>{appts.map(a => <div key={a.id} className="saha-q"><div><b>{a.service}</b><small>{fmt(a.slot_at, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}</small></div>
      {a.status === 'booked' && new Date(a.slot_at) > new Date() ? <button className="saha-mini" onClick={() => call('POST', `/appointments/${a.id}/cancel`).then(() => { toast('Randevu iptal edildi'); load() })}>İptal</button> : <span className="saha-tag">{a.status === 'cancelled' ? 'İptal' : 'Geçti'}</span>}</div>)}</>}
  </>)
}

function Services({ toast }: { toast: (m: string) => void }) {
  const [L, setL] = useState<Any[]>([])
  const [sel, setSel] = useState<Any>(null)
  const [form, setForm] = useState<Record<string, string>>({})
  const [day, setDay] = useState<string>('')
  const [slots, setSlots] = useState<Any>(null)
  const [slot, setSlot] = useState<string | null>(null)
  useEffect(() => { call<Any[]>('GET', '/services').then(setL) }, [])
  const days = Array.from({ length: 14 }, (_, i) => { const d = new Date(Date.now() + (i + 1) * 864e5); return d }).filter(d => d.getDay() % 6 !== 0).slice(0, 8)
  useEffect(() => { setSlot(null); if (sel?.kind === 'appointment' && day) call<Any>('GET', `/appointments/slots?service=${sel.code}&day=${day}`).then(setSlots).catch(e => toast(e.message)) }, [sel, day]) // eslint-disable-line react-hooks/exhaustive-deps
  const open = (s: Any) => { setSel(s); setForm({}); setSlots(null); setDay(days[0].toLocaleDateString('sv-SE')) }
  const apply = async () => {
    try { const r = await call<Any>('POST', '/applications', { service_code: sel.code, payload: form }); toast(`${r.id} numaralı başvurunuz alındı. En geç ${r.sla_days} iş günü içinde sonuçlanır.`); setSel(null) } catch (e) { toast((e as Error).message) }
  }
  const book = async () => {
    try { const r = await call<Any>('POST', '/appointments', { service_code: sel.code, slot_at: slot }); toast(`Randevunuz alındı: ${fmt(r.slot_at, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}`); setSel(null) } catch (e) { toast((e as Error).message) }
  }
  if (sel) return (<>
    <header className="saha-top"><div><b>{sel.name}</b><small>{sel.unit}</small></div><button className="lnk" onClick={() => setSel(null)}>Geri</button></header>
    <div className="saha-card">
      <p>{sel.description}</p>
      {sel.kind === 'application' && <>
        {sel.fields.map((f: Any) => <input key={f.k} className="saha-in" placeholder={f.l} value={form[f.k] ?? ''} onChange={e => setForm({ ...form, [f.k]: e.target.value })} />)}
        <small>Hedef sonuç süresi: {sel.sla_days === 0 ? 'aynı gün' : `${sel.sla_days} iş günü`}</small>
        <button className="saha-btn" onClick={apply}>Başvur</button>
      </>}
      {sel.kind === 'appointment' && <>
        <div className="vt-days">{days.map(d => { const k = d.toLocaleDateString('sv-SE'); return <button key={k} className={day === k ? 'on' : ''} onClick={() => setDay(k)}>{d.toLocaleDateString(bcp47(), { weekday: 'short', day: 'numeric', month: 'short' })}</button> })}</div>
        {slots && <div className="vt-slots">{slots.slots.map((s: Any) => <button key={s.slot_at} disabled={!s.free} className={slot === s.slot_at ? 'on' : ''} onClick={() => setSlot(s.slot_at)}>{s.slot_at.slice(11, 16)}</button>)}</div>}
        <button className="saha-btn" disabled={!slot} onClick={book}>Randevu al</button>
      </>}
      {sel.kind === 'info' && <small>Bu bilgi e-Belediye sistemine bağlanınca burada görünecek.</small>}
    </div>
  </>)
  const group = (k: string) => L.filter(s => s.kind === k)
  return (<>
    <header className="saha-top"><div><b>Hizmetler</b><small>e-Belediye başvuruları ve randevular</small></div></header>
    {([['appointment', 'Randevu'], ['application', 'Başvuru'], ['info', 'Bilgi']] as const).map(([k, t]) => <div key={k}>
      <h4 className="saha-h">{t}</h4>
      {group(k).map(s => <button key={s.code} className="saha-q" style={{ width: '100%', textAlign: 'left', color: 'var(--ink)', font: 'inherit', cursor: 'pointer' }} onClick={() => open(s)}>
        <div><b>{s.name}</b><small>{s.unit} · {s.scope === 'bb' ? 'Büyükşehir' : 'ilçe belediyesi'}</small></div><span>›</span></button>)}
    </div>)}
  </>)
}

function Near() {
  const [d, setD] = useState<Any>(null)
  useEffect(() => {
    call<Any>('GET', '/me').then(m => where(m.lon ? m : { lon: city()?.center[0] ?? 38.3095, lat: city()?.center[1] ?? 38.3552 })).then(l => l && call<Any>('GET', `/nearby?lon=${l.lon}&lat=${l.lat}`).then(setD))
  }, [])
  if (!d) return <p className="saha-note">Konum alınıyor…</p>
  const dir = (p: Any) => `https://www.google.com/maps/dir/?api=1&destination=${p.lat},${p.lon}&travelmode=walking`
  const dist = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toLocaleString(bcp47(), { maximumFractionDigits: 1 })} km`)
  return (<>
    <header className="saha-top"><div><b>Yakınımda</b><small>Deprem anında gideceğiniz yer ve günlük ihtiyaçlar</small></div></header>
    <div className="saha-card vt-alert" style={{ borderLeftColor: 'var(--good)' }}>
      <b>🧭 En yakın toplanma alanı</b>
      {d.assembly.map((a: Any) => <div key={a.name} className="vt-kv"><span>{a.name}</span><a href={dir(a)} target="_blank" rel="noreferrer">{dist(a.m)} · yol tarifi</a></div>)}
      <small>{d.note}</small>
    </div>
    <h4 className="saha-h">Duraklar</h4>
    {d.stops.map((s: Any, i: number) => <div key={i} className="saha-q"><div><b>{s.name}</b><small>{s.line_id} · {s.line}</small></div><span>{dist(s.m)}</span></div>)}
    <h4 className="saha-h">Kurumlar</h4>
    {d.poi.map((p: Any) => <div key={p.category} className="saha-q"><div><b>{p.name}</b><small>{POI_TR[p.category] ?? p.category}</small></div><a href={dir(p)} target="_blank" rel="noreferrer">{dist(p.m)}</a></div>)}
  </>)
}
