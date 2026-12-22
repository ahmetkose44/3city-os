const nf0 = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 0 })
const nf1 = new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1, minimumFractionDigits: 1 })
export const n0 = (v: number | null | undefined) => (v == null ? '—' : nf0.format(v))
export const n1 = (v: number | null | undefined) => (v == null ? '—' : nf1.format(v))
export const tl = (v: number) => (v >= 1e6 ? `${nf1.format(v / 1e6)} milyon TL` : `${nf0.format(v)} TL`)
export const hhmm = (iso: string) =>
  new Date(iso).toLocaleTimeString('tr-TR', { hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul' })
export const dt = (iso: string) =>
  new Date(iso).toLocaleString('tr-TR', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: 'Europe/Istanbul' })
