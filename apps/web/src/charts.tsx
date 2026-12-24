// Hafif SVG grafikler: çizgi (artı imleç + ipucu), yatay çubuk, kıvılcım çizgisi.
// Renkler kategorik paletin koyu tema adımlarıdır (bkz. styles.css --s1..--s8), sabit sırada atanır.
import { useMemo, useRef, useState } from 'react'
import { bcp47 } from './i18n'
import { hhmm, n1 } from './format'

export const SERIES = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s6)', 'var(--s7)', 'var(--s8)']

export type Series = { name: string; color?: string; points: { t: string; v: number }[]; dashed?: boolean }

export function LineChart({ series, height = 180, unit = '', thresholds = [] }: {
  series: Series[]; height?: number; unit?: string; thresholds?: { v: number; label: string }[]
}) {
  const ref = useRef<SVGSVGElement>(null)
  const [hover, setHover] = useState<number | null>(null)
  const W = 560, H = height, pad = { l: 40, r: 12, t: 10, b: 22 }
  const all = series.flatMap(s => s.points)
  const { xs, x, y, yTicks } = useMemo(() => {
    const ts = [...new Set(all.map(p => p.t))].sort()
    const vals = all.map(p => p.v).concat(thresholds.map(t => t.v))
    const max = Math.max(1, ...vals) * 1.1, min = Math.min(0, ...vals)
    const x = (i: number) => pad.l + (i / Math.max(1, ts.length - 1)) * (W - pad.l - pad.r)
    const y = (v: number) => pad.t + (1 - (v - min) / (max - min)) * (H - pad.t - pad.b)
    const step = niceStep((max - min) / 4)
    const yTicks: number[] = []
    for (let v = Math.ceil(min / step) * step; v <= max; v += step) yTicks.push(v)
    return { xs: ts, x, y, yTicks }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [series, thresholds, H])
  if (!xs.length) return <div className="empty">Veri bekleniyor…</div>
  const idx = new Map(xs.map((t, i) => [t, i]))
  const onMove = (e: React.MouseEvent) => {
    const r = ref.current!.getBoundingClientRect()
    const px = ((e.clientX - r.left) / r.width) * W
    const i = Math.round(((px - pad.l) / (W - pad.l - pad.r)) * (xs.length - 1))
    setHover(Math.max(0, Math.min(xs.length - 1, i)))
  }
  const labelEvery = Math.ceil(xs.length / 6)
  return (
    <div className="chart">
      {series.length > 1 && (
        <div className="legend">
          {series.map((s, i) => (
            <span key={s.name}><i style={{ background: s.color ?? SERIES[i] }} />{s.name}</span>
          ))}
        </div>
      )}
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img">
        {yTicks.map(v => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} className="grid" />
            <text x={pad.l - 6} y={y(v) + 4} className="tick" textAnchor="end">{fmtTick(v)}</text>
          </g>
        ))}
        {xs.map((t, i) => i % labelEvery === 0 && (
          <text key={t} x={x(i)} y={H - 6} className="tick" textAnchor="middle">{hhmm(t)}</text>
        ))}
        {thresholds.map(th => (
          <g key={th.label}>
            <line x1={pad.l} x2={W - pad.r} y1={y(th.v)} y2={y(th.v)} className="threshold" />
            <text x={W - pad.r} y={y(th.v) - 4} className="tick" textAnchor="end">{th.label}</text>
          </g>
        ))}
        {series.map((s, si) => (
          <path key={s.name} fill="none" stroke={s.color ?? SERIES[si]} strokeWidth={2} strokeDasharray={s.dashed ? '5 4' : undefined}
            strokeLinejoin="round" strokeLinecap="round"
            d={s.points.map((p, i) => `${i ? 'L' : 'M'}${x(idx.get(p.t)!).toFixed(1)},${y(p.v).toFixed(1)}`).join('')} />
        ))}
        {hover != null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={H - pad.b} className="crosshair" />
            {series.map((s, si) => {
              const p = s.points.find(p => p.t === xs[hover])
              return p && <circle key={s.name} cx={x(hover)} cy={y(p.v)} r={4} fill={s.color ?? SERIES[si]} stroke="var(--panel)" strokeWidth={2} />
            })}
          </g>
        )}
      </svg>
      {hover != null && (
        <div className="tooltip" style={{ left: `${(x(hover) / W) * 100}%` }}>
          <b>{hhmm(xs[hover])}</b>
          {series.map((s, si) => {
            const p = s.points.find(p => p.t === xs[hover])
            return p && <div key={s.name}><i style={{ background: s.color ?? SERIES[si] }} />{s.name}: <b>{n1(p.v)}</b> {unit}</div>
          })}
        </div>
      )}
    </div>
  )
}

export function Bars({ rows, unit = '', max, format = n1 }: {
  rows: { label: string; value: number; color?: string; note?: string; status?: string; onClick?: () => void }[]
  unit?: string; max?: number; format?: (v: number) => string
}) {
  const [hover, setHover] = useState<number | null>(null)
  const m = max ?? Math.max(1, ...rows.map(r => r.value))
  return (
    <div className="bars">
      {rows.map((r, i) => (
        <div key={r.label} className={`bar-row ${hover === i ? 'hl' : ''}`} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={r.onClick} style={r.onClick ? { cursor: 'pointer' } : undefined}
          title={`${r.label}: ${format(r.value)} ${unit}${r.note ? ' · ' + r.note : ''}`}>
          <span className="bar-label">{r.label}</span>
          <span className="bar-track"><span className="bar-fill" style={{ width: `${(r.value / m) * 100}%`, background: r.color ?? 'var(--s1)' }} /></span>
          <span className="bar-value">{format(r.value)}<small> {unit}</small>{r.status && <em className={`pill ${r.status}`}>{r.note}</em>}</span>
        </div>
      ))}
    </div>
  )
}

export function Spark({ values, color = 'var(--s1)' }: { values: number[]; color?: string }) {
  if (values.length < 2) return null
  const max = Math.max(...values), min = Math.min(...values)
  const d = values.map((v, i) => `${i ? 'L' : 'M'}${(i / (values.length - 1)) * 100},${28 - ((v - min) / (max - min || 1)) * 26}`).join('')
  return <svg className="spark" viewBox="0 0 100 30" preserveAspectRatio="none"><path d={d} fill="none" stroke={color} strokeWidth={2} vectorEffect="non-scaling-stroke" /></svg>
}

function niceStep(raw: number) {
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)))
  const f = raw / p
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p
}
function fmtTick(v: number) {
  return Math.abs(v) >= 1000 ? `${(v / 1000).toLocaleString(bcp47())}${bcp47() === 'tr-TR' ? 'b' : 'k'}` : v.toLocaleString(bcp47())
}
