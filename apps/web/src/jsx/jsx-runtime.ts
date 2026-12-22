// React'in JSX çalışma zamanını sarar: Türkçe dışındaki dillerde metinler ekrana çizilirken sözlükten çevrilir.
// Paneller Türkçe yazılmaya devam eder; API'den gelen metinler de aynı yoldan geçer. Türkçede ek iş yapılmaz.
import * as R from 'react/jsx-runtime'
import { locale, translate, translateRun } from '../i18n'

export { Fragment } from 'react/jsx-runtime'
export type { JSX } from 'react/jsx-runtime'

const ATTRS = ['title', 'placeholder', 'aria-label', 'alt'] as const
type Props = Record<string, unknown>
const isText = (x: unknown) => typeof x === 'string' || typeof x === 'number'

/** Yan yana metinler tek anahtar olarak çevrilir; dizi uzunluğu korunur ki React öğeleri yeniden oluşturmasın. */
function children(c: unknown): unknown {
  if (typeof c === 'string') return translate(c)
  if (!Array.isArray(c)) return c
  const out = [...c]
  for (let i = 0; i < c.length; i++) {
    if (!isText(c[i])) continue
    let j = i, text = ''
    const parts: number[] = []
    for (; j < c.length && (isText(c[j]) || c[j] == null || typeof c[j] === 'boolean'); j++) if (isText(c[j])) { text += c[j]; parts.push(j) }
    if (parts.length === 1 && typeof c[i] === 'number') { i = j - 1; continue }
    const whole = translateRun(text, parts.map(k => String(c[k])))
    if (whole !== text) parts.forEach((k, n) => { out[k] = n ? '' : whole })
    i = j - 1
  }
  return out
}

export function localize(type: unknown, props: Props): Props {
  if (locale() === 'tr' || !props || type === 'style' || type === 'script') return props
  let p = props
  if (props.children != null) {
    const c = children(props.children)
    if (c !== props.children) p = { ...p, children: c }
  }
  if (typeof type === 'string') for (const a of ATTRS) {
    const v = props[a]
    if (typeof v === 'string') { const t = translate(v); if (t !== v) { if (p === props) p = { ...p }; p[a] = t } }
  }
  return p
}

type Jsx = typeof R.jsx
export const jsx: Jsx = (type, props, key) => R.jsx(type, localize(type, props as Props), key)
export const jsxs: Jsx = (type, props, key) => R.jsxs(type, localize(type, props as Props), key)
