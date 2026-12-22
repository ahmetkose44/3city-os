"""Açık kaynak medya kaynakları.

- Google Haberler RSS araması (anahtarsız): yerel gazeteler (Malatya Haber, Malatya Güneş, Yeni Malatya vb.)
  dahil Türkçe haber sitelerini toplar.
- Ek RSS beslemeleri: MEDIA_RSS_FEEDS="ad|url,ad|url" (yerel gazetelerin kendi RSS adresleri).
- Bluesky: BLUESKY_HANDLE ve BLUESKY_APP_PASSWORD verilirse arama yapar.
- X (Twitter), Instagram, Facebook: herkese açık ücretsiz arama API'si yok. X API ücretli paketle veya
  bir sosyal medya dinleme hizmetiyle bağlanır (sözleşme gerekir).
Geliştirme ortamında canlı TEST EDİLEMEDİ (ağ kısıtı); ilk çalıştırmada günlükleri kontrol edin.
"""
import email.utils
import html
import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.parse import quote_plus

import httpx

from .. import demo

GOOGLE_QUERIES = os.environ.get(
    "MEDIA_GOOGLE_QUERIES",
    '"Malatya Büyükşehir",Battalgazi Belediyesi,Yeşilyurt Belediyesi,MASKİ Malatya,'
    '"Sami Er" Malatya,"İlhan Geçit" Yeşilyurt,"Bayram Taşkın" Battalgazi',
).split(",")
GOOGLE_LOCALE = "hl=tr&gl=TR&ceid=TR:tr"
demo.apply("media.sources", globals())
UA = {"User-Agent": "3CityOS-media-monitor/0.1"}


def _date(s: str | None) -> datetime:
    try:
        return email.utils.parsedate_to_datetime(s).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", html.unescape(s)).strip()


def rss(url: str, outlet: str, source: str = "rss") -> list[dict]:
    r = httpx.get(url, timeout=15, headers=UA, follow_redirects=True)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src = it.find("source")
        out.append({"id": f"{source}:{link or title}"[:400], "source": source,
                    "outlet": (src.text if src is not None and src.text else outlet), "author": None, "url": link,
                    "title": title, "body": strip_html(it.findtext("description") or title),
                    "published_at": _date(it.findtext("pubDate"))})
    return out


def google_news() -> list[dict]:
    posts = []
    for q in GOOGLE_QUERIES:
        url = f"https://news.google.com/rss/search?q={quote_plus(q.strip())}+when:2d&{GOOGLE_LOCALE}"
        posts += rss(url, "Google Haberler", "google_news")
    return posts


def extra_feeds() -> list[dict]:
    posts = []
    for item in filter(None, os.environ.get("MEDIA_RSS_FEEDS", "").split(",")):
        name, _, url = item.partition("|")
        if url:
            posts += rss(url.strip(), name.strip())
    return posts


def bluesky() -> list[dict]:
    handle, pw = os.environ.get("BLUESKY_HANDLE"), os.environ.get("BLUESKY_APP_PASSWORD")
    if not handle or not pw:
        return []
    s = httpx.post("https://bsky.social/xrpc/com.atproto.server.createSession", timeout=15,
                   json={"identifier": handle, "password": pw}).json()
    h = {"Authorization": f"Bearer {s['accessJwt']}"}
    posts = []
    for q in ["Malatya belediye", "Battalgazi", "Yeşilyurt Malatya", "Sami Er", "İlhan Geçit", "Bayram Taşkın"]:
        r = httpx.get("https://bsky.social/xrpc/app.bsky.feed.searchPosts", headers=h, timeout=15,
                      params={"q": q, "lang": "tr", "limit": 50, "sort": "latest"})
        r.raise_for_status()
        for p in r.json().get("posts", []):
            rec = p.get("record", {})
            rkey = p["uri"].rsplit("/", 1)[-1]
            posts.append({"id": f"bluesky:{p['uri']}", "source": "bluesky", "outlet": "Bluesky",
                          "author": "@" + p["author"]["handle"], "url": f"https://bsky.app/profile/{p['author']['handle']}/post/{rkey}",
                          "title": None, "body": rec.get("text", ""),
                          "published_at": datetime.fromisoformat(rec.get("createdAt", "").replace("Z", "+00:00"))
                          if rec.get("createdAt") else datetime.now(timezone.utc)})
    return posts
