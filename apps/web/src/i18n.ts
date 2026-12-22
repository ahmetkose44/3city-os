// Arayüz dili (tr, en). Anahtar Türkçe metnin kendisidir; değişen parçalar {0}, {1} ile yazılır (i18n/en.json).
// Çeviri ekrana çizilirken yapılır (jsx/jsx-runtime.ts), panellerde ayrıca tr() gerekmez; eksik metin Türkçe görünür. Dil şehir paketinden gelir (/api/v1/city/config), kullanıcı üst banttan değiştirebilir.
import { useEffect, useState } from 'react'
import EN_JSON from './i18n/en.json'
import { localUnits, setImperial } from './units'

const EN: Record<string, string> = { ...EN_JSON }

export type Locale = 'tr' | 'en'
let LOCALE: Locale = (localStorage.getItem('3c.lang') as Locale) || 'tr'
const subs = new Set<(l: Locale) => void>()

export function locale(): Locale { return LOCALE }
export function setLocale(l: Locale) {
  LOCALE = l
  localStorage.setItem('3c.lang', l)
  document.documentElement.lang = l
  subs.forEach(f => f(l))
}
export function useLocale(): [Locale, (l: Locale) => void] {
  const [l, set] = useState(LOCALE)
  useEffect(() => { subs.add(set); return () => { subs.delete(set) } }, [])
  return [l, setLocale]
}
type Pattern = { re: RegExp; literal: string; to: string; order: number[]; n: number }
let PATTERNS: Pattern[] | null = null
const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
/** {0} içeren anahtarlar; sabit metni uzun olan önce denenir. */
function patterns(): Pattern[] {
  return PATTERNS ??= Object.entries(EN).filter(([k]) => /\{\w+\}/.test(k) && /\p{L}|%/u.test(k.replace(/\{\w+\}/g, ''))).map(([k, to]) => {
    const lits = k.split(/\{\w+\}/)
    return { re: k === '%{0}' ? /^%([\d.,]+)$/ : new RegExp(`^${lits.map(esc).join('(.*?)')}$`, 's'), to, order: [...k.matchAll(/\{(\w+)\}/g)].map(m => +m[1]),
      literal: lits.reduce((a, b) => (b.length > a.length ? b : a)), n: lits.join('').length }
  }).sort((a, b) => b.n - a.n)
}
const cache = new Map<string, string | null>()
/** Sözlükte bulunmayan metinler (çeviri denetimi için, scripts/i18n) */
export const missing = new Set<string>()
if (typeof window !== 'undefined') (window as unknown as { __missing: Set<string> }).__missing = missing

