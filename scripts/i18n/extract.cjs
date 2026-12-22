// Arayüzdeki Türkçe metinleri çıkarır ve İngilizce sözlükte eksik olanları listeler.
//   node scripts/i18n/extract.cjs            eksikler (yoksa çıkış kodu 0)
// Kural src/jsx/jsx-runtime.ts ile aynıdır: yan yana metin ve ifade tek anahtar olur, ifadeler {0}, {1}...
// LiveUS.tsx, Airports.tsx ve RoadEvents.tsx baştan İngilizce yazıldıkları için dışarıda kalır. API metinleri için scripts/i18n/extract_api.py; ikisinin çıktısı aynı sözlükte (src/i18n/en.json).
const fs = require('fs'), path = require('path')
const web = path.resolve(__dirname, '../../apps/web')
const ts = require(path.join(web, 'node_modules/typescript'))
// Çevrilmeyen sabitler: GeoJSON türleri, CAP önem kodları, yazı tipi
const NOT_TEXT = new Set(['FeatureCollection', 'LineString', 'AirQualityObserved', 'TrafficFlowObserved', 'WaterNetwork', 'FireStation', 'AssemblyArea', 'Tank', 'Feature', 'Point', 'Polygon', 'Minor', 'Moderate', 'Severe', 'Extreme', 'Noto Sans Regular', 'Türkçe', 'English', 'Español', 'FAA', '{0} (ADS-B){1}', 'Belediyesi', 'Google Maps'])
const TR = /[çğıöşüÇĞİÖŞÜ]/, WORD = /[A-Za-zçğıöşüÇĞİÖŞÜ]{2}/
const keys = new Map(), literals = [], joined = []
const add = (s, f) => { s = s.trim(); if (s && WORD.test(s.replace(/\{\d+\}/g, '')) && !NOT_TEXT.has(s) && !keys.has(s)) keys.set(s, path.relative(web, f)) }
const walk = d => fs.readdirSync(d, { withFileTypes: true }).flatMap(e => e.isDirectory() ? walk(path.join(d, e.name)) : /\.tsx?$/.test(e.name) ? [path.join(d, e.name)] : [])
// React'in JSX metin temizliği: satır başı ve sonu boşlukları düşer
const clean = t => { const L = t.split(/\r?\n/); return L.map((l, i) => { l = l.replace(/\t/g, ' '); if (i) l = l.replace(/^ +/, ''); if (i < L.length - 1) l = l.replace(/ +$/, ''); return l }).filter(Boolean).join(' ') }
const unescape = s => s.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"')
const hasJsx = n => ts.isJsxElement(n) || ts.isJsxSelfClosingElement(n) || ts.isJsxFragment(n) || !!ts.forEachChild(n, hasJsx)
function tpl(n) { let s = n.head.text; n.templateSpans.forEach((t, i) => { s += `{${i}}` + t.literal.text }); return s }
// 'gecikme ' + x + ' dk' gibi toplamlar da ekranda tek metindir
const plus = n => !!n && ts.isBinaryExpression(n) && n.operatorToken.kind === ts.SyntaxKind.PlusToken
function join(n) {
  let i = 0
  const go = x => plus(x) ? go(x.left) + go(x.right) : ts.isParenthesizedExpression(x) && plus(x.expression) ? go(x.expression) : ts.isStringLiteralLike(x) ? x.text : ts.isTemplateExpression(x) ? tpl(x).replace(/\{\d+\}/g, () => `{${i++}}`) : `{${i++}}`
  return go(n)
}
for (const f of walk(path.join(web, 'src')).filter(f => !/i18n|vite-env|jsx-|LiveUS|Airports|[rR]oadEvents/.test(f))) {
  const sf = ts.createSourceFile(f, fs.readFileSync(f, 'utf8'), 99, true, f.endsWith('x') ? 4 : 3)
  const map = f.endsWith('MapView.tsx')
  ;(function visit(n) {
    if (plus(n) && !plus(n.parent)) joined.push([join(n), f])
    if (ts.isJsxText(n)) literals.push([clean(unescape(n.text)).trim(), f])
    else if (ts.isTemplateExpression(n)) literals.push([tpl(n), f])
    else if (ts.isStringLiteralLike(n) && !ts.isImportDeclaration(n.parent)) literals.push([n.text, f])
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
      // Dizi ve sözlük sabitlerinde Türkçe harf taşımayan sözcükler de metindir (ör. ['okul', 'Okul', ...], 'TomTom karo')
      const constant = (ts.isArrayLiteralExpression(n.parent) || ts.isPropertyAssignment(n.parent) && n.parent.initializer === n) && /^\p{Lu}[\p{L}\d]+( [\p{L}\d()]+)*$/u.test(n.text) && /\p{Ll}/u.test(n.text) && !NOT_TEXT.has(n.text)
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
// Türkçe harf taşımayan sözcükler ("okul", "veri yok") için: anahtarlarda geçip çevirilerde geçmeyen her sözcük Türkçedir.
// Koddaki her metin taranır; bu sözcüklerden birini taşıyan metin sözlükte yoksa eksik sayılır.
const vocab = require('./vocab.cjs')(dict, es)
const seen = [...keys.keys()].join('\n')
for (const [s, f] of literals) if (!s.includes('<') && !NOT_TEXT.has(s) && !(s in dict) && !seen.includes(s) && vocab(s) && !/^[\w./#?=&:{}-]*[/_.#=][\w./#?=&:{}-]*$/.test(s)) add(s, f)
const renumber = s => { let i = 0; return s.replace(/\{\d+\}/g, () => `{${i++}}`) }
for (const [s, f] of joined) for (const html of s.split(/<[^>]*>/)) for (const x of html.split(/ ·(?: |$)/).map(p => renumber(p).trim())) if (x && !(x in dict) && !NOT_TEXT.has(x) && vocab(x)) add(x, f)
const known = k => k in dict && k in es
const missing = [...keys].filter(([k]) => !known(k) && !known(k.replace(/^· | ·$/g, '').trim()))
missing.forEach(([k, f]) => console.log(`${f}\t${k}`))
console.error(`${keys.size} metin, ${missing.length} eksik`)
// Tek harf anahtar olamaz: HCM notu ya da risk sınıfı "B" yön kısaltması sanılıp "W" olur. Yönler "{0} (B)" kalıbıyla çevrilir.
const letters = Object.keys({ ...dict, ...es }).filter(k => /^[A-Z]$/.test(k))
if (letters.length) console.log('tek harfli anahtar:', letters.join(' '))
process.exitCode = missing.length || letters.length ? 1 : 0
