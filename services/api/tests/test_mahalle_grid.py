import json
import os


def test_slug_and_contacts(tmp_path, monkeypatch):
    from app.grid import mahalle
    assert mahalle.slug("BAHRİ (ERENLİ)") == "BAHRI"
    assert mahalle.slug("B. HÜSEYİNBEY") == "B-HUSEYINBEY"
    assert mahalle.slug("ŞEYH BAYRAM") == "SEYH-BAYRAM"
    p = tmp_path / "c.csv"
    p.write_text("ilce,mahalle,telefon,kaynak,tarih\nBattalgazi,ADAGÖREN,0532 000 00 00,https://x,2026-12-21\n", encoding="utf-8")
    monkeypatch.setenv("MUHTAR_CONTACTS_FILE", str(p))
    assert mahalle.load_contacts() == {("bg", "ADAGOREN"): ("0532 000 00 00", "https://x", "2026-12-21")}
    monkeypatch.setenv("MUHTAR_CONTACTS_FILE", str(tmp_path / "yok.csv"))
    assert mahalle.load_contacts() == {}


def test_mahalle_grid_file_has_sources_and_no_phones():
    p = os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "geo", "mahalle_grid.json")
    d = json.load(open(p, encoding="utf-8"))
    rows = d["mahalleler"]
    assert len(rows) == 186
    assert all(r["muhtar"] and r["kaynak"].startswith("https://") and r["kaynak_tarihi"] for r in rows)
    assert "telefon" not in json.dumps(d, ensure_ascii=False)          # telefonlar depoya girmez
    assert sum(1 for r in rows if r["geom"]) == 185
