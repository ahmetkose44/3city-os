// Arayüz dili (tr, en, es). Anahtar Türkçe metnin kendisidir; değişen parçalar {0}, {1} ile yazılır (i18n/en.json, i18n/es.json).
// Çeviri ekrana çizilirken yapılır (jsx/jsx-runtime.ts), panellerde ayrıca tr() gerekmez; eksik metin Türkçe görünür. Dil şehir paketinden gelir (/api/v1/city/config), kullanıcı üst banttan değiştirebilir.
import codeWords from './i18n/codes.json'
import { useEffect, useState } from 'react'
import EN_JSON from './i18n/en.json'
import ES_JSON from './i18n/es.json'
import { localUnits, setImperial } from './units'

// "· son hata: {0}" gibi ayraçlı anahtarlar: aynı parça satır başında ya da tek başına da gelebilir, ayraçsız hali de eklenir
// ({0} ile başlayanlar eklenmez: "{0} bekliyor" kendi karşılığı olan "inceleme bekliyor" gibi metinleri de yakalardı)
const edge = (s: string) => s.replace(/^· | ·$/g, '')
const load = (d: Record<string, string>): Record<string, string> =>
  ({ ...Object.fromEntries(Object.entries(d).filter(([k]) => edge(k) !== k && !edge(k).startsWith('{')).map(([k, v]) => [edge(k), edge(v)])), ...d })
const DICT: Record<'en' | 'es', Record<string, string>> = { en: load(EN_JSON), es: load(ES_JSON) }
/** Seçili dilin sözlüğü (Türkçede kullanılmaz) */
const dict = () => DICT[LOCALE === 'es' ? 'es' : 'en']

export type Locale = 'tr' | 'en' | 'es'
let LOCALE: Locale = (localStorage.getItem('3c.lang') as Locale) || 'tr'
const subs = new Set<(l: Locale) => void>()

export function locale(): Locale { return LOCALE }
export function setLocale(l: Locale) {
  LOCALE = l
  PATTERNS = null
  cache.clear()
  localStorage.setItem('3c.lang', l)
  document.documentElement.lang = l
  subs.forEach(f => f(l))
}
export function useLocale(): [Locale, (l: Locale) => void] {
  const [l, set] = useState(LOCALE)
  useEffect(() => { subs.add(set); return () => { subs.delete(set) } }, [])
  return [l, setLocale]
}
type Pattern = { re: RegExp; lits: string[]; literal: string; to: string; order: number[]; n: number }
let PATTERNS: Pattern[] | null = null
const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
/** {0} içeren anahtarlar; sabit metni uzun olan önce denenir. */
function patterns(): Pattern[] {
  return PATTERNS ??= Object.entries(dict()).filter(([k]) => /\{\w+\}/.test(k) && /\p{L}|%/u.test(k.replace(/\{\w+\}/g, ''))).map(([k, to]) => {
    const lits = k.split(/\{\w+\}/)
    return { re: new RegExp(`^${lits.map(esc).join(lits.join('').length < 2 ? '([\\d.,]+)' : '(.*?)')}$`, 's'), to, lits, order: [...k.matchAll(/\{(\w+)\}/g)].map(m => +m[1]),
      literal: lits.reduce((a, b) => (b.length > a.length ? b : a)), n: lits.join('').length }
  }).sort((a, b) => b.n - a.n)
}
const cache = new Map<string, string | null>()
/** Sözlükte bulunmayan metinler (çeviri denetimi için, scripts/i18n) */
export const missing = new Set<string>()
if (typeof window !== 'undefined') (window as unknown as { __missing: Set<string> }).__missing = missing

