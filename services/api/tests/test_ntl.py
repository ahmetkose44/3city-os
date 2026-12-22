"""Gece ışığı: HDF5 okuma (gerçek dosya yapısının aynısı), hücre ortalaması ve kesinti kuralları."""
import os
from datetime import date, timedelta

import numpy as np
import pytest

h5py = pytest.importorskip("h5py")

from app.ntl import analyze as A  # noqa: E402
from app.ntl import blackmarble as bm  # noqa: E402

NAME = "VJ146A2.A2026345.h21v05.002.2026353083233.h5"
MALATYA = (38.20, 38.30, 38.40, 38.40)


def _fake(path, rad, qf, snow=None):
    """NASA'nın VJ146A2 v002 dosyasıyla aynı yol, tür ve dolgu değerleri."""
    with h5py.File(path, "w") as f:
        g = f.create_group("HDFEOS/GRIDS/VIIRS_Grid_DNB_2d/Data Fields")
        d = g.create_dataset("DNB_BRDF-Corrected_NTL", data=rad.astype("float32"))
        d.attrs["_FillValue"] = np.array([-999.9], dtype="float32")
        d.attrs["scale_factor"] = np.array([1.0])
        q = g.create_dataset("Mandatory_Quality_Flag", data=qf.astype("uint8"))
        q.attrs["_FillValue"] = np.array([255], dtype="uint8")
        g.create_dataset("Snow_Flag", data=(snow if snow is not None else np.zeros_like(qf)).astype("uint8"))


def test_tile_and_date():
    assert bm.tile_of(NAME) == (21, 5)
    assert bm.night_of(NAME) == date(2026, 12, 11)
    assert bm.tiles_for_bbox((37.8, 38.0, 38.95, 38.75)) == ["h21v05"]


def test_window_pixel_centres():
    win = bm.window((21, 5), MALATYA)
    r0, r1, c0, c1 = win
    assert (c0, r0) == (int((38.20 - 30) * 240), int((40 - 38.40) * 240))
    lon, lat = bm.pixel_centres((21, 5), win)
    assert len(lon) == (r1 - r0) * (c1 - c0)
    assert lon.min() > 38.20 - 1 / 240 and lat.max() < 38.40 + 1 / 240


def test_read_masks_fill_and_poor_quality(tmp_path):
    rad = np.full((2400, 2400), 20.0)
    qf = np.zeros((2400, 2400))
    r0, r1, c0, c1 = bm.window((21, 5), MALATYA)
    rad[r0, c0] = -999.9            # dolgu
    qf[r0, c0 + 1] = 255            # veri yok
    qf[r0, c0 + 2] = 2              # zayıf kalite
    p = tmp_path / NAME
    _fake(p, rad, qf)
    d = bm.read(str(p), NAME, MALATYA)
    assert d["good"].sum() == len(d["rad"]) - 3
    assert np.nanmean(d["rad"]) == pytest.approx(20.0)


def test_aggregate():
    idx = np.array([0, 0, 1, 1, -1])
    rad = np.array([10.0, np.nan, 4.0, 6.0, 99.0])
    good = ~np.isnan(rad)
    out = {s["cell_id"]: s for s in bm.aggregate(idx, rad, good, np.zeros(5, bool), ["a", "b"])}
    assert out["a"]["radiance"] == 10.0 and out["a"]["valid_frac"] == 0.5
    assert out["b"]["radiance"] == 5.0 and out["b"]["pixels"] == 2


def _hist(vals, valid=0.9, product="VJ146A2"):
    d0 = date(2026, 11, 1)
    return [{"night": (d0 + timedelta(days=i)).isoformat(), "product": product, "radiance": v,
             "valid_frac": valid, "snow_frac": 0} for i, v in enumerate(vals)]


