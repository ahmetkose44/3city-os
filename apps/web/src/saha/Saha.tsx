import { authMode, logout, token } from '../auth'
import { bcp47, metro } from '../i18n'
// 3City Saha: ekip telefonu uygulaması. İşler telefona düşer; "yola çıktım", "vardım", fotoğraf ve "çözüldü".
// Çevrimdışı: her eylem telefonda kuyruğa yazılır (benzersiz kimlik ve gerçek zamanıyla), bağlantı gelince sırayla
// gönderilir; sunucu aynı eylemi iki kez işlemez. İş listesi son hâliyle telefonda saklanır.
import { useCallback, useEffect, useRef, useState } from 'react'

type Any = any // eslint-disable-line @typescript-eslint/no-explicit-any
type Team = { id: string; name: string; unit: string; tenant_id: string }
type Act = { id: string; cid: string; action: string; client_ts: string; lon?: number; lat?: number; photo?: string; note?: string; path?: string; body?: Any }

const q = new URLSearchParams(location.search)
const EMBED = q.get('embed') === '1'          // panodaki telefon çerçevesi (demo)
const LS = (k: string) => `saha.${k}`
const load = <T,>(k: string, d: T): T => { try { return JSON.parse(localStorage.getItem(LS(k)) ?? 'null') ?? d } catch { return d } }
const save = (k: string, v: unknown) => localStorage.setItem(LS(k), JSON.stringify(v))
const uid = () => (crypto.randomUUID ? crypto.randomUUID() : 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
  const r = (Math.random() * 16) | 0; return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
}))
const CAT: Record<string, string> = { su_ariza: 'Su arızası', kanalizasyon: 'Kanalizasyon', yol_kaldirim: 'Yol / kaldırım', temizlik: 'Çöp / temizlik', aydinlatma: 'Sokak aydınlatma', gurultu: 'Gürültü', zabita: 'Zabıta', park: 'Park / bahçe', ulasim: 'Toplu ulaşım', diger: 'Diğer', sosyal_ziyaret: 'Sosyal hizmet ziyareti', hava_kirliligi: 'Hava kirliliği denetimi' }

async function call<T>(team: Team, method: string, path: string, body?: unknown): Promise<T> {
  // oidc kipinde ekip kimliği jetondan gelir (Keycloak kullanıcı adı = ekip kodu); geliştirme kipinde başlıkla
  const who: Record<string, string> = authMode() === 'oidc' ? { Authorization: `Bearer ${await token()}` } : { 'X-User': team.id }
  const r = await fetch(path, { method, headers: { 'Content-Type': 'application/json', 'X-Tenant': team.tenant_id, 'X-Role': 'ekip', ...who }, body: body === undefined ? undefined : JSON.stringify(body) })
  const d = await r.json().catch(() => ({}))
  if (!r.ok) { const e = new Error(d.detail ?? `HTTP ${r.status}`) as Error & { status: number }; e.status = r.status; throw e }
  return d as T
}

function here(job: Any, demoLoc: boolean): Promise<{ lon: number; lat: number } | null> {
  if (demoLoc && job.lon) return Promise.resolve({ lon: job.lon + (Math.random() - 0.5) * 0.0008, lat: job.lat + (Math.random() - 0.5) * 0.0006 })
  return new Promise(res => {
    if (!navigator.geolocation) return res(null)
    navigator.geolocation.getCurrentPosition(p => res({ lon: p.coords.longitude, lat: p.coords.latitude }), () => res(null), { enableHighAccuracy: true, timeout: 8000, maximumAge: 30000 })
  })
}

async function shrink(file: Blob): Promise<string> {
  const img = await createImageBitmap(file)
  const k = Math.min(1, 1280 / Math.max(img.width, img.height))
  const c = document.createElement('canvas'); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k)
  c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
  return c.toDataURL('image/jpeg', 0.75)
}

function demoPhoto(job: Any, loc: { lon: number; lat: number }): string {
  const c = document.createElement('canvas'); c.width = 960; c.height = 720
  const g = c.getContext('2d')!
  const gr = g.createLinearGradient(0, 0, 0, 720); gr.addColorStop(0, '#5b7da8'); gr.addColorStop(1, '#2b3440'); g.fillStyle = gr; g.fillRect(0, 0, 960, 720)
  g.fillStyle = '#3c4a5c'; g.beginPath(); g.moveTo(0, 720); g.lineTo(320, 380); g.lineTo(520, 560); g.lineTo(700, 430); g.lineTo(960, 720); g.fill()
  g.fillStyle = 'rgba(0,0,0,.55)'; g.fillRect(0, 610, 960, 110); g.fillStyle = '#fff'; g.font = '28px sans-serif'
  g.fillText(`${job.id} · ${CAT[job.category] ?? job.category}`, 24, 652)
  g.fillText(`${new Date().toLocaleString(bcp47())} · ${loc.lat.toFixed(5)}, ${loc.lon.toFixed(5)}`, 24, 694)
  return c.toDataURL('image/jpeg', 0.75)
}

