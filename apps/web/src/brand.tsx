// Ürün markası: şehir paketinde [brand] varsa küçük çizgi, renkli ad ve alt başlık; yoksa 3City OS ve şehir adı.
import { city, tr } from './i18n'

// Bayrak kırmızısı ve mavisinin koyu zeminde okunacak kadar açılmış tonları
const RED = '#EF4A66', BLUE = '#5C93F5'

const colors = (): [string, string] => { const p = city()?.brand?.parts; return [p?.[0]?.[1] ?? RED, p?.[1]?.[1] ?? BLUE] }

export function Brand() {
  const c = city(), b = c?.brand
  if (!b) return <div className="brand"><span className="logo">3C</span><div><b>3City OS</b><small>{`${c?.name ?? 'Malatya'} Kent Operasyon Merkezi`}</small></div></div>
  const [red, blue] = colors()
  return (
    <div className="brand word" title={b.notice}>
      <span className="bar" style={{ background: `linear-gradient(${red} 50%, ${blue} 50%)` }} />
      <div><b>{(b.parts ?? [[b.name, blue]]).map(([t, color]) => <span key={t} style={{ color }}>{t}</span>)}</b><small>{b.subtitle}</small></div>
    </div>
  )
}

/** Sekme adı ve simgesi; suffix saha ve vatandaş uygulamaları içindir. */
export function applyBrand(suffix?: string) {
  const b = city()?.brand
  if (!b) return
  document.title = [b.name, suffix ? tr(suffix) : b.subtitle].filter(Boolean).join(' · ')
  const [red, blue] = colors()
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="#151515"/><path d="M12 6h8v10h-8z" fill="${red}"/><path d="M12 16h8v10h-8z" fill="${blue}"/></svg>`
  document.querySelector('link[rel=icon]')?.setAttribute('href', 'data:image/svg+xml,' + encodeURIComponent(svg))
}
