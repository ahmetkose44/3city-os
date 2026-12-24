"""Medya izleme işçisi: açık kaynaklardan paylaşımları toplar, eşler, sınıflar, kaydeder.

Kaynaklara ulaşılamazsa (ör. internet yoksa) TEMSİLİ paylaşımlar üretir; bunlar is_mock=true ve
ekranda TEMSİLİ etiketli görünür. Kapatmak için MEDIA_MOCK=0.
Çalıştırma: python -m app.media.worker
"""
import os
import random
import time
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.rows import dict_row

from .. import config, demo
from . import nlp, sources

INTERVAL = int(os.environ.get("MEDIA_INTERVAL_S", "600"))
MOCK = os.environ.get("MEDIA_MOCK", "1") == "1"

MOCK_POSTS = [  # (yayın, yazar, metin) TEMSİLİ, gerçek kişi ve kurumlara ait değildir
    ("Yerel haber (temsili)", None, "Malatya Büyükşehir Belediyesi Turgut Özal Bulvarı'nda asfalt yenileme çalışmasını tamamladı."),
    ("Sosyal medya (temsili)", "@vatandas_44", "Battalgazi Hidayet mahallesinde 2 gündür su kesintisi var, MASKİ'ye ulaşamıyoruz. Rezalet!"),
    ("Yerel haber (temsili)", None, "Yeşilyurt Belediyesi kalıcı konut alanında yeni parkı hizmete açtı, vatandaşlar memnun."),
    ("Sosyal medya (temsili)", "@malatyali_genc", "Kuzey Çevre Yolu kavşağında her akşam trafik kilit. Sinyalizasyon sorunu çözülmeli."),
    ("Yerel haber (temsili)", None, "Büyükşehir Belediye Başkanı deprem bölgesinde kalıcı konut çalışmalarını yerinde inceledi."),
    ("Sosyal medya (temsili)", "@kayisi_sever", "Malatya Kayısı Festivali harikaydı, emeği geçen belediye ekiplerine teşekkürler."),
    ("Sosyal medya (temsili)", "@battalgazili", "Battalgazi'de çöp konteynerleri taşıyor, koku dayanılmaz. Temizlik ekibi nerede?"),
    ("Yerel haber (temsili)", None, "MASKİ, Yeşilyurt'ta eskiyen içme suyu şebekesini yeniliyor; çalışma süresince kısa kesintiler olacak."),
    ("Sosyal medya (temsili)", "@ogrenci_malatya", "Üniversite hattındaki otobüsler sabahları çok kalabalık, sefer sayısı yetersiz."),
    ("Yerel haber (temsili)", None, "Malatya'da hava kirliliği uyarısı: Büyükşehir sobalı ısınmada kaliteli yakıt çağrısı yaptı."),
    ("Sosyal medya (temsili)", "@esnaf44", "Yeşilyurt belediye ekipleri yol çukurunu bir günde kapattı, hızlı çözüm için teşekkür."),
    ("Yerel haber (temsili)", None, "Battalgazi Belediyesi tarihi çarşı alanında restorasyon çalışmalarına başladı."),
]

demo.apply("media.worker", globals())


def enrich(p: dict) -> dict | None:
    text = f"{p.get('title') or ''} {p['body']}"
    kws, tenants = nlp.match(text)
    if not tenants:
        return None
    return {**p, "keywords": kws, "tenants": tenants, "topic": nlp.topic(text), "sentiment": nlp.sentiment(text),
            "mentions_mayor": nlp.mentions_mayor(text)}


def save(conn, posts: list[dict], mock: bool = False) -> int:
    n = 0
    for p in posts:
        e = enrich(p)
        if not e:
            continue
        r = conn.execute("""
            INSERT INTO media_post (id, source, outlet, author, url, title, body, published_at, keywords, tenants, topic,
                                    sentiment, mentions_mayor, is_mock)
            VALUES (%(id)s,%(source)s,%(outlet)s,%(author)s,%(url)s,%(title)s,%(body)s,%(published_at)s,%(keywords)s,
                    %(tenants)s,%(topic)s,%(sentiment)s,%(mentions_mayor)s,%(mock)s)
            ON CONFLICT (id) DO NOTHING RETURNING 1""", {**e, "mock": mock}).fetchone()
        n += bool(r)
    conn.commit()
    return n


def mock_batch(count: int, spread_h: float = 0.0) -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for _ in range(count):
        outlet, author, text = random.choice(MOCK_POSTS)
        ts = now - timedelta(hours=random.random() * spread_h)
        out.append({"id": f"mock:{ts.timestamp():.3f}:{random.randint(0, 10**6)}", "source": "mock", "outlet": outlet,
                    "author": author, "url": None, "title": None, "body": text, "published_at": ts})
    return out


def cycle(conn) -> None:
    real, errors = [], []
    for name, fn in (("google_news", sources.google_news), ("rss", sources.extra_feeds), ("bluesky", sources.bluesky)):
        try:
            real += fn()
        except Exception as e:  # ağ / biçim
            errors.append(f"{name}: {type(e).__name__}")
    n = save(conn, real)
    print(f"Medya: {len(real)} paylaşım alındı, {n} yeni ilgili kayıt. Hatalar: {errors or 'yok'}")
    if not real and MOCK:
        empty = conn.execute("SELECT count(*) AS n FROM media_post").fetchone()["n"] == 0
        m = save(conn, mock_batch(30, 48) if empty else mock_batch(random.randint(1, 3)), mock=True)
        print(f"Medya: kaynaklara ulaşılamadı, {m} TEMSİLİ paylaşım eklendi.")


def main():
    print("Medya izleme işçisi başladı. Aralık:", INTERVAL, "sn")
    while True:
        try:
            with psycopg.connect(config.ADMIN_DATABASE_URL, row_factory=dict_row) as conn:
                while True:
                    cycle(conn)
                    time.sleep(INTERVAL)
        except psycopg.OperationalError as e:
            print("Veritabanı bağlantısı yok, 5 sn sonra tekrar:", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