function lookup(s: string): string | null {
  const direct = dict()[s]
  if (direct != null) return direct
  if (LOCALE === 'es') {  // sunucunun ABD biçimli kısa tarihi: "Dec 31"
    const d = /^([A-Z][a-z]{2}) (\d{1,2})$/.exec(s)
    if (d && MONTHS_ES[d[1]]) return `${d[2]} ${MONTHS_ES[d[1]]}`
  }
  for (const p of patterns()) {
    if (!s.includes(p.literal)) continue
    const m = p.re.exec(s)
    if (!m || !m.slice(1).every(balanced) || (p.n < 8 && p.lits.some((l, i) => i < m.length - 1 && /\p{L}$/u.test(l) && /^\p{L}/u.test(m[i + 1])))) continue
    const out = p.to.replace(/\{(\w+)\}/g, (_, k) => { const v = m[p.order.indexOf(+k) + 1] ?? ''; return v === s ? v : translate(v) })
    if (out !== s) return out
  }
  return null
}
/** Parantezler sırayla açılıp kapanıyor mu ("3); b (4" dengesizdir) */
function balanced(x: string): boolean {
  let d = 0
  for (const ch of x) if (ch === '(') d++; else if (ch === ')' && --d < 0) return false
  return d === 0
}
const MONTHS_ES: Record<string, string> = { Jan: 'ene', Feb: 'feb', Mar: 'mar', Apr: 'abr', May: 'may', Jun: 'jun', Jul: 'jul', Aug: 'ago', Sep: 'sep', Oct: 'oct', Nov: 'nov', Dec: 'dic' }
function split(s: string, seps: readonly string[]): string | null {
  for (const sep of seps) {
    if (!s.includes(sep)) continue
    const a = s.split(sep)
    if (!a.every(balanced)) continue
    const b = a.map(x => translate(x))
    if (a.some((x, i) => x !== b[i])) return b.join(sep)
  }
  return null
}
/** "1 dk gecikme · sonraki durak X": her parçanın kendi karşılığı varsa genel kalıplardan önce parça parça çevrilir */
function dots(s: string): string | null {
  if (!s.includes(' · ')) return null
  const t = s.split(' · ').map(x => lookup(x) ?? (/^[-+\d.,]+ ?\S{0,4}$/.test(x) ? x : null))   // "25 km" olduğu gibi kalır
  return t.every(x => x != null) ? t.join(' · ') : null
}
function pieces(s: string): string | null {
  const parts = split(s, ['\n', ' | ', '; '])
  if (parts != null) return parts
  const m = /^(.*?) ?\((.+)\)(.*)$/s.exec(s)
  if (m && balanced(m[2])) {
    const a = m[1] ? translate(m[1]) : '', b = translate(m[2]), c = m[3] ? translate(m[3]) : ''
    if (a !== m[1] || b !== m[2] || c !== m[3]) return `${a}${m[1] && s[m[1].length] === ' ' ? ' ' : ''}(${b})${c}`
  }
  // "RateLimited: …": sunucu hatasının önündeki tür adı kalır, iletinin tamamı çevrilir (içinde de ": " olabilir)
  const err = /^([A-Z][a-z]+(?:[A-Z][a-z]+)+): (.+)$/s.exec(s), msg = err && translate(err[2])
  if (err && msg !== err[2]) return `${err[1]}: ${msg}`
  return split(s, [' · ', '. ', ', ', ': '])
}
/** Metni seçili dile çevirir; tam karşılığı yoksa parçalarını, o da yoksa kendisini verir. */
export function translate(s: string): string {
  if (LOCALE === 'tr' || !/\p{L}|%/u.test(s)) return s
  const core = s.trim()
  if (core.startsWith('• ') && !core.includes('\n')) return s.replace(core, () => '• ' + translate(core.slice(2)))
  let hit = cache.get(core)
  if (hit === undefined) {
    hit = core.includes('\n') ? dict()[core] ?? null : dict()[core] ?? dots(core) ?? lookup(core)
    if (cache.size > 5000) cache.clear()
    cache.set(core, hit)
  }
  const wrap = (x: string) => s.slice(0, s.indexOf(core)) + x + s.slice(s.indexOf(core) + core.length)
  if (hit != null) return wrap(hit)
  const p = pieces(core)
  // Kalıptan artan parça ayraçla başlayıp bitebilir: "· 2026-12-18 gecesi ·"
  const inner = edge(core)
  if (p == null && inner !== core) return s.replace(inner, () => translate(inner))
  if (p == null && /[çğışÇĞİŞ]/.test(core)) missing.add(core)
  return wrap(p ?? core)
}
/** Ekranda yan yana duran metinler: önce bütünü, sonra parçaları tek tek, en son bütünün bölümleri denenir. */
export function translateRun(whole: string, parts: string[]): string {
  if (LOCALE === 'tr') return whole
  const core = whole.trim(), hit = core && lookup(core)
  if (hit) return whole.replace(core, () => hit)
  const joined = parts.length > 1 ? parts.map(translate).join('') : translate(whole)
  return percent(joined === whole ? translate(whole) : joined)
}
/** "%35" yazımı yalnız Türkçede: diğer dillerde "35%" */
const percent = (s: string): string => LOCALE === 'tr' ? s : s.replace(/(^|[\s(])%(\d+(?:[.,]\d+)*)/g, '$1$2%')
// Değeri olmayan yer Türkçede "—", diğer dillerde "N/A"
const noData = (s: string): string => LOCALE === 'tr' ? s : s.replace(/%—|—%/g, 'N/A')
/** Kayıt kodlarındaki Türkçe kısaltmalar ("EK-GC-FEN", "IHB-16728"); veritabanındaki kod değişmez, yalnız görünen metin çevrilir. */
const CODE = new RegExp(`\\b(?:${Object.keys(codeWords).join('|')})(?=-[\\dA-Zn])|(?<=\\b[A-Z]{2,5}-(?:[A-Z]{2,3}-)?)(?:FEN|TMZ|ZAB|SU|UL|SOS)(?=-?\\d|\\b)`, 'g')
// Araç plakası biçimi "TB 206" (tuzlama), "HB 201" (hizmet), "ZB", "IB": "TB-1" ise tramvaydır
const PLATES: Record<string, string> = { TB: 'ST', HB: 'SV', ZB: 'CE', IB: 'FE' }
const codes = (s: string): string => LOCALE === 'tr' ? s : s.replace(CODE, c => (codeWords as Record<string, string>)[c]).replace(/\b(TB|HB|ZB|IB)(?= \d{3}\b)/g, c => PLATES[c])
/** Ekrana giden metin: çeviri ve yerel ölçü birimleri */
export const display = (s: string): string => LOCALE !== 'tr' && /^\s*%?—%?\s*$/.test(s) ? 'N/A' : localUnits(codes(noData(percent(translate(s)))))
export const displayRun = (whole: string, parts: string[]): string => localUnits(codes(noData(translateRun(whole, parts))))
/** Harita balonu gibi hazır HTML: yalnız etiketlerin arasındaki metin çevrilir. */
export function translateHtml(html: string): string {
  return LOCALE === 'tr' ? html : html.split(/(<[^>]*>)/).map(x => (x.startsWith('<') ? x : display(x))).join('')
}
export const tr = (s: string): string => codes(translate(s))
/** Tarih/saat için dil etiketi */
export function bcp47(): string { return { tr: 'tr-TR', en: 'en-US', es: 'es-US' }[LOCALE] }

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
  terms?: Partial<Record<Locale, Record<string, string>>>
  ui?: { split_weather_traffic?: boolean; address_search?: boolean; street_labels?: boolean; airports?: boolean; road_events?: boolean; section_layers?: boolean; menu_order?: string[] }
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
    for (const l of ['en', 'es'] as const) Object.assign(DICT[l], CITY?.terms?.[l])
    // Kayıtlı seçim bu şehirde sunulmuyorsa (ör. NassAI'de Türkçe) paketin diline dönülür
    const saved = localStorage.getItem('3c.lang') as Locale | null
    if (CITY) setLocale(saved && CITY.locales.includes(saved) ? saved : CITY.locale)
    return CITY
  } catch { return null }
}
