"""OASIS CAP 1.2 (Common Alerting Protocol) iletisi üretir."""
from datetime import datetime, timezone
from xml.sax.saxutils import escape

EVENT_CATEGORY = {"earthquake": "Geo", "air": "Env", "water_outage": "Infra", "fire": "Fire", "flood": "Met", "other": "Other"}
EVENT_EN = {"earthquake": "Earthquake", "air": "Air quality", "water_outage": "Water outage", "fire": "Fire",
            "flood": "Flood", "other": "Public notice"}
LANG = {"tr": "tr-TR", "en": "en-US"}
EVENT_TR = {"earthquake": "Deprem", "air": "Hava kirliliği", "water_outage": "Su kesintisi", "fire": "Yangın",
            "flood": "Sel", "other": "Duyuru"}


def build(alert_id: str, sender: str, event: str, severity: str, headline: str, body: str,
          area_desc: str, polygons: list[str] | None = None, sent: datetime | None = None, locale: str = "tr") -> str:
    sent = (sent or datetime.now(timezone.utc)).replace(microsecond=0).isoformat()
    polys = "".join(f"<polygon>{escape(p)}</polygon>" for p in (polygons or []))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">'
        f"<identifier>{escape(alert_id)}</identifier><sender>{escape(sender)}</sender><sent>{sent}</sent>"
        "<status>Actual</status><msgType>Alert</msgType><scope>Public</scope>"
        f"<info><language>{LANG.get(locale, locale)}</language><category>{EVENT_CATEGORY.get(event, 'Other')}</category>"
        f"<event>{escape((EVENT_TR if locale == 'tr' else EVENT_EN).get(event, event))}</event><urgency>Immediate</urgency>"
        f"<severity>{escape(severity)}</severity><certainty>Observed</certainty>"
        f"<headline>{escape(headline)}</headline><description>{escape(body)}</description>"
        f"<area><areaDesc>{escape(area_desc)}</areaDesc>{polys}</area></info></alert>"
    )
