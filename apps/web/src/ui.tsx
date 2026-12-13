import type { ReactNode } from 'react'
import { Spark } from './charts'

export function Kpi({ label, value, sub, level, spark, onClick }: {
  label: string; value: ReactNode; sub?: ReactNode; level?: 'ok' | 'warn' | 'crit'; spark?: number[]; onClick?: () => void
}) {
  return (
    <div className={`kpi ${onClick ? 'click' : ''}`} onClick={onClick}>
      <span className="kpi-label">{label}</span>
      <strong className={level ? `lv-${level}` : ''}>{level && <StatusIcon level={level} />}{value}</strong>
      {sub && <small>{sub}</small>}
      {spark && <Spark values={spark} />}
    </div>
  )
}

export function StatusIcon({ level }: { level: string }) {
  const s = level === 'ok' ? '●' : level === 'warn' ? '▲' : '◆'
  return <span className={`sicon lv-${level}`} aria-hidden>{s}</span>
}

export function Pill({ level, children }: { level: string; children: ReactNode }) {
  return <span className={`pill ${level}`}><StatusIcon level={level} />{children}</span>
}

export function Section({ title, right, children, note }: { title: string; right?: ReactNode; children: ReactNode; note?: ReactNode }) {
  return (
    <section className="card">
      <header><h3>{title}</h3>{right}</header>
      {children}
      {note && <p className="note">{note}</p>}
    </section>
  )
}

export function Mock() {
  return <span className="mock" title="Bu değer temsili (mock) veridir; gerçek sensör bağlandığında değişecek">TEMSİLİ</span>
}
