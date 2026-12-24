import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { Layers } from './MapView'
import { city, tr } from './i18n'

// Seçimler tarayıcıda saklanır; sayfa yenilenince aynı katmanlar açık gelir.
export function useStored<T>(key: string, initial: T): [T, (v: T | ((prev: T) => T)) => void] {
  const [v, setV] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key)
      if (raw == null) return initial
      const parsed = JSON.parse(raw)
      // yeni eklenen katmanlar eski kayıtta yoksa varsayılan değerleri alsın
      return (initial && typeof initial === 'object' && !Array.isArray(initial)) ? { ...initial, ...parsed } : parsed
    } catch { return initial }
  })
  const set = (x: T | ((prev: T) => T)) => setV(prev => {
    const nv = typeof x === 'function' ? (x as (p: T) => T)(prev) : x
    try { localStorage.setItem(key, JSON.stringify(nv)) } catch { /* özel kip */ }
    return nv
  })
  return [v, set]
}

const GROUPS: [string, [keyof Layers, string][]][] = [
  ['Temel harita', [['buildings', 'Binalar (3D)'], ['roads', 'Yollar'], ['water', 'Su yüzeyleri'], ['labels', 'Etiketler'], ['daynight', 'Gece-gündüz çizgisi']]],
  ['Şehir verisi', [['assets', 'Sensör ve tesisler'], ['poi', 'Kurumlar ve ibadethaneler'], ['complaints', 'İhbar ve şikâyetler'], ['teams', 'Saha ekipleri'], ['grid', 'Grid hücreleri ve görevliler'], ['sensors', 'Mikro hava sensörleri ve akıllı direkler'], ['coverage', 'İtfaiye 8 dk kapsama']]],
  ['Canlı akışlar', [['incidents', 'Olaylar'], ['airsat', 'Uydudan hava kirliliği (Sentinel-5P)'], ['heat', 'Yaz ısı adası (Landsat)'], ['quakes', 'Depremler'], ['airports', 'Havaalanları'], ['aircraft', 'Canlı uçaklar'], ['fires', 'Yangın noktaları (NASA FIRMS)'], ['eonet', 'Doğal olaylar (NASA EONET)']]],
  ['Ulaşım', [['traffic', 'Trafik yükü ve kavşak kameraları'], ['roadevents', 'Kaza, kapanma ve yol çalışması'], ['vehicles', 'Canlı araçlar'], ['transit', 'Toplu taşıma hatları']]],
  ['Altyapı', [['infra', 'Altyapı şebekeleri'], ['ntl', 'Gece ışığı ve olası elektrik kesintisi (NASA)'], ['works', 'Yol çalışmaları ve kazılar']]],
]

// Haritanın sol üstünde küçük düğme; tıklayınca katman listesi açılır (varsayılan kapalı).
export function LayersButton({ layers, setLayers, trafficLive, children }: {
  layers: Layers; setLayers: (l: Layers) => void; trafficLive?: boolean; children?: ReactNode
}) {
  const [open, setOpen] = useStored<boolean>('3c.layers.open', false)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', close); document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc) }
  })
  const on = Object.values(layers).filter(Boolean).length
  return (
    <div className="layers-wrap" ref={ref}>
      <button className={`map-btn ${open ? 'on' : ''}`} onClick={() => setOpen(!open)} aria-expanded={open} title="Harita katmanları">
        ☰ {tr('Katmanlar')} <small>{on}</small>
      </button>
      {open && <div className="layers-pop card">
        {GROUPS.map(([g, all_]) => {
          const items = all_.filter(([k]) => (k !== 'airports' || city()?.ui?.airports) && (k !== 'roadevents' || city()?.ui?.road_events))
          const all = items.every(([k]) => layers[k])
          return <section key={g}>
            <h4>{tr(g)}<button className="link" onClick={() => setLayers({ ...layers, ...Object.fromEntries(items.map(([k]) => [k, !all])) })}>{tr(all ? 'hepsini kapat' : 'hepsini aç')}</button></h4>
            {items.map(([k, label]) => <label key={k}><input type="checkbox" checked={layers[k]} onChange={e => setLayers({ ...layers, [k]: e.target.checked })} />{tr(label)}
              {k === 'traffic' && <span className={trafficLive ? 'live-tag' : 'mock'}>{trafficLive ? `${tr('CANLI')} · TomTom` : tr('TEMSİLİ')}</span>}</label>)}
          </section>
        })}
        {children}
      </div>}
    </div>
  )
}

// Sol altta açılır kapanır lejant (araç renkleri, kurum renkleri).
export function LegendChip({ children }: { children: ReactNode }) {
  const [open, setOpen] = useStored<boolean>('3c.legend.open', false)
  return (
    <div className="legend-chip">
      {open && <div className="legend-pop card">{children}</div>}
      <button className={`map-btn ${open ? 'on' : ''}`} onClick={() => setOpen(!open)} aria-expanded={open}>{tr('Lejant')} {open ? '▾' : '▸'}</button>
    </div>
  )
}
