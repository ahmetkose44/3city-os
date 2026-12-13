"""Kimlik ve yetki.

GELİŞTİRME MODU: Kullanıcı, kiracı ve rol HTTP başlıklarından okunur (X-User, X-Tenant, X-Role).
Üretimde bu katman Keycloak (OIDC) jetonunu doğrular ve OPA ile ABAC kuralı uygular.
Arayüz değişmez: Identity nesnesi aynı kalır.
"""
from dataclasses import dataclass

from fastapi import Header, HTTPException

from . import config

ROLES = {
    "baskan": "Belediye Başkanı",
    "kom": "KOM operatörü",
    "amir": "Vardiya amiri",
    "itfaiye": "İtfaiye amiri",
    "su": "Su idaresi (MASKİ)",
    "cevre": "Çevre birimi",
    "sosyal": "Sosyal hizmetler uzmanı",
    "ekip": "Saha ekibi (telefon uygulaması)",
}
APPROVER_ROLES = {"amir", "baskan"}


@dataclass(frozen=True)
class Identity:
    user: str
    tenant: str
    role: str

    @property
    def is_metro(self) -> bool:
        return self.tenant == config.METRO

    @property
    def can_approve(self) -> bool:
        return self.role in APPROVER_ROLES


def identity(
    x_user: str = Header(default="demo.kullanici"),
    x_tenant: str = Header(default=config.METRO),
    x_role: str = Header(default="kom"),
) -> Identity:
    if x_tenant not in config.TENANTS:
        raise HTTPException(400, f"Bilinmeyen kiracı: {x_tenant}")
    if x_role not in ROLES:
        raise HTTPException(400, f"Bilinmeyen rol: {x_role}")
    return Identity(user=x_user.strip() or "demo.kullanici", tenant=x_tenant, role=x_role)
