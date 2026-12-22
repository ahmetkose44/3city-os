import { bcp47, locale, tz } from './i18n'
const formats = new Map<string, Intl.NumberFormat>()
function nf(d: number): Intl.NumberFormat {
  const k = bcp47() + d
  if (!formats.has(k)) formats.set(k, new Intl.NumberFormat(bcp47(), { maximumFractionDigits: d, minimumFractionDigits: d }))
  return formats.get(k)!
}
export const n0 = (v: number | null | undefined) => (v == null ? '—' : nf(0).format(v))
export const n1 = (v: number | null | undefined) => (v == null ? '—' : nf(1).format(v))
// Yön harfleri: kuzey, güney, doğu, batı
const COMPASS = { tr: 'KGDB', en: 'NSEW', es: 'NSEO' }
/** "40,6° K, 73,6° B" / "40.6° N, 73.6° W": işaret yerine yarımkürenin harfi yazılır */
export const latLon = (lat: number, lon: number) => {
  const c = COMPASS[locale()]
  return `${n1(Math.abs(lat))}° ${c[lat < 0 ? 1 : 0]}, ${n1(Math.abs(lon))}° ${c[lon < 0 ? 3 : 2]}`
}
export const tl = (v: number) => (v >= 1e6 ? `${nf(1).format(v / 1e6)} milyon TL` : `${nf(0).format(v)} TL`)
export const hhmm = (iso: string) =>
  new Date(iso).toLocaleTimeString(bcp47(), { hour: '2-digit', minute: '2-digit', timeZone: tz() })
export const dt = (iso: string) =>
  new Date(iso).toLocaleString(bcp47(), { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: tz() })
/** Yalnız tarih (YYYY-AA-GG): Türkçede 24.12, İngilizcede Dec 24; yıl istenirse eklenir. */
export const day = (d: string | null | undefined, year = false) => {
  if (!d) return ''
  if (bcp47() === 'tr-TR') return `${d.slice(8, 10)}.${d.slice(5, 7)}${year ? '.' + d.slice(2, 4) : ''}`
  return new Date(d.slice(0, 10) + 'T12:00:00Z').toLocaleDateString(bcp47(), { month: 'short', day: 'numeric', timeZone: 'UTC', ...(year ? { year: 'numeric' } : {}) })
}
