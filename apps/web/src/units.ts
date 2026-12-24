// Ölçü birimleri: veriler ve kaynak metinler metriktir. Şehir paketi units = "imperial" ise ekrana yazılırken mil, fit,
// inç, psi ve °F'a çevrilir (jsx-runtime ve harita balonları). Su hacmi (m³) ve hava ölçümleri (µg/m³) çevrilmez.
let IMPERIAL = false
export function setImperial(on: boolean) { IMPERIAL = on }

type Rule = { unit: string; to: string; f: (v: number) => number; digits: (v: number) => number }
const tenth = (v: number) => (Math.abs(v) < 100 ? 1 : 0)
const RULES: Rule[] = [
  { unit: 'km/(?:h|sa)', to: 'mph', f: v => v * 0.621371, digits: () => 0 },
  { unit: 'm/sn?', to: 'ft/s', f: v => v * 3.28084, digits: () => 0 },
  { unit: 'km²', to: 'mi²', f: v => v * 0.386102, digits: tenth },
  { unit: 'km', to: 'mi', f: v => v * 0.621371, digits: tenth },
  { unit: 'bar', to: 'psi', f: v => v * 14.5038, digits: () => 0 },
  { unit: 'cm', to: 'in', f: v => v / 2.54, digits: () => 1 },
  { unit: 'mm', to: 'in', f: v => v / 25.4, digits: () => 1 },
  { unit: 'm', to: 'ft', f: v => { const x = v * 3.28084; return Math.abs(x) >= 200 ? Math.round(x / 10) * 10 : x }, digits: () => 0 },
]
const NUM = '[-+−]?\\d[\\d,]*(?:\\.\\d+)?'
const END = '(?![\\p{L}\\d²³/])'
const fmt = (v: number, digits: number) => (Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v).toLocaleString('en-US', { maximumFractionDigits: digits })
const parse = (s: string) => Number(s.replace(/,/g, '').replace('−', '-'))
const plus = (src: string, out: string) => (src.startsWith('+') ? '+' + out : out)
// "12 km", "1.2 / 1.4 km", "500 m x 500 m"; önündeki harf ya da rakam sayının parçasıysa dokunulmaz
const COMPILED = RULES.map(r => ({ ...r, re: new RegExp(`(?<![\\p{L}\\d.,$])(?:(${NUM})( ?[/–→] ?))?(${NUM})( ?)(?:${r.unit})${END}`, 'gu') }))
const DEG = new RegExp(`(?<![\\p{L}\\d.,])(${NUM}) ?°C( vs\\.)?`, 'gu')

/** İngilizce metindeki metrik ölçüleri ABD ölçülerine çevirir; paket metrikse metni aynen verir. */
export function localUnits(s: string): string {
  if (!IMPERIAL || !/\d/.test(s) || !/[mCb]/.test(s)) return s
  let out = s.replace(DEG, (_, n: string, vs?: string) => (vs ? `${plus(n, fmt(parse(n) * 1.8, 1))} °F${vs}` : `${fmt(parse(n) * 1.8 + 32, 0)} °F`))
  for (const r of COMPILED) out = out.replace(r.re, (_, a: string | undefined, sep: string | undefined, n: string) => {
    const one = (x: string) => { const v = r.f(parse(x)); return plus(x, fmt(v, r.digits(v))) }
    return `${a ? one(a) + sep : ''}${one(n)} ${r.to}`
  })
  return out
}
/** Sayı ile birimin ayrı öğelerde durduğu yerler için: [değer, birim]. Birim kaynak metindeki gibi ("km/sa", "km²"). */
export function quantity(v: number | null | undefined, unit: string, digits = 0): [number | null | undefined, string] {
  if (!IMPERIAL || v == null) return [v, unit]
  const r = RULES.find(x => new RegExp(`^(?:${x.unit})$`).test(unit))
  return r ? [Number(r.f(v).toFixed(Math.max(digits, 0))), r.to] : [v, unit]
}
/** Derece: 5 → 5 ya da 41 (°F) */
export const degrees = (c: number) => (IMPERIAL ? c * 1.8 + 32 : c)
export const degreeDiff = (c: number) => (IMPERIAL ? c * 1.8 : c)
export const imperial = () => IMPERIAL
