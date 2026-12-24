"""API kodundaki Türkçe metinleri çıkarır, İngilizce sözlükte (apps/web/src/i18n/en.json) eksik olanları listeler.
   python scripts/i18n/extract_api.py
f-string içindeki ifadeler sözlük anahtarında {0}, {1} olur. Gösterim verisi (app/demo) taranmaz."""
import ast
import json
import os
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "services/api/app"
TR = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
os.environ["CITY"] = "nassau-ny"
sys.path.insert(0, str(ROOT / "services/api"))
from app.demo.nassau import OVERRIDES  # noqa: E402

LOG = {"print", "info", "warning", "error", "exception", "debug"}
DEFS = (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)


def key(n) -> str | None:
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        out, i = "", 0
        for v in n.values:
            if isinstance(v, ast.Constant):
                out += v.value
            else:
                out, i = out + "{%d}" % i, i + 1
        return out
    return None


def overridden(f: Path) -> set[str]:
    """Bu modülde Nassau gösterim verisinin yerine kendi değerini koyduğu sabitler (demo.apply)."""
    return set(OVERRIDES.get(".".join(f.relative_to(APP).with_suffix("").parts), {}))


def strings(tree, every=False, replaced=frozenset()):
    skip = set()
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        names = {m.id for t in targets for m in ast.walk(t) if isinstance(m, ast.Name)}
        if names and names <= replaced | {"KEYWORDS", "URGENT"}:      # son ikisi gelen ihbar metnini okuyan anahtar sözcükler
            skip.update(id(m) for m in ast.walk(n))
    for n in ast.walk(tree):
        if isinstance(n, DEFS) and ast.get_docstring(n) is not None:
            skip.add(id(n.body[0].value))
        elif isinstance(n, ast.Call) and (getattr(n.func, "id", None) or getattr(n.func, "attr", None)) in LOG:
            skip.update(id(m) for m in ast.walk(n))
        elif isinstance(n, ast.Call) and getattr(n.func, "attr", None) == "say":      # city.say(tr, en): Türkçesi yalnız Malatya'da çıkar
            skip.update(id(m) for m in ast.walk(n.args[0]))
        elif isinstance(n, ast.JoinedStr):
            skip.update(id(v) for v in n.values if isinstance(v, ast.Constant))
    for n in ast.walk(tree):
        s = None if id(n) in skip else key(n)
        if s and (every or TR.search(s) or turkish(s)) and not re.search(r"\b(SELECT|INSERT|UPDATE)\b", s):
            yield s.strip()


def words(s: str) -> list[str]:
    return re.findall(r"[^\W\d_]{3,}", re.sub(r"\{\w+\}", " ", s).lower())


# Türkçe harf taşımayan sözcükler ("veri yok"): anahtarlarda geçip çevirilerde geçmeyen her sözcük Türkçedir (vocab.cjs ile aynı)
known, spanish = (json.loads((ROOT / f"apps/web/src/i18n/{x}.json").read_text(encoding="utf-8")) for x in ("en", "es"))
_other = {w for d in (known, spanish) for v in d.values() for w in words(v)}
VOCAB = {w for k in known for w in words(k)} - _other - set((ROOT / "scripts/i18n/not_turkish.txt").read_text().split())
# Yalnız Malatya paketinde ya da makinede kalan metinler: gerekçesiyle listelenir
IGNORE = {re.split(r"\s{3,}#", x)[0].replace("\\n", "\n") for x in (ROOT / "scripts/i18n/server_only.txt").read_text(encoding="utf-8").splitlines() if not x.startswith("#")}


def turkish(s: str) -> bool:
    return bool(re.search(r"[ğışİŞĞ]", s)) or any(w in VOCAB for w in words(s))


CODE = re.compile(r"[\w.\-/:^$|()*]*[_/|:][\w.\-/:^$|()*{}]*")       # alan adı, adres, desen: ekrana yazılmaz
missing = {}
# Türkçe ihbar metnindeki anahtar sözcükler, 153 benzetimi ve duygu sözlüğü: girdiyi okur, ekrana yazmaz
READS_TURKISH = {"intake/simulate.py", "env/heat.py"}
for f in sorted(APP.rglob("*.py")):
    if "demo" not in f.parts and str(f.relative_to(APP)) not in READS_TURKISH:
        for s in strings(ast.parse(f.read_text(encoding="utf-8")), replaced=overridden(f)):
            if s not in known and s not in IGNORE and not CODE.fullmatch(s):
                missing.setdefault(s, f.relative_to(APP))


def leaves(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from leaves(v)
    elif isinstance(x, list):
        for v in x:
            yield from leaves(v)
    elif isinstance(x, str):
        yield x


# Nassau verisi: gösterim kayıtları, şehir paketi ve harita dosyalarındaki adlar baştan İngilizce olmalı
found = [(s, "demo/nassau.py") for s in strings(ast.parse((APP / "demo/nassau.py").read_text(encoding="utf-8")), every=True)]
found += [(s, "nassau-ny/city.toml") for s in leaves(tomllib.loads((APP / "cities/nassau-ny/city.toml").read_text(encoding="utf-8")))]
for f in (ROOT / "data/cities/nassau-ny/geo").glob("*.geojson"):
    found += [(str(v), f.name) for x in json.loads(f.read_text(encoding="utf-8")).get("features", []) for k, v in x["properties"].items() if k in ("n", "name")]
for s, f in found:
    if s not in known and s not in IGNORE and turkish(s):
        missing.setdefault(s, f)
# Kayıt kodları ("EK-GC-FEN"): Türkçe kısaltmanın karşılığı codes.json'da olmalı; İngilizce ya da evrensel olanlar burada
CODES = json.loads((ROOT / "apps/web/src/i18n/codes.json").read_text(encoding="utf-8"))
ENGLISH_CODES = set("""AP CM CO DMA GC GRD GTFS HM IPAWS LB NGSI NH OB PRM RT RW SHA URG UTF WWW ADS ITS ISO GMT UTC API HTTP CC BY
                       JSON LD CAP SAME EAS RSS FAA NASR USGS NWS NOAA FEMA""".split())
for f in sorted(APP.rglob("*.py")):
    src = f.read_text(encoding="utf-8")
    found_codes = set(re.findall(r"""["'`:]([A-Z]{2,5})-(?=[\dA-Z{"'%])""", src))
    if f.name == "nassau.py":   # ekip birimleri: ("FEN", "Highways", …)
        found_codes |= {u for u in re.findall(r'\("([A-Z]{2,5})", "', src)} | set(re.findall(r"""-([A-Z]{2,5})\d?["']""", src))
    for c in found_codes - CODES.keys() - ENGLISH_CODES:
        missing.setdefault(f"{c}-", f"{f.relative_to(APP)} (codes.json)")
for s, f in missing.items():
    print(f"{f}\t{s!r}")
print(f"{len(missing)} eksik", file=sys.stderr)
sys.exit(1 if missing else 0)
