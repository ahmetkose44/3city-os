"""Açık kaynak medya takibi: yerel haber ve sosyal medyada belediyelerle ilgili güncel paylaşımlar."""
from fastapi import APIRouter, Query

from .common import Ident, Identity, tenant_tx

router = APIRouter(prefix="/api/v1/media", tags=["media"])


@router.get("")
def posts(hours: int = Query(48, le=24 * 30), topic: str | None = None, mayor: bool = False, me: Identity = Ident):
    with tenant_tx(me.tenant) as c:
        rows = c.execute("""
            SELECT id, source, outlet, author, url, title, body, published_at, keywords, tenants, topic, sentiment,
                   mentions_mayor, is_mock FROM media_post
            WHERE published_at > now() - make_interval(hours => %(h)s)
              AND (%(topic)s::text IS NULL OR topic = %(topic)s) AND (NOT %(mayor)s OR mentions_mayor)
            ORDER BY published_at DESC LIMIT 200""", {"h": hours, "topic": topic, "mayor": mayor}).fetchall()
        stats = c.execute("""
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE sentiment > 0.2) AS positive,
                   count(*) FILTER (WHERE sentiment < -0.2) AS negative,
                   count(*) FILTER (WHERE mentions_mayor) AS mayor,
                   round(avg(sentiment)::numeric, 2) AS avg_sentiment
            FROM media_post WHERE published_at > now() - make_interval(hours => %s)""", (hours,)).fetchone()
        topics = c.execute("""
            SELECT coalesce(topic, 'diger') AS topic, count(*) AS n, round(avg(sentiment)::numeric, 2) AS sentiment
            FROM media_post WHERE published_at > now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 2 DESC""",
                           (hours,)).fetchall()
        hourly = c.execute("""
            SELECT time_bucket('3 hours', published_at) AS t, count(*) AS n,
                   count(*) FILTER (WHERE sentiment < -0.2) AS neg FROM media_post
            WHERE published_at > now() - make_interval(hours => %s) GROUP BY 1 ORDER BY 1""", (hours,)).fetchall()
    return {"posts": rows, "stats": stats, "topics": topics, "timeline": hourly,
            "method": "Kural tabanlı Türkçe konu ve duygu analizi (kaba); Türkçe BERT / yerel LLM ile değiştirilecek",
            "sources": "Google Haberler RSS, yerel gazete RSS beslemeleri, Bluesky. X/Instagram/Facebook ücretli API veya "
                       "sosyal medya dinleme hizmeti ile bağlanacak."}