function lookup(s: string): string | null {
  const direct = EN[s]
  if (direct != null) return direct
  for (const p of patterns()) {
    if (!s.includes(p.literal)) continue
    const m = p.re.exec(s)
    if (!m) continue
    return p.to.replace(/\{(\w+)\}/g, (_, k) => { const v = m[p.order.indexOf(+k) + 1] ?? ''; return v === s ? v : translate(v) })
  }
  return null
}
function pieces(s: string): string | null {
  const m = /^(.*?) ?\((.+)\)(.*)$/s.exec(s)
  if (m) {
    const a = m[1] ? translate(m[1]) : '', b = translate(m[2]), c = m[3] ? translate(m[3]) : ''
    if (a !== m[1] || b !== m[2] || c !== m[3]) return `${a}${m[1] && s[m[1].length] === ' ' ? ' ' : ''}(${b})${c}`
  }
  for (const sep of ['\n', ' · ', '; ', '. ', ', ', ': '] as const) {
    if (!s.includes(sep)) continue
    const a = s.split(sep), b = a.map(x => translate(x))
    if (a.some((x, i) => x !== b[i])) return b.join(sep)
  }
  return null
}
/** Metni seçili dile çevirir; tam karşılığı yoksa parçalarını, o da yoksa kendisini verir. */
export function translate(s: string): string {
  if (LOCALE === 'tr' || !/\p{L}|%/u.test(s)) return s
  const core = s.trim()
  let hit = cache.get(core)
  if (hit === undefined) {
    hit = lookup(core)
    if (cache.size > 5000) cache.clear()
    cache.set(core, hit)
  }
  const wrap = (x: string) => s.slice(0, s.indexOf(core)) + x + s.slice(s.indexOf(core) + core.length)
  if (hit != null) return wrap(hit)
  const p = pieces(core)
  if (p == null && /[çğışÇĞİŞ]/.test(core)) missing.add(core)
  return wrap(p ?? core)
}
/** Ekranda yan yana duran metinler: önce bütünü, sonra parçaları tek tek, en son bütünün bölümleri denenir. */
export function translateRun(whole: string, parts: string[]): string {
  if (LOCALE === 'tr') return whole
  const core = whole.trim(), hit = core && lookup(core)
  if (hit) return whole.replace(core, () => hit)
  const joined = parts.length > 1 ? parts.map(translate).join('') : translate(whole)
  return (joined === whole ? translate(whole) : joined).replace(/%(\d[\d.,]*)/g, '$1%')
}
/** Ekrana giden metin: çeviri ve yerel ölçü birimleri */
export const display = (s: string): string => localUnits(translate(s))
export const displayRun = (whole: string, parts: string[]): string => localUnits(translateRun(whole, parts))
/** Harita balonu gibi hazır HTML: yalnız etiketlerin arasındaki metin çevrilir. */
export function translateHtml(html: string): string {
  return LOCALE === 'tr' ? html : html.split(/(<[^>]*>)/).map(x => (x.startsWith('<') ? x : display(x))).join('')
}
export const tr = (s: string): string => translate(s)
/** Tarih/saat için dil etiketi */
export function bcp47(): string { return LOCALE === 'en' ? 'en-US' : 'tr-TR' }

/** Kentin saat dilimi (pakette yoksa İstanbul) */
export function tz(): string { return CITY?.timezone ?? 'Europe/Istanbul' }
/** Üst idarenin (büyükşehir, county) kiracı kodu */
export function metro(): string { return CITY?.metro ?? 'malatya-bb' }

const NAMES: Record<string, string> = { 'malatya-bb': 'Büyükşehir', battalgazi: 'Battalgazi', yesilyurt: 'Yeşilyurt' }
export function tenantName(id: string): string { return CITY?.tenants.find(t => t.id === id)?.short_name ?? NAMES[id] ?? id }

export type CityConfig = {
  id: string; name: string; country: string; locale: Locale; locales: Locale[]; timezone: string; currency: string
  currency_symbol: string; units: string; bbox: number[]; center: [number, number]; zoom: number; metro: string
  tenants: { id: string; name: string; short_name: string; kind: string; district_code?: string }[]
  demo: boolean; label_real: string; label_mock: string
  admin: { unit: string; unit_label: Record<string, string>; officer_role: string; officer_label: Record<string, string> }
  brand?: { name: string; parts?: [string, string][]; subtitle?: string; notice?: string }
  terms?: Record<string, string>
  ui?: { split_weather_traffic?: boolean }
  hotline: { number: string; name: string }
}
let CITY: CityConfig | null = null
export function city(): CityConfig | null { return CITY }
/** Şehir paketini bir kez okur; dil kullanıcı seçmediyse paketin dilidir. */
export async function loadCity(): Promise<CityConfig | null> {
  try {
    const r = await fetch('/api/v1/city/config')
    if (!r.ok) return null
    CITY = await r.json()
    setImperial(CITY?.units === 'imperial')
    if (CITY?.terms) { Object.assign(EN, CITY.terms); PATTERNS = null; cache.clear() }
    if (!localStorage.getItem('3c.lang') && CITY) setLocale(CITY.locale)
    return CITY
  } catch { return null }
}
