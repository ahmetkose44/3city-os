// Arayüzdeki Türkçe metinleri çıkarır ve İngilizce sözlükte eksik olanları listeler.
//   node scripts/i18n/extract.cjs            eksikler (yoksa çıkış kodu 0)
// Kural src/jsx/jsx-runtime.ts ile aynıdır: yan yana metin ve ifade tek anahtar olur, ifadeler {0}, {1}...
// LiveUS.tsx baştan İngilizce yazıldığı için dışarıda kalır. API metinleri için scripts/i18n/extract_api.py; ikisinin çıktısı aynı sözlükte (src/i18n/en.json).
const fs = require('fs'), path = require('path')
const web = path.resolve(__dirname, '../../apps/web')
const ts = require(path.join(web, 'node_modules/typescript'))
// Çevrilmeyen sabitler: GeoJSON türleri, CAP önem kodları, yazı tipi
const NOT_TEXT = new Set(['Tank', 'Feature', 'Point', 'Polygon', 'Minor', 'Moderate', 'Severe', 'Extreme', 'Noto Sans Regular', 'Türkçe', 'English', 'Español'])
const TR = /[çğıöşüÇĞİÖŞÜ]/, WORD = /[A-Za-zçğıöşüÇĞİÖŞÜ]{2}/
const keys = new Map()
const add = (s, f) => { s = s.trim(); if (s && WORD.test(s.replace(/\{\d+\}/g, '')) && !keys.has(s)) keys.set(s, path.relative(web, f)) }
const walk = d => fs.readdirSync(d, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(path.join(d, e.name)) : /\.tsx?$/.test(e.name) ? [path.join(d, e.name)] : [])
// React'in JSX metin temizliği: satır başı ve sonu boşlukları düşer
const clean = t => { const L = t.split(/\r?\n/); return L.map((l, i) => { l = l.replace(/\t/g, ' '); if (i) l = l.replace(/^ +/, ''); if (i < L.length - 1) l = l.replace(/ +$/, ''); return l }).filter(Boolean).join(' ') }
const unescape = s => s.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"')
const hasJsx = n => ts.isJsxElement(n) || ts.isJsxSelfClosingElement(n) || ts.isJsxFragment(n) || !!ts.forEachChild(n, hasJsx)
function tpl(n) { let s = n.head.text; n.templateSpans.forEach((t, i) => { s += `{${i}}` + t.literal.text }); return s }
for (const f of walk(path.join(web, 'src')).filter(f => !/i18n|vite-env|jsx-|LiveUS/.test(f))) {
  const sf = ts.createSourceFile(f, fs.readFileSync(f, 'utf8'), 99, true, f.endsWith('x') ? 4 : 3)
  const map = f.endsWith('MapView.tsx')
  ;(function visit(n) {
    if (ts.isJsxElement(n) || ts.isJsxFragment(n)) {
      let run = '', i = 0, text = false
      const flush = () => { if (text) add(run, f); run = ''; i = 0; text = false }
      for (const c of n.children) {
        if (ts.isJsxText(c)) { const t = unescape(clean(c.text)); if (t.trim()) text = true; run += t }
        else if (ts.isJsxExpression(c)) { if (!c.expression) continue; if (hasJsx(c.expression)) flush(); else if (ts.isStringLiteralLike(c.expression)) run += c.expression.text; else run += `{${i++}}` }
        else flush()
      }
      flush()
    } else if (ts.isTemplateExpression(n)) {
      const s = tpl(n)
      if (map && s.includes('<')) s.split(/<[^>]*>/).forEach(p => { if (WORD.test(p.replace(/\{\d+\}/g, ''))) { let i = 0; add(p.replace(/\{\d+\}/g, () => `{${i++}}`), f) } })
      else if (TR.test(s) || /label|title|sub|note|placeholder/.test(n.parent?.name?.text ?? n.parent?.parent?.name?.text ?? '')) add(s, f)
    } else if (ts.isStringLiteralLike(n) && !ts.isImportDeclaration(n.parent)) {
      const attr = ts.isJsxAttribute(n.parent) ? n.parent.name.text : ''
      // Dizi ve sözlük sabitlerinde Türkçe harf taşımayan sözcükler de metindir (ör. ['okul', 'Okul', ...])
      const constant = (ts.isArrayLiteralExpression(n.parent) || ts.isPropertyAssignment(n.parent) && n.parent.initializer === n) && /^\p{Lu}\p{Ll}+( [\p{L}()]+)*$/u.test(n.text) && !NOT_TEXT.has(n.text)
      if (constant || TR.test(n.text) && !NOT_TEXT.has(n.text) && !/[<>]/.test(n.text) || ['label', 'title', 'sub', 'note', 'placeholder'].includes(attr)) add(n.text, f)
    }
    ts.forEachChild(n, visit)
  })(sf)
}
const dict = fs.existsSync(path.join(web, 'src/i18n/en.json')) ? JSON.parse(fs.readFileSync(path.join(web, 'src/i18n/en.json'), 'utf8')) : {}
if (process.argv.includes('--keys')) { console.log(JSON.stringify(Object.fromEntries(keys))); process.exit() }
// İspanyolca sözlük İngilizceyle aynı anahtarları taşımalı; fazladan anahtarlar LiveUS.tsx ve NWS'in İngilizce metinleridir
const es = JSON.parse(fs.readFileSync(path.join(web, 'src/i18n/es.json'), 'utf8'))
for (const k of Object.keys(dict)) if (!(k in es)) keys.set(k, 'src/i18n/es.json')
const missing = [...keys].filter(([k]) => !(k in dict) || !(k in es))
missing.forEach(([k, f]) => console.log(`${f}\t${k}`))
console.error(`${keys.size} metin, ${missing.length} eksik`)
process.exitCode = missing.length ? 1 : 0
