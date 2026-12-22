// Ürün markası: şehir paketinde [brand] varsa logo, renkli ad ve alt başlık; yoksa 3City OS ve şehir adı.
import { city } from './i18n'

const RED = '#B31942', BLUE = '#0A3161'
// Özgün işaret: N harfi, köşeleri birbirine bağlı şehir düğümleri. Resmî mühür ya da kurum logosu içermez.
const MARK = (red: string, blue: string) => `<path d="M8 24V8" stroke="${red}" stroke-width="4" stroke-linecap="round"/><path d="M8 8l16 16" stroke="${red}" stroke-width="3" stroke-linecap="round"/><path d="M24 24V8" stroke="${blue}" stroke-width="4" stroke-linecap="round"/><circle cx="8" cy="8" r="4" fill="${red}"/><circle cx="24" cy="24" r="4" fill="${blue}"/><circle cx="24" cy="8" r="4" fill="#fff" stroke="${blue}" stroke-width="2.4"/><circle cx="8" cy="24" r="4" fill="#fff" stroke="${red}" stroke-width="2.4"/>`

const colors = (): [string, string] => { const p = city()?.brand?.parts; return [p?.[0]?.[1] ?? RED, p?.[1]?.[1] ?? BLUE] }

export function Brand() {
  const c = city(), b = c?.brand
  if (!b) return <div className="brand"><span className="logo">3C</span><div><b>3City OS</b><small>{`${c?.name ?? 'Malatya'} Kent Operasyon Merkezi`}</small></div></div>
  return (
    <div className="brand plate" title={b.notice}>
      <svg className="mark" viewBox="0 0 32 32" aria-hidden dangerouslySetInnerHTML={{ __html: MARK(...colors()) }} />
      <div><b>{(b.parts ?? [[b.name, BLUE]]).map(([t, color]) => <span key={t} style={{ color }}>{t}</span>)}</b><small>{b.subtitle}</small></div>
    </div>
  )
}

/** Sekme adı ve simgesi; suffix saha ve vatandaş uygulamaları içindir. */
export function applyBrand(suffix?: string) {
  const b = city()?.brand
  if (!b) return
  document.title = [b.name, suffix ?? b.subtitle].filter(Boolean).join(' · ')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#fff"/>${MARK(...colors())}</svg>`
  document.querySelector('link[rel=icon]')?.setAttribute('href', 'data:image/svg+xml,' + encodeURIComponent(svg))
}
