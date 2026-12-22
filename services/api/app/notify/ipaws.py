"""FEMA IPAWS-OPEN ağ geçidi (ABD şehir paketleri, alerts.gateway = "ipaws").

IPAWS, CAP 1.2'yi "IPAWS profili" ile ister: <code>IPAWSv1.0</code>, COG kimliği gönderici olarak, en az bir
<geocode> (SAME/FIPS) ve WEA için kısa metin. Gönderim FEMA'nın SOAP servisine, FEMA'nın verdiği COG kimliği ve
istemci sertifikasıyla yapılır. Bu sürüm iletiyi hazırlar ve doğrular; gönderim kapalıdır, çünkü:
  - COG kimliği ve sertifika ancak FEMA ile yapılan anlaşmadan sonra (MOA) verilir,
  - ilk deneme FEMA'nın test ortamında (TDL) yapılmalıdır.
IPAWS_COG_ID ve IPAWS_CERT_FILE verilmeden hiçbir şey gönderilmez; uyarılar kendi kanallarımızdan (SMS, push,
e-posta) gitmeye devam eder.
"""
import os
from xml.sax.saxutils import escape

COG_ID = os.environ.get("IPAWS_COG_ID", "").strip()
CERT_FILE = os.environ.get("IPAWS_CERT_FILE", "").strip()
FIPS = [c.strip() for c in os.environ.get("IPAWS_SAME_CODES", "036059").split(",") if c.strip()]   # Nassau County, NY


def configured() -> bool:
    return bool(COG_ID and CERT_FILE and os.path.exists(CERT_FILE))


def profile(cap_xml: str, wea_text: str | None = None) -> str:
    """Hazır CAP iletisine IPAWS profil alanlarını ekler."""
    code = "<code>IPAWSv1.0</code>"
    x = cap_xml.replace("<scope>Public</scope>", "<scope>Public</scope>" + code, 1)
    params = ""
    if wea_text:
        params += f"<parameter><valueName>CMAMtext</valueName><value>{escape(wea_text[:90])}</value></parameter>"
    geos = "".join(f"<geocode><valueName>SAME</valueName><value>{escape(c)}</value></geocode>" for c in FIPS)
    x = x.replace("</area>", geos + "</area>", 1)
    if params:
        x = x.replace("<area>", params + "<area>", 1)
    return x


def submit(cap_xml: str) -> dict:
    if not configured():
        return {"ok": False, "status": "not_configured",
                "note": "IPAWS kapalı: FEMA COG kimliği ve sertifikası girilmedi (IPAWS_COG_ID, IPAWS_CERT_FILE)."}
    return {"ok": False, "status": "not_implemented",
            "note": "IPAWS-OPEN SOAP gönderimi FEMA test ortamında (TDL) doğrulanınca açılacak."}
