import type { ReactNode } from 'react'
import { Spark } from './charts'
import { tr } from './i18n'

export function Kpi({ label, value, sub, level, spark, onClick }: {
  label: string; value: ReactNode; sub?: ReactNode; level?: 'ok' | 'warn' | 'crit'; spark?: number[]; onClick?: () => void
}) {
  return (
    <div className={`kpi ${onClick ? 'click' : ''}`} onClick={onClick}>
      <span className="kpi-label">{tr(label)}</span>
      <strong className={level ? `lv-${level}` : ''}>{level && <StatusIcon level={level} />}{value}</strong>
      {sub && <small>{(typeof sub === 'string' ? tr(sub) : sub)}</small>}
      {spark && <Spark values={spark} />}
    </div>
  )
}

export function StatusIcon({ level }: { level: string }) {
  const s = level === 'ok' ? '●' : level === 'warn' ? '▲' : '◆'
  return <span className={`sicon lv-${level}`} aria-hidden>{s}</span>
}

export function Pill({ level, children }: { level: string; children: ReactNode }) {
  return <span className={`pill ${level}`}><StatusIcon level={level} />{(typeof children === 'string' ? tr(children) : children)}</span>
}

export function Section({ title, right, children, note }: { title: string; right?: ReactNode; children: ReactNode; note?: ReactNode }) {
  return (
    <section className="card">
      <header><h3>{tr(title)}</h3>{right}</header>
      {children}
      {note && <p className="note">{(typeof note === 'string' ? tr(note) : note)}</p>}
    </section>
  )
}

export function Mock() {
  return <span className="mock" title={tr("Bu değer temsili (mock) veridir; gerçek sensör bağlandığında değişecek")}>{tr("TEMSİLİ")}</span>
}

// Kaydırıcı: bırakınca değer gönderilir (her piksel hareketinde istek atmamak için)
export function Slider({ label, value, min, max, step = 1, unit = '', onChange }: {
  label: string; value: number; min: number; max: number; step?: number; unit?: string; onChange: (v: number) => void
}) {
  return (
    <label className="slider">
      <span>{tr(label)}</span>
      <input type="range" min={min} max={max} step={step} defaultValue={value} key={value}
        onPointerUp={e => onChange(Number((e.target as HTMLInputElement).value))}
        onKeyUp={e => onChange(Number((e.target as HTMLInputElement).value))}
        onInput={e => { const out = (e.target as HTMLInputElement).nextElementSibling; if (out) out.textContent = `${(e.target as HTMLInputElement).value}${unit}` }} />
      <b>{value}{unit}</b>
    </label>
  )
}

// Yığılmış yatay çubuk: bileşenlerin toplamı (ör. öncelik puanı, hizmet süresi aşamaları)
export function Stack({ parts, total, width = 160 }: { parts: { v: number; c: string; t: string }[]; total: number; width?: number }) {
  return (
    <span className="stack" style={{ width }}>
      {parts.map((p, i) => <i key={i} title={p.t} style={{ width: `${(p.v / (total || 1)) * 100}%`, background: p.c }} />)}
    </span>
  )
}

export function Tabs<T extends string>({ items, value, onChange }: { items: [T, string][]; value: T; onChange: (v: T) => void }) {
  return <div className="seg tabs">{items.map(([k, l]) => <button key={k} className={value === k ? 'on' : ''} onClick={() => onChange(k)}>{tr(l)}</button>)}</div>
}
