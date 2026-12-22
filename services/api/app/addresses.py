"""Adres araması: paketteki addresses.json.gz yerel veritabanına yüklenir, arama dış servise gitmez."""
import re
import unicodedata

# ABD posta kısaltmaları; "St" hem Street hem Saint için kullanılır
SHORT = {"street": "st", "saint": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "lane": "ln",
         "place": "pl", "boulevard": "blvd", "court": "ct", "turnpike": "tpke", "parkway": "pkwy", "highway": "hwy",
         "circle": "cir", "terrace": "ter", "square": "sq", "plaza": "plz", "north": "n", "south": "s", "east": "e",
         "west": "w", "mount": "mt", "crescent": "cres", "expressway": "expy"}
IGNORE = {"ny", "usa"}


def words(s: str) -> list[str]:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("'", "")
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", s)


def search_text(*parts: str | None) -> str:
    """Aranan metin: her sözcük hem yazıldığı gibi hem kısaltılmış; başında ve sonunda boşluk vardır."""
    w = [x for p in parts if p for x in words(p)]
    return " " + " ".join(dict.fromkeys([*w, *(SHORT[x] for x in w if x in SHORT)])) + " "


def parse(q: str) -> tuple[str | None, list[str]]:
    """'100 Main St, Mineola NY' → ('100', ['main', 'st', 'mineola']). Numara yoksa ilk değer None."""
    q = re.sub(r"\bnew york\b", " ", q, flags=re.I)
    w = [x for x in words(q) if x not in IGNORE]
    if len(w) > 1 and re.fullmatch(r"\d+(-\d+)?[a-z]?", w[0]):
        return w[0], w[1:]
    return None, w


def like(w: list[str]) -> list[str]:
    """Her sözcük, aranan metindeki bir sözcüğün başı olmalı; tam yazılan tür (avenue) kısaltmasıyla da eşleşir."""
    return [f"% {x}%" for x in w]


def load(cur, data: dict):
    (x0, y0), s = data["o"], data["s"]
    streets, points = [], []
    for sid, (name, city, postcode, flat) in enumerate(data["streets"], 1):
        x = y = 0
        pts = []
        for no, dx, dy in zip(flat[::3], flat[1::3], flat[2::3], strict=True):
            x, y = x + dx, y + dy
            pts.append((str(no), x0 + x / s, y0 + y / s))
        mx, my = (sorted(p[i] for p in pts)[len(pts) // 2] for i in (1, 2))
        mid = min(pts, key=lambda p: (p[1] - mx) ** 2 + (p[2] - my) ** 2)      # sokağın ortasına en yakın kapı
        streets.append((sid, name, city, postcode or None, search_text(name, city, postcode), len(pts),
                        f"SRID=4326;POINT({mid[1]:.5f} {mid[2]:.5f})"))
        points += [(sid, no, f"SRID=4326;POINT({a:.5f} {b:.5f})") for no, a, b in pts]
    with cur.copy("COPY street (id, name, city, postcode, search, n, geom) FROM STDIN") as cp:
        for r in streets:
            cp.write_row(r)
    with cur.copy("COPY address (street_id, number, geom) FROM STDIN") as cp:
        for r in points:
            cp.write_row(r)
    return len(streets), len(points)


def find(c, q: str, limit: int = 8) -> list[dict]:
    number, w = parse(q)
    if not w or len("".join(w)) < 2:
        return []
    xy = "ST_X({0}) AS lon, ST_Y({0}) AS lat"
    out = []
    if number:
        for r in c.execute(f"""SELECT a.number || ' ' || s.name AS label, concat_ws(', ', s.city, s.postcode) AS sub, {xy.format('a.geom')}
                FROM street s JOIN address a ON a.street_id = s.id
                WHERE s.search LIKE ALL(%s) AND replace(lower(a.number), ' ', '') = %s
                ORDER BY s.n DESC LIMIT %s""", (like(w), number, limit)).fetchall():
            out.append({**r, "kind": "address", "zoom": 17.5})
    first = f"{w[0]}%"
    if not out:
        for r in c.execute(f"""SELECT name AS label, concat_ws(', ', city, postcode) AS sub, {xy.format('geom')} FROM street
                WHERE search LIKE ALL(%s) ORDER BY lower(name) LIKE %s DESC, n DESC LIMIT %s""",
                (like(w), first, limit)).fetchall():
            out.append({**r, "kind": "street", "zoom": 16})
    if number:
        return out
    text = "%" + " ".join(w) + "%"
    places = [{**r, "sub": None, "kind": "place", "zoom": 14.5} for r in c.execute(
        f"SELECT name AS label, {xy.format('ST_PointOnSurface(geom)')} FROM neighborhood WHERE lower(name) LIKE %s ORDER BY length(name) LIMIT 3",
        (text[1:],)).fetchall()]
    pois = [{**r, "kind": "poi", "zoom": 17} for r in c.execute(
        f"SELECT name AS label, category AS sub, {xy.format('geom')} FROM poi WHERE lower(name) LIKE ALL(%s) ORDER BY length(name) LIMIT 3",
        ([f"%{x}%" for x in text.strip("%").split()],)).fetchall()]      # kelime kelime: "Syosset High School" → "Syosset Senior High School"
    return [*places, *out[:max(limit - len(places) - len(pois), 3)], *pois]
