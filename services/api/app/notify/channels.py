"""Gönderim kanalları. Sağlayıcı ortam değişkeniyle seçilir; varsayılanlar geliştirme içindir.

SMS_PROVIDER   = log (varsayılan, yalnızca kayıt) | http (genel SMS ağ geçidi, ör. Netgsm / İleti Merkezi)
PUSH_PROVIDER  = log (varsayılan) | fcm (Firebase Cloud Messaging HTTP v1, belediye uygulaması)
EMAIL_PROVIDER = smtp (varsayılan; docker'da Mailpit yakalar, http://localhost:8025) | log

Gerçek SMS/push sağlayıcısı belediyenin sözleşmesine göre seçilecek; 'http' ve 'fcm' iskelettir ve
kimlik bilgisi verilmeden çalışmaz. Bu sürümde canlı sağlayıcıyla TEST EDİLMEDİ.
"""
import os
import smtplib
import uuid
from email.message import EmailMessage

import httpx


class Result(dict):
    pass


def _log(channel: str, to: str, text: str) -> Result:
    print(f"[{channel}] → {to}: {text[:80]}")
    return Result(status="sent", provider="log", ref=f"log-{uuid.uuid4().hex[:10]}")


def send_sms(phone: str, text: str) -> Result:
    provider = os.environ.get("SMS_PROVIDER", "log")
    if provider == "log":
        return _log("sms", phone, text)
    if provider == "http":
        # Genel HTTP SMS ağ geçidi: SMS_HTTP_URL'e JSON gönderir. Sağlayıcı seçilince ona göre uyarlanacak.
        r = httpx.post(os.environ["SMS_HTTP_URL"], timeout=10, json={
            "username": os.environ.get("SMS_USER"), "password": os.environ.get("SMS_PASSWORD"),
            "header": os.environ.get("SMS_HEADER", "MALATYA BB"), "to": phone, "message": text})
        r.raise_for_status()
        return Result(status="sent", provider="http", ref=r.text[:60])
    raise ValueError(f"Bilinmeyen SMS_PROVIDER: {provider}")


def send_push(token: str, title: str, body: str) -> Result:
    provider = os.environ.get("PUSH_PROVIDER", "log")
    if provider == "log":
        return _log("push", token, f"{title}: {body}")
    if provider == "fcm":
        # FCM HTTP v1: FCM_PROJECT_ID ve FCM_ACCESS_TOKEN (servis hesabından alınır) gerekir.
        r = httpx.post(f"https://fcm.googleapis.com/v1/projects/{os.environ['FCM_PROJECT_ID']}/messages:send",
                       headers={"Authorization": f"Bearer {os.environ['FCM_ACCESS_TOKEN']}"}, timeout=10,
                       json={"message": {"token": token, "notification": {"title": title, "body": body},
                                         "android": {"priority": "high"}}})
        r.raise_for_status()
        return Result(status="sent", provider="fcm", ref=r.json().get("name", ""))
    raise ValueError(f"Bilinmeyen PUSH_PROVIDER: {provider}")


def send_email(to: str, subject: str, text: str) -> Result:
    provider = os.environ.get("EMAIL_PROVIDER", "smtp")
    if provider == "log":
        return _log("email", to, subject)
    msg = EmailMessage()
    msg["From"] = os.environ.get("SMTP_FROM", "uyari@3city.local")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    with smtplib.SMTP(os.environ.get("SMTP_HOST", "localhost"), int(os.environ.get("SMTP_PORT", "1025")), timeout=10) as s:
        if os.environ.get("SMTP_USER"):
            s.starttls()
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(msg)
    return Result(status="sent", provider="smtp", ref=msg.get("Message-ID", ""))
