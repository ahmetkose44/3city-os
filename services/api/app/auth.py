"""Kimlik ve yetki.

İki kip (AUTH_MODE):
- dev: Kullanıcı, kiracı ve rol HTTP başlıklarından okunur (X-User, X-Tenant, X-Role). Yalnız geliştirme ve gösterim.
- oidc: Keycloak erişim jetonu (Authorization: Bearer) imzası, süresi, yayıncısı ve istemcisiyle doğrulanır.
  Kullanıcı = preferred_username, belediye = groups içindeki kiracı kodu, roller = realm_access.roles.
  Kullanıcı birden fazla role sahipse X-Role ile hangisiyle çalıştığını seçebilir, sahip olmadığı rolü seçemez.
  Büyükşehir kullanıcısı ilçe görünümüne X-Tenant ile geçebilir; ilçe kullanıcısı yalnız kendi belediyesini görür.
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


# Birden fazla rolü olan kullanıcıda X-Role yoksa en yetkili rol seçilir
ROLE_PRIORITY = ["baskan", "amir", "kom", "itfaiye", "su", "cevre", "sosyal", "ekip"]

_jwks = None


def _jwk_client():
    global _jwks
    if _jwks is None:
        import jwt
        _jwks = jwt.PyJWKClient(config.OIDC_JWKS_URL, cache_keys=True, lifespan=600)
    return _jwks


def decode_token(token: str) -> dict:
    """Jetonu doğrular, içeriğini döner. Geçersizse 401."""
    import jwt
    try:
        key = _jwk_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256", "ES256", "PS256"], issuer=config.OIDC_ISSUER,
                            options={"verify_aud": False, "require": ["exp", "iat", "iss"]}, leeway=30)
    except jwt.PyJWKClientError as e:
        raise HTTPException(503, f"Kimlik sunucusuna ulaşılamadı: {e}") from e
    except jwt.InvalidTokenError as e:
        raise HTTPException(401, f"Geçersiz veya süresi dolmuş oturum: {e}",
                            headers={"WWW-Authenticate": "Bearer"}) from e
    # Keycloak erişim jetonunda aud varsayılan olarak "account"tır; istemci azp ile denetlenir
    if claims.get("azp") != config.OIDC_CLIENT_ID:
        raise HTTPException(401, "Jeton bu uygulama için verilmemiş", headers={"WWW-Authenticate": "Bearer"})
    return claims


def identity_from_claims(claims: dict, want_tenant: str | None, want_role: str | None) -> Identity:
    user = str(claims.get("preferred_username") or claims.get("sub") or "").strip()
    groups = [str(g).strip("/").split("/")[-1] for g in claims.get("groups") or []]
    home = next((g for g in groups if g in config.TENANTS), None)
    if not user or not home:
        raise HTTPException(403, "Hesabınız bir belediyeye bağlı değil (Keycloak grubu eksik)")
    roles = [r for r in ROLE_PRIORITY if r in set((claims.get("realm_access") or {}).get("roles") or [])]
    if not roles:
        raise HTTPException(403, "Hesabınıza 3City rolü atanmamış")
    if want_role and want_role not in roles:
        raise HTTPException(403, f"Bu rol hesabınızda yok: {ROLES.get(want_role, want_role)}")
    role = want_role or roles[0]
    tenant = want_tenant or home
    if tenant not in config.TENANTS:
        raise HTTPException(400, f"Bilinmeyen kiracı: {tenant}")
    if tenant != home and home != config.METRO:
        raise HTTPException(403, "Yalnız kendi belediyenizin verisini görebilirsiniz")
    if role == "ekip":  # Keycloak kullanıcı adını küçük harfe çevirir; ekip kodu büyük harf
        user = user.upper()
    return Identity(user=user, tenant=tenant, role=role)


def bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Oturum açmanız gerekiyor", headers={"WWW-Authenticate": "Bearer"})
    return authorization.split(" ", 1)[1].strip()


def identity(
    x_user: str | None = Header(default=None),
    x_tenant: str | None = Header(default=None),
    x_role: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> Identity:
    if config.AUTH_MODE == "oidc":
        return identity_from_claims(decode_token(bearer(authorization)), x_tenant, x_role)
    x_user, x_tenant, x_role = x_user or "demo.kullanici", x_tenant or config.METRO, x_role or "kom"
    if x_tenant not in config.TENANTS:
        raise HTTPException(400, f"Bilinmeyen kiracı: {x_tenant}")
    if x_role not in ROLES:
        raise HTTPException(400, f"Bilinmeyen rol: {x_role}")
    return Identity(user=x_user.strip() or "demo.kullanici", tenant=x_tenant, role=x_role)
