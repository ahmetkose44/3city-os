"""API kodundaki Türkçe metinleri çıkarır, İngilizce sözlükte (apps/web/src/i18n/en.json) eksik olanları listeler.
   python scripts/i18n/extract_api.py
f-string içindeki ifadeler sözlük anahtarında {0}, {1} olur. Gösterim verisi (app/demo) taranmaz."""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "services/api/app"
TR = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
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


def strings(tree):
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, DEFS) and ast.get_docstring(n) is not None:
            skip.add(id(n.body[0].value))
        elif isinstance(n, ast.Call) and (getattr(n.func, "id", None) or getattr(n.func, "attr", None)) in LOG:
            skip.update(id(m) for m in ast.walk(n))
        elif isinstance(n, ast.JoinedStr):
            skip.update(id(v) for v in n.values if isinstance(v, ast.Constant))
    for n in ast.walk(tree):
        s = None if id(n) in skip else key(n)
        if s and TR.search(s) and not re.search(r"\b(SELECT|INSERT|UPDATE)\b", s):
            yield s.strip()


known = json.loads((ROOT / "apps/web/src/i18n/en.json").read_text(encoding="utf-8"))
missing = {}
for f in sorted(APP.rglob("*.py")):
    if "demo" not in f.parts:
        for s in strings(ast.parse(f.read_text(encoding="utf-8"))):
            if s not in known:
                missing.setdefault(s, f.relative_to(APP))
for s, f in missing.items():
    print(f"{f}\t{s!r}")
print(f"{len(missing)} eksik", file=sys.stderr)