export default function Saha() {
  const [team, setTeam] = useState<Team | null>(() => (q.get('team') ? null : load<Team | null>('team', null)))
  const [teams, setTeams] = useState<Team[]>([])
  const [data, setData] = useState<Any>(null)
  const [outbox, setOutbox] = useState<Act[]>([])
  const tk = (k: string) => `${team?.id}.${k}`   // her ekibin işleri ve kuyruğu ayrı saklanır
  const [online, setOnline] = useState(navigator.onLine)
  const [forceOffline, setForceOffline] = useState(false)
  const [demoLoc, setDemoLoc] = useState(EMBED)
  const [msg, setMsg] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const flushing = useRef(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const net = online && !forceOffline
  const toast = (m: string) => { setMsg(m); setTimeout(() => setMsg(null), 3500) }

  // ekip listesi (giriş) ve sorgu parametresiyle gelen ekip
  useEffect(() => {
    if (authMode() === 'oidc') {
      // Hesap tek bir ekibe bağlıdır: seçim ekranı yok, ekip bilgisi sunucudan
      token().then(tk => fetch('/api/v1/field/jobs', { headers: { 'X-Role': 'ekip', Authorization: `Bearer ${tk}` } }))
        .then(r => (r.ok ? r.json() : Promise.reject(r))).then(d => setTeam({ id: d.team.id, name: d.team.name, unit: d.team.unit, tenant_id: d.team.tenant_id }))
        .catch(() => { const t = load<Team | null>('team', null); if (t) setTeam(t) })  // çevrimdışı: son ekip
      return
    }
    const h = { 'X-Tenant': metro(), 'X-Role': 'kom' }
    Promise.all(['/api/v1/complaints/teams', '/api/v1/grid/officers'].map(u => fetch(u, { headers: h }).then(r => r.json()).catch(() => ({ features: [] })))).then(([a, b]) => {
      const L: Team[] = [...a.features, ...b.features.map((f: Any) => ({ ...f, properties: { ...f.properties, unit: 'grid' } }))].map((f: Any) => f.properties)
      setTeams(L)
      const want = q.get('team')
      if (want) { const t = L.find(x => x.id === want); if (t) setTeam(t) }
    }).catch(() => null)
  }, [])
  useEffect(() => { if (team && !q.get('team')) save('team', team) }, [team])
  useEffect(() => { if (team) { setData(load(tk('data'), null)); setOutbox(load(tk('outbox'), [])) } }, [team]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const on = () => setOnline(true), off = () => setOnline(false)
    addEventListener('online', on); addEventListener('offline', off)
    return () => { removeEventListener('online', on); removeEventListener('offline', off) }
  }, [])

  const refresh = useCallback(async () => {
    if (!team || !net) return
    try { const d = await call<Any>(team, 'GET', (team.unit === 'grid' || team.unit === 'muhtar') ? '/api/v1/field/grid' : '/api/v1/field/jobs'); setData(d); save(tk('data'), d) } catch { /* çevrimdışı: son kopya */ }
  }, [team, net])

  const flush = useCallback(async () => {
    if (!team || !net || flushing.current) return
    flushing.current = true
    try {
      let box: Act[] = load(tk('outbox'), [])
      while (box.length) {
        const a = box[0]
        try {
          if (a.path) await call(team, 'POST', a.path, { ...a.body, client_action_id: a.id, client_ts: a.client_ts })  // grid görevlisi eylemleri
          else await call(team, 'POST', `/api/v1/field/jobs/${a.cid}/action`, { client_action_id: a.id, action: a.action, client_ts: a.client_ts, lon: a.lon, lat: a.lat, photo: a.photo, note: a.note })
        } catch (e) {
          const st = (e as { status?: number }).status
          if (!st) break                                   // ağ hatası: sonra tekrar
          toast(`Gönderilemedi: ${(e as Error).message}`)   // sunucu reddetti: kuyruktan çıkar
        }
        box = box.slice(1); save(tk('outbox'), box); setOutbox(box)
      }
    } finally { flushing.current = false }
    refresh()
  }, [team, net, refresh])

  useEffect(() => { refresh(); const t = setInterval(() => { flush(); refresh() }, 15000); return () => clearInterval(t) }, [refresh, flush])
  useEffect(() => { if (net && outbox.length) flush() }, [net]) // eslint-disable-line react-hooks/exhaustive-deps

  const enqueue = (a: Omit<Act, 'id' | 'client_ts'>, patch: (j: Any) => void) => {
    const act: Act = { ...a, id: uid(), client_ts: new Date().toISOString() }
    const box = [...load<Act[]>(tk('outbox'), []), act]; save(tk('outbox'), box); setOutbox(box)
    // iyimser güncelleme: ekran hemen değişir, sunucu sonra onaylar
    setData((d: Any) => {
      if (!d) return d
      const n = structuredClone(d)
      let j = n.jobs.find((x: Any) => x.id === a.cid)
      if (!j && a.action === 'accept') { j = n.queue.find((x: Any) => x.id === a.cid); n.queue = n.queue.filter((x: Any) => x.id !== a.cid); if (j) n.jobs.unshift(j) }
      if (j) patch(j)
      if (a.action === 'close') { n.jobs = n.jobs.filter((x: Any) => x.id !== a.cid); n.done_24h++ }
      save(tk('data'), n); return n
    })
    if (net) setTimeout(flush, 50); else toast('Çevrimdışı: eylem telefonda saklandı, bağlantı gelince gönderilecek')
  }

  const act = async (job: Any, action: string) => {
    if (action === 'close' && !job.photos) { toast('Kapatmak için konumlu ve saatli en az bir fotoğraf gerekir'); return }
    const loc = action === 'arrived' ? await here(job, demoLoc) : null
    enqueue({ cid: job.id, action, ...(loc ?? {}) }, j => {
      if (action === 'accept') j.status = 'assigned'
      if (action === 'en_route') j.en_route_at = new Date().toISOString()
      if (action === 'arrived') { j.status = 'in_progress'; j.arrived_at = new Date().toISOString() }
    })
    if (!net) return   // çevrimdışı uyarısı enqueue içinde verildi
    toast(action === 'en_route' ? 'Vatandaşa bildirim: ekibiniz yola çıktı' : action === 'arrived' ? 'Varış konumla kaydedildi' : action === 'close' ? 'İş kapandı, vatandaşa bildirildi' : 'İş üstlenildi')
  }

  const addPhoto = async (job: Any, file?: Blob) => {
    setBusy(true)
    try {
      const loc = await here(job, demoLoc)
      if (!loc) { toast('Konum alınamadı: fotoğraf konumsuz kabul edilmez. Konum iznini açın.'); return }
      const photo = file ? await shrink(file) : demoPhoto(job, loc)
      enqueue({ cid: job.id, action: 'photo', photo, ...loc }, j => { j.photos = (j.photos ?? 0) + 1 })
      if (net) toast('Fotoğraf konum ve saatle eklendi')
    } finally { setBusy(false) }
  }

  if (!team) return (
    <div className="saha"><header className="saha-top"><b>3City Saha</b><small>Ekip girişi</small></header>
      <p className="saha-note">Ekibinizi seçin. Üretimde ekip telefonu belediye hesabıyla (Keycloak) giriş yapar.</p>
      <div className="saha-list">{teams.map(t => <button key={t.id} onClick={() => setTeam(t)}><b>{t.name}</b><small>{t.id}</small></button>)}</div>
    </div>
  )

  if (team.unit === 'grid' || team.unit === 'muhtar') return (
    <GridHome team={team} data={data} net={net} outbox={outbox.length} demoLoc={demoLoc} busy={busy} setBusy={setBusy} toast={toast} msg={msg}
      send={(path, body, label, patch) => {
        const a: Act = { id: uid(), cid: path, action: label, client_ts: new Date().toISOString(), path, body }
        const box = [...load<Act[]>(tk('outbox'), []), a]; save(tk('outbox'), box); setOutbox(box)
        if (patch) setData((d: Any) => { if (!d) return d; const n = structuredClone(d); patch(n); save(tk('data'), n); return n })
        if (net) setTimeout(flush, 50); else toast('Çevrimdışı: kayıt telefonda saklandı, bağlantı gelince gönderilecek')
      }}
      footer={<footer className="saha-foot">
        {EMBED && <label><input type="checkbox" checked={forceOffline} onChange={e => setForceOffline(e.target.checked)} /> İnterneti kes (deneme)</label>}
        {EMBED && <label><input type="checkbox" checked={demoLoc} onChange={e => setDemoLoc(e.target.checked)} /> Demo konum</label>}
        {!EMBED && (authMode() === 'oidc'
          ? <button className="lnk" onClick={() => { localStorage.removeItem(LS('team')); logout() }}>Çıkış</button>
          : <button className="lnk" onClick={() => { localStorage.removeItem(LS('team')); setTeam(null) }}>Görevli değiştir</button>)}
      </footer>} />
  )

  const cur = data?.jobs?.[0]
  const later = data?.jobs?.slice(1) ?? []
  const left = (j: Any) => { const h = (new Date(j.sla_due).getTime() - Date.now()) / 36e5; return h < 0 ? 'süre aşıldı' : h < 1 ? `kalan ${Math.round(h * 60)} dk` : `kalan ${Math.round(h)} sa` }
  return (
    <div className="saha">
      <header className="saha-top">
        <div><b>{team.name}</b><small>bugün {data?.done_24h ?? 0} iş kapandı</small></div>
        <span className={`saha-net ${net ? 'on' : ''}`}>{net ? '● Çevrimiçi' : '○ Çevrimdışı'}{outbox.length ? ` · ${outbox.length} bekliyor` : ''}</span>
      </header>
      {!cur && <div className="saha-card"><b>Şu an görev yok</b><p className="saha-note">Yeni iş gelince burada görünür.</p></div>}
      {cur && (
        <div className="saha-card">
          <div className="saha-row"><b>{CAT[cur.category] ?? cur.category}</b><span className={`saha-tag ${left(cur) === 'süre aşıldı' ? 'bad' : ''}`}>{left(cur)}</span></div>
          <small>{cur.id} · {cur.neighborhood ?? cur.address ?? 'konum yok'}{cur.priority === 3 && ' · ACİL'}</small>
          <p>{cur.description}</p>
          {cur.visit && <div className="saha-visit"><b>{cur.visit.full_name}</b>, {cur.visit.age} yaş<br />{cur.visit.condition} · {cur.visit.need}<br />{cur.visit.address}<small>Kişi bilgisi yalnız bu ekibe açık; iş kapanınca telefondan silinir.</small></div>}
          <ol className="saha-steps">{['Atandı', 'Yolda', 'Sahada', 'Çözüldü'].map((s, i) => <li key={s} className={i <= (cur.arrived_at ? 2 : cur.en_route_at ? 1 : 0) ? 'done' : ''}>{s}</li>)}</ol>
          {cur.lon && <a className="saha-btn ghost" href={`https://www.google.com/maps/dir/?api=1&destination=${cur.lat},${cur.lon}`} target="_blank" rel="noreferrer">Yol tarifi</a>}
          {!cur.en_route_at && <button className="saha-btn" onClick={() => act(cur, 'en_route')}>Yola çıktım</button>}
          {cur.en_route_at && !cur.arrived_at && <button className="saha-btn" onClick={() => act(cur, 'arrived')}>Sahaya vardım</button>}
          {cur.arrived_at && (<>
            <button className="saha-btn ghost" disabled={busy} onClick={() => (EMBED ? addPhoto(cur) : fileRef.current?.click())}>📷 Fotoğraf ekle ({cur.photos ?? 0})</button>
            <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden onChange={e => { const f = e.target.files?.[0]; if (f) addPhoto(cur, f); e.target.value = '' }} />
            <button className="saha-btn" disabled={!cur.photos} onClick={() => act(cur, 'close')}>Çözüldü, kapat</button>
          </>)}
        </div>
      )}
      {later.length > 0 && <><h4 className="saha-h">Bana atanan diğer işler</h4>{later.map((j: Any) => <div key={j.id} className="saha-q"><b>{CAT[j.category] ?? j.category}</b><small>{j.neighborhood} · {j.id}</small></div>)}</>}
      <h4 className="saha-h">Birimimdeki bekleyen işler ({data?.queue?.length ?? 0})</h4>
      {(data?.queue ?? []).slice(0, 6).map((j: Any) => (
        <div key={j.id} className="saha-q"><div><b>{CAT[j.category] ?? j.category}</b>{j.priority === 3 && <span className="saha-tag bad">acil</span>}<small>{j.neighborhood ?? '—'} · {j.id}</small></div>
          <button className="saha-mini" onClick={() => act(j, 'accept')}>Üstlen</button></div>
      ))}
      <footer className="saha-foot">
        {EMBED && <label><input type="checkbox" checked={forceOffline} onChange={e => setForceOffline(e.target.checked)} /> İnterneti kes (deneme)</label>}
        {EMBED && <label><input type="checkbox" checked={demoLoc} onChange={e => setDemoLoc(e.target.checked)} /> Demo konum (iş yerine sabit)</label>}
        {!EMBED && (authMode() === 'oidc'
          ? <button className="lnk" onClick={() => { localStorage.removeItem(LS('team')); logout() }}>Çıkış</button>
          : <button className="lnk" onClick={() => { localStorage.removeItem(LS('team')); setTeam(null) }}>Ekip değiştir</button>)}
      </footer>
      {msg && <div className="saha-toast">{msg}</div>}
    </div>
  )
}

