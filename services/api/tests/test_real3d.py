"""Gerçekçi 3B görünüm: karo paketi, Google görünümünün anahtarı ve aylık sınırı."""
import asyncio
import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from starlette.datastructures import QueryParams

from app import config
from app.routers import real3d

GEO = Path(__file__).resolve().parents[3] / "data/cities/nassau-ny/geo"


def ask(path, query=""):
    return asyncio.run(real3d.photo(path, SimpleNamespace(query_params=QueryParams(query))))


def upstream(monkeypatch, handler):
    monkeypatch.setattr(config, "GOOGLE_MAPS_API_KEY", "gizli-anahtar")
    monkeypatch.setattr(real3d, "_client", httpx.AsyncClient(base_url=real3d.GOOGLE, transport=httpx.MockTransport(handler)))


def test_package_matches_index():
    ix = json.loads((GEO / "3d/index.json").read_text())
    p = ix["places"]["Syosset"]
    tiles = [json.loads(gzip.open(GEO / f"3d/14_{x}_{y}.json.gz").read()) for x, y in p["tiles"]]
    assert sum(len(t["b"]) for t in tiles) == p["buildings"]
    assert sum(len(t["t"]) // 5 for t in tiles) == p["trees"]
    assert all(len(t["g"]) == 65 * 65 for t in tiles)
    for t in tiles:
        for _, ground, height, _, _, parts in t["b"]:
            assert parts and parts[0]
            # Çatı zeminin üstünde ve kayıtlı yükseklikte biter
            assert abs(max(z for part in parts for f in part for z in f[2::3]) - ground - height) <= 2


def test_index_without_package(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "GEO_DIR", str(tmp_path))
    monkeypatch.setattr(config, "GOOGLE_MAPS_API_KEY", "")
    assert real3d.index() == {"places": {}, "photo": {"enabled": False, "used": 0, "cap": config.GOOGLE_3D_MONTHLY_CAP}}


def test_photo_off_without_key(monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_MAPS_API_KEY", "")
    with pytest.raises(HTTPException) as e:
        ask(real3d.ROOT)
    assert e.value.status_code == 404


def test_photo_stops_at_cap(monkeypatch):
    calls = []
    upstream(monkeypatch, lambda r: calls.append(r) or httpx.Response(200, json={}))
    monkeypatch.setattr(real3d, "_take_root", lambda: False)
    with pytest.raises(HTTPException) as e:
        ask(real3d.ROOT)
    assert e.value.status_code == 429 and not calls


def test_photo_key_stays_on_server(monkeypatch):
    seen = []

    def google(r):
        seen.append(r)
        return httpx.Response(200, content=b"glb", headers={"content-type": "model/gltf-binary", "cache-control": "private, max-age=60"})
    upstream(monkeypatch, google)
    r = ask("v1/3dtiles/datasets/a/b.glb", "session=s1&key=baska")
    assert seen[0].headers["x-goog-api-key"] == "gizli-anahtar" and str(seen[0].url).endswith("b.glb?session=s1")
    assert r.headers["cache-control"] == "private, max-age=60" and "gizli" not in str(dict(r.headers))


@pytest.mark.parametrize("path", ["v1/createSession", "v1/3dtiles/../createSession", "maps/api/geocode/json"])
def test_photo_only_3d_tiles(monkeypatch, path):
    upstream(monkeypatch, lambda r: pytest.fail("Google'a istek gitmemeli"))
    with pytest.raises(HTTPException) as e:
        ask(path)
    assert e.value.status_code == 404
