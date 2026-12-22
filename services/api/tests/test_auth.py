"""OIDC kipinde jeton doğrulama ve kimlik çıkarımı."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from app import auth, config

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _FakeJwks:
    def get_signing_key_from_jwt(self, token):
        return type("K", (), {"key": KEY.public_key()})()


@pytest.fixture(autouse=True)
def oidc(monkeypatch):
    monkeypatch.setattr(config, "AUTH_MODE", "oidc")
    monkeypatch.setattr(auth, "_jwks", _FakeJwks())


def token(**over):
    now = int(time.time())
    c = {"iss": config.OIDC_ISSUER, "azp": config.OIDC_CLIENT_ID, "iat": now, "exp": now + 300,
         "preferred_username": "ayse", "groups": ["/malatya-bb"], "realm_access": {"roles": ["kom", "amir", "offline_access"]}}
    c.update(over)
    return jwt.encode(c, KEY, algorithm="RS256")


def ident(tok, tenant=None, role=None):
    return auth.identity(x_user=None, x_tenant=tenant, x_role=role, authorization=f"Bearer {tok}")


def test_valid_token_picks_highest_role_and_home_tenant():
    me = ident(token())
    assert (me.user, me.tenant, me.role) == ("ayse", "malatya-bb", "amir")


def test_header_cannot_grant_missing_role():
    assert ident(token(), role="kom").role == "kom"
    with pytest.raises(HTTPException) as e:
        ident(token(), role="baskan")
    assert e.value.status_code == 403


def test_district_user_cannot_switch_tenant_metro_can():
    d = token(groups=["/battalgazi"])
    assert ident(d).tenant == "battalgazi"
    with pytest.raises(HTTPException) as e:
        ident(d, tenant="yesilyurt")
    assert e.value.status_code == 403
    assert ident(token(), tenant="yesilyurt").tenant == "yesilyurt"


def test_rejects_expired_wrong_client_wrong_issuer_and_missing():
    for bad in (token(exp=int(time.time()) - 120), token(azp="baska-uygulama"), token(iss="http://kotu/realms/x")):
        with pytest.raises(HTTPException) as e:
            ident(bad)
        assert e.value.status_code == 401
    with pytest.raises(HTTPException) as e:
        auth.identity(x_user="x", x_tenant="malatya-bb", x_role="baskan", authorization=None)
    assert e.value.status_code == 401  # oidc kipinde başlıkla kimlik taklidi olmaz


def test_account_without_group_or_role_is_refused():
    for bad in (token(groups=[]), token(realm_access={"roles": ["offline_access"]})):
        with pytest.raises(HTTPException) as e:
            ident(bad)
        assert e.value.status_code == 403


def test_field_team_username_is_uppercased():
    me = ident(token(preferred_username="ek-su-1", realm_access={"roles": ["ekip"]}))
    assert (me.user, me.role) == ("EK-SU-1", "ekip")
