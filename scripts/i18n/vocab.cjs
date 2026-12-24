// Türkçe sözcük tanıyıcı: sözlük anahtarlarında geçen ama İngilizce ve İspanyolca karşılıklarda hiç geçmeyen sözcükler.
// Aynı kural scripts/i18n/extract_api.py içinde.
const fs = require('fs'), path = require('path')
const SAME = new Set(fs.readFileSync(path.join(__dirname, 'not_turkish.txt'), 'utf8').split(/\s+/))
const words = s => s.replace(/\{\w+\}/g, ' ').toLowerCase().match(/\p{L}{3,}/gu) ?? []
module.exports = (en, es) => {
  const other = new Set([en, es].flatMap(d => Object.values(d)).flatMap(words))
  const tr = new Set(Object.keys(en).flatMap(words).filter(w => !other.has(w) && !SAME.has(w)))
  return s => /[ğışİŞĞ]/.test(s) || words(s).some(w => tr.has(w))
}