def test_assess_outage_drop_normal():
    assert A.assess(_hist([30] * 10 + [10]))["status"] == "olasi_kesinti"
    assert A.assess(_hist([30] * 10 + [20]))["status"] == "dusus"
    assert A.assess(_hist([30] * 10 + [29]))["status"] == "normal"


def test_assess_needs_clear_sky_and_history():
    h = _hist([30] * 10)
    h.append({**_hist([5])[0], "night": "2026-11-11", "valid_frac": 0.3})
    assert A.assess(h)["status"] == "bulutlu"
    assert A.assess(_hist([30, 30, 5]))["status"] == "veri_az"           # 5 iyi gece yok
    assert A.assess(_hist([2] * 10 + [0.5]))["status"] == "karanlik"     # karanlık kırsal hücre


def test_best_satellite_per_night():
    a = _hist([30] * 10 + [10], valid=0.4, product="VNP46A2_NRT")
    b = _hist([30] * 10 + [29], valid=0.9, product="VJ146A2_NRT")
    r = A.assess(a + b)
    assert r["status"] == "normal" and r["product"] == "VJ146A2_NRT"


@pytest.mark.skipif(not os.environ.get("NTL_SAMPLE"), reason="gerçek NASA dosyası verilmedi (NTL_SAMPLE)")
def test_real_sample():
    p = os.environ["NTL_SAMPLE"]
    name = os.path.basename(p).split("-", 1)[-1]
    h, v = bm.tile_of(name)
    lon0, lat0 = -180 + h * 10, 90 - v * 10
    d = bm.read(p, name, (lon0 + 1, lat0 - 2, lon0 + 2, lat0 - 1))
    assert len(d["rad"]) == 240 * 240
    assert np.all(np.isnan(d["rad"][~d["good"]]))


def _client_with(monkeypatch, handler):
    import httpx

    from app import config
    from app.ntl import client
    monkeypatch.setattr(config, "EARTHDATA_TOKEN", "jeton-123456")
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    return client


def test_download_archive_redirect_keeps_token_on_nasa_only(monkeypatch):
    import httpx
    seen = []

    def h(req):
        seen.append((req.url.host, req.headers.get("authorization")))
        if req.url.host.endswith("earthdatacloud.nasa.gov"):
            return httpx.Response(303, headers={"location": "https://d1.cloudfront.net/x.h5?sig=1"})
        return httpx.Response(200, content=b"\x89HDF\r\n\x1a\n" + b"0" * 10)
    client = _client_with(monkeypatch, h)
    p = client.download("https://data.laadsdaac.earthdatacloud.nasa.gov/a/VNP46A2.A2026300.h21v05.002.h5")
    os.unlink(p)
    assert seen[0][1] == "Bearer jeton-123456" and seen[1] == ("d1.cloudfront.net", None)


def test_download_licence_redirect(monkeypatch):
    import httpx

    def h(req):
        if req.url.host.startswith("nrt3"):
            return httpx.Response(303, headers={"location": "https://urs.earthdata.nasa.gov/profiles/licenses/LANCE?x=1"})
        return httpx.Response(401)
    client = _client_with(monkeypatch, h)
    with pytest.raises(client.LicenseError) as e:
        client.download("https://nrt3.modaps.eosdis.nasa.gov/archive/x/VJ146A2_NRT.A2026355.h21v05.002.h5")
    assert e.value.host.startswith("nrt3") and e.value.link.endswith("/profiles/licenses/LANCE")


def test_download_login_refused(monkeypatch):
    import httpx

    def h(req):
        if req.url.host.startswith("nrt3"):
            return httpx.Response(303, headers={"location": "https://urs.earthdata.nasa.gov/oauth/authorize?client_id=x"})
        return httpx.Response(401)
    client = _client_with(monkeypatch, h)
    with pytest.raises(client.AuthError, match="Earthdata girişi"):
        client.download("https://nrt3.modaps.eosdis.nasa.gov/archive/x/VJ146A2_NRT.A2026355.h21v05.002.h5")
