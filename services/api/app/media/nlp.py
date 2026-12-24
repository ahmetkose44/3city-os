"""Basit Türkçe metin işleme: izleme kelimesi eşleme, konu sınıflandırma, sözlük tabanlı duygu skoru.

Bu ilk sürüm kural tabanlıdır ve kaba sonuç verir. Üretimde Türkçe BERT tabanlı bir model
(ör. savasy/bert-base-turkish-sentiment-cased) veya yerel LLM ile değiştirilecek.
"""
import os
import re

from .. import config, demo

TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").translate(TR_LOWER).lower()).strip()


# Kiracı başına izleme kelimeleri
WATCH = {
    "malatya-bb": ["malatya büyükşehir", "büyükşehir belediye", "maski", "malatya belediye"],
    "battalgazi": ["battalgazi"],
    "yesilyurt": ["yeşilyurt belediye", "yeşilyurt'ta", "yeşilyurt ilçe", "yeşilyurt"],
}
CITY = ["malatya"]
TOPICS = {
    "su": ["su kesintisi", "susuz", "maski", "içme suyu", "boru patla", "şebeke", "kanalizasyon"],
    "trafik": ["trafik", "kavşak", "sinyalizasyon", "kaza", "otopark", "sıkışık"],
    "ulasim": ["otobüs", "trambüs", "toplu taşıma", "durak", "ulaşım"],
    "temizlik": ["çöp", "temizlik", "atık", "konteyner", "koku"],
    "yol": ["yol", "asfalt", "kaldırım", "çukur", "bozuk"],
    "afet": ["deprem", "afad", "konteyner kent", "kalıcı konut", "hasar", "yıkım", "sel"],
    "cevre": ["hava kirliliği", "pm10", "duman", "park", "yeşil alan", "ağaç"],
    "sosyal": ["yardım", "kreş", "aşevi", "burs", "engelli", "yaşlı"],
    "kultur": ["festival", "konser", "kayısı", "etkinlik", "fuar"],
}
POS = ["teşekkür", "güzel", "başarılı", "harika", "tebrik", "hizmet verdi", "çözüldü", "açıldı", "müjde", "memnun",
       "takdir", "örnek", "hızlı", "yeni", "tamamlandı", "sevindir"]
NEG = ["rezalet", "şikayet", "şikâyet", "mağdur", "kesinti", "bozuk", "çöp", "kötü", "ilgisiz", "yetersiz", "tepki",
       "sorun", "çile", "gecikme", "pahalı", "isyan", "kaza", "yandı", "koku", "çukur", "susuz", "perişan", "yok"]
# Belediye başkanları (Ahmet Bey'in bildirdiği, 2026-12). Değişirse .env: MEDIA_MAYOR_NAMES="kiracı:ad soyad,..."
MAYORS = {"malatya-bb": ["sami er"], "yesilyurt": ["ilhan geçit"], "battalgazi": ["bayram taşkın"]}
OFFICE_PHRASES = ["belediye başkanı", "büyükşehir belediye başkanı"]
demo.apply("media.nlp", globals())
for item in filter(None, os.environ.get("MEDIA_MAYOR_NAMES", "").split(",")):
    tenant, _, name = item.partition(":")
    if name and tenant.strip() in MAYORS:
        MAYORS[tenant.strip()].append(name.strip())
MAYORS = {t: [norm(n) for n in names] for t, names in MAYORS.items()}
MAYOR_PHRASES = OFFICE_PHRASES + [n for ns in MAYORS.values() for n in ns]


def match(text: str) -> tuple[list[str], list[str]]:
    t = norm(text)
    kws, tenants = [], []
    for tenant, words in WATCH.items():
        hit = [w for w in words if w in t]
        if hit:
            kws += hit
            tenants.append(tenant)
    for tenant, names in MAYORS.items():  # başkan adı geçiyorsa o belediyeyle eşle
        hit = [n for n in names if re.search(rf"\b{re.escape(n)}\b", t)]
        if hit:
            kws += hit
            if tenant not in tenants:
                tenants.append(tenant)
    if any(c in t for c in CITY):
        kws.append(CITY[0])
        if config.METRO not in tenants:
            tenants.append(config.METRO)
    return sorted(set(kws)), tenants


def topic(text: str) -> str | None:
    t = norm(text)
    scores = {k: sum(t.count(w) for w in ws) for k, ws in TOPICS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else None


def sentiment(text: str) -> float:
    t = norm(text)
    p = sum(t.count(w) for w in POS)
    n = sum(t.count(w) for w in NEG)
    return 0.0 if p + n == 0 else round((p - n) / (p + n), 2)


def mentions_mayor(text: str) -> bool:
    t = norm(text)
    return any(re.search(rf"\b{re.escape(m)}\b", t) for m in MAYOR_PHRASES)