// ---------------- Grid görevlisi ----------------
// Hücresini dolaşır, sorunu görünce fotoğrafla bildirir, çözülen işi yerinde teyit eder.
const GSTATE: Record<string, [string, string]> = { ok: ['', 'Düzenli'], watch: ['warn', 'İzlenmeli'], alert: ['bad', 'Uyarı'] }

function GridHome({ team, data, net, outbox, demoLoc, busy, setBusy, toast, msg, send, footer }: {
  team: Team; data: Any; net: boolean; outbox: number; demoLoc: boolean; busy: boolean; setBusy: (b: boolean) => void
  toast: (m: string) => void; msg: string | null; footer: React.ReactNode
  send: (path: string, body: Any, label: string, patch?: (d: Any) => void) => void
}) {
  const [cat, setCat] = useState('temizlik')
  const [desc, setDesc] = useState('')
  const [urgent, setUrgent] = useState(false)
  const [photo, setPhoto] = useState<{ data: string; lon: number; lat: number } | null>(null)
  const [reopenFor, setReopenFor] = useState<string | null>(null)
  const [why, setWhy] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const cells: Any[] = data?.cells ?? []
  const current = data?.current
  const curCell = cells.find(c => c.id === current?.cell_id)
  // demo konum: devriyedeki hücre, yoksa en uzun süredir uğranmayan hücre
  const spot = () => here(curCell ?? cells[0] ?? {}, demoLoc)
  const checkin = async () => {
    const target = demoLoc ? cells[0] : null
    const loc = target ? { lon: target.lon + (Math.random() - .5) * 0.002, lat: target.lat + (Math.random() - .5) * 0.002 } : await here({}, false)
    if (!loc) { toast('Konum alınamadı. Konum iznini açın.'); return }
    send('/api/v1/field/grid/checkin', loc, 'checkin', d => {
      const c = d.cells.find((x: Any) => target && x.id === target.id)
      if (c) { d.current = { cell_id: c.id, started_at: new Date().toISOString() }; c.hours_since = 0; c.state = c.open ? 'watch' : 'ok'; d.cells = [...d.cells.filter((x: Any) => x !== c), c] }
    })
    if (net) toast(target ? `${target.id} hücresine giriş yapıldı` : 'Hücreye giriş gönderildi')
  }
  const takePhoto = async (file?: Blob) => {
    setBusy(true)
    try {
      const loc = await spot()
      if (!loc) { toast('Konum alınamadı: fotoğraf konumsuz kabul edilmez.'); return }
      const d = file ? await shrink(file) : demoPhoto({ id: curCell?.id ?? 'GRID', category: cat }, loc)
      setPhoto({ data: d, ...loc })
    } finally { setBusy(false) }
  }
  const submit = () => {
    if (!photo) { toast('Önce fotoğraf çekin'); return }
    if (desc.trim().length < 5) { toast('Ne gördüğünüzü kısaca yazın'); return }
    send('/api/v1/field/grid/report', { category: cat, description: desc.trim(), lon: photo.lon, lat: photo.lat, photo: photo.data, priority: urgent ? 3 : 2 }, 'report',
      d => { d.reports_24h = (d.reports_24h ?? 0) + 1 })
    setDesc(''); setPhoto(null); setUrgent(false)
    if (net) toast('Bildirim gönderildi; ilgili birime yönlendirilecek')
  }
  const verify = (k: Any, result: 'confirm' | 'reopen') => {
    if (result === 'reopen' && why.trim().length < 5) { toast('Ne gördüğünüzü yazın'); return }
    send(`/api/v1/field/grid/verify/${k.id}`, { result, note: result === 'reopen' ? why.trim() : undefined }, 'verify',
      d => { d.verify = d.verify.filter((x: Any) => x.id !== k.id) })
    setReopenFor(null); setWhy('')
    if (net) toast(result === 'confirm' ? 'Teyit edildi, iş kapandı' : 'İş yeniden açıldı, birime geri gitti')
  }
  const mins = current ? Math.max(0, Math.round((Date.now() - new Date(current.started_at).getTime()) / 60000)) : 0
  return (
    <div className="saha">
      <header className="saha-top">
        <div><b>{team.name}</b><small>{cells.length} hücre · 24 saatte kapsama %{data?.coverage_24h ?? 0} · {data?.reports_24h ?? 0} bildirim</small></div>
        <span className={`saha-net ${net ? 'on' : ''}`}>{net ? '● Çevrimiçi' : '○ Çevrimdışı'}{outbox ? ` · ${outbox} bekliyor` : ''}</span>
      </header>
      <div className="saha-card">
        <div className="saha-row"><b>{current ? `${current.cell_id} hücresinde devriye` : 'Devriyede değilsiniz'}</b>{current && <span className="saha-tag">{mins} dk</span>}</div>
        {!current && cells[0] && <small>Sıradaki önerilen hücre: {cells[0].id} ({cells[0].neighborhood}), {cells[0].hours_since == null ? 'son 7 günde uğranmadı' : `${cells[0].hours_since} saattir uğranmadı`}</small>}
        <button className="saha-btn ghost" onClick={checkin}>📍 Bulunduğum hücreye giriş yap</button>
      </div>

      <h4 className="saha-h">Yeni bildirim</h4>
      <div className="saha-card">
        <select className="saha-in" value={cat} onChange={e => setCat(e.target.value)}>{(data?.categories ?? []).map((c: Any) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
        <textarea className="saha-in" rows={2} placeholder="Ne gördünüz? (ör. konteyner taşmış)" value={desc} onChange={e => setDesc(e.target.value)} />
        <label className="saha-chk"><input type="checkbox" checked={urgent} onChange={e => setUrgent(e.target.checked)} /> Acil (can ya da mal güvenliği)</label>
        {photo && <img className="saha-prev" src={photo.data} alt="Bildirim fotoğrafı" />}
        <button className="saha-btn ghost" disabled={busy} onClick={() => (EMBED ? takePhoto() : fileRef.current?.click())}>📷 {photo ? 'Fotoğrafı yenile' : 'Fotoğraf çek'}</button>
        <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden onChange={e => { const f = e.target.files?.[0]; if (f) takePhoto(f); e.target.value = '' }} />
        <button className="saha-btn" disabled={!photo} onClick={submit}>Bildir</button>
      </div>

      <h4 className="saha-h">Teyit bekleyen işler ({data?.verify?.length ?? 0})</h4>
      {(data?.verify ?? []).length === 0 && <p className="saha-note">Hücrelerinizde teyit bekleyen iş yok.</p>}
      {(data?.verify ?? []).slice(0, 6).map((k: Any) => (
        <div key={k.id} className="saha-card" style={{ marginBottom: 6 }}>
          <div className="saha-row"><b>{k.category_tr}</b><small>{k.grid_cell_id}</small></div>
          <small>{k.id} · {k.team ?? 'birim'} "{k.resolution_note ?? 'çözüldü'}" dedi</small>
          <p>{k.description}</p>
          {reopenFor === k.id
            ? <><textarea className="saha-in" rows={2} placeholder="Ne gördünüz?" value={why} onChange={e => setWhy(e.target.value)} />
                <button className="saha-btn" onClick={() => verify(k, 'reopen')}>Yeniden aç</button></>
            : <div className="saha-row" style={{ gap: 6 }}>
                <button className="saha-btn" onClick={() => verify(k, 'confirm')}>Yerinde gördüm, kapandı</button>
                <button className="saha-btn ghost" onClick={() => { setReopenFor(k.id); setWhy('') }}>Sorun sürüyor</button></div>}
        </div>
      ))}

      <h4 className="saha-h">Hücrelerim</h4>
      {cells.map(c => (
        <div key={c.id} className="saha-q"><div><b>{c.id}</b> <small>{c.neighborhood} · {c.hours_since == null ? 'uğranmadı' : `${c.hours_since} sa önce`} · {c.open} açık iş</small></div>
          <span className={`saha-tag ${GSTATE[c.state][0]}`}>{GSTATE[c.state][1]}</span></div>
      ))}
      {footer}
      {msg && <div className="saha-toast">{msg}</div>}
    </div>
  )
}
