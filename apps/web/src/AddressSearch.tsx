// "Adrese git": adres, sokak, yerleşim ya da kurum arar ve haritayı oraya götürür. Arama kendi sunucumuzda yapılır.
import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import { tr } from './i18n'
import { POI_CATS } from './MapView'

export type Place = { kind: 'address' | 'street' | 'place' | 'poi'; label: string; sub: string | null; lon: number; lat: number; zoom: number }
const KIND: Record<Place['kind'], string> = { address: 'Adres', street: 'Sokak', place: 'Yerleşim', poi: 'Kurum' }

export default function AddressSearch({ onGo }: { onGo: (p: Place | null) => void }) {
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')
  const [hits, setHits] = useState<Place[] | null>(null)
  const [at, setAt] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const chosen = useRef('')

  useEffect(() => {
    const text = q.trim()
    if (text.length < 2 || text === chosen.current) { setHits(null); return }
    let stale = false
    const t = setTimeout(() => api.get<Place[]>(`/api/v1/geo/search?q=${encodeURIComponent(text)}`)
      .then(r => { if (!stale) { setHits(r); setAt(0) } }).catch(() => { if (!stale) setHits([]) }), 200)
    return () => { stale = true; clearTimeout(t) }
  }, [q])
  useEffect(() => { if (open) input.current?.focus() }, [open])

  const go = (p?: Place) => { if (!p) return; chosen.current = p.label; setQ(p.label); setHits(null); onGo(p) }
  const close = () => { chosen.current = ''; setOpen(false); setQ(''); onGo(null) }
  const sub = (p: Place) => [p.kind === 'poi' ? tr(POI_CATS.find(c => c[0] === p.sub)?.[1] ?? 'Kurum') : tr(KIND[p.kind]), p.kind === 'poi' ? null : p.sub].filter(Boolean).join(' · ')

  if (!open) return <div className="addr"><button className="map-btn" onClick={() => setOpen(true)}>⌕ Adrese git</button></div>
  return (
    <div className="addr open">
      <div className="addr-row">
        <input ref={input} value={q} onChange={e => setQ(e.target.value)} placeholder="Adres, sokak ya da yer yazın" aria-label="Adrese git"
          onKeyDown={e => {
            if (e.key === 'Escape') close()
            else if (e.key === 'Enter') go(hits?.[at])
            else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = hits?.length ?? 0; if (n) setAt((at + (e.key === 'ArrowDown' ? 1 : n - 1)) % n) }
          }} />
        <button className="map-btn" onClick={close} title="Kapat">✕</button>
      </div>
      {hits && <ul className="addr-list card">{hits.map((p, i) => <li key={p.kind + p.label + p.sub + i}>
        <button className={i === at ? 'on' : ''} onClick={() => go(p)}><b>{p.label}</b><small>{sub(p)}</small></button></li>)}
        {!hits.length && <li className="note">Sonuç yok. Kapı numarası olmadan sokak adını deneyin.</li>}</ul>}
    </div>
  )
}
