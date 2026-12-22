"""Saf hesap fonksiyonları (veritabanı yok, birim testli).

Kaynaklar:
- BPR gecikme fonksiyonu: t = t0 · (1 + 0.15 · (v/c)^4)  (US Bureau of Public Roads, 1964)
- Kavşak gecikmesi: HCM 2000 sinyalize kavşak d1 + d2 (kentte sıkışıklığın asıl kaynağı kavşaklardır)
- Greenshields hız-yoğunluk ilişkisi: u = uf · (1 - k/kj), kritik yoğunluk kj/2
- Webster sinyal gecikmesi (tekdüze bileşen): d = C(1-λ)² / (2(1-λx))
- Holt doğrusal üstel düzeltme (seviye + eğilim)
- MSA (Method of Successive Averages) ile artımlı trafik ataması
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

# Sınıf başına yön başına kapasite (PCU/sa), serbest akış hızı (km/sa), şerit sayısı varsayımı.
# TEMSİLİ: belediyenin yol envanteri (şerit, sinyal, hız limiti) gelince güncellenir.
ROAD_CLASS = {
    "trunk":         {"cap": 3400, "vf": 70, "lanes": 2, "base": 0.55},
    "primary":       {"cap": 2600, "vf": 50, "lanes": 2, "base": 0.50},
    "secondary":     {"cap": 1800, "vf": 50, "lanes": 2, "base": 0.45},
    "tertiary":      {"cap": 1200, "vf": 40, "lanes": 1, "base": 0.35},
    "unclassified":  {"cap": 800,  "vf": 40, "lanes": 1, "base": 0.20},
    "residential":   {"cap": 600,  "vf": 30, "lanes": 1, "base": 0.15},
    "living_street": {"cap": 300,  "vf": 20, "lanes": 1, "base": 0.05},
}
PCU = {"cars": 1.0, "heavy": 2.5, "buses": 2.0, "motorcycles": 0.4}
KJ_PER_LANE = 140.0           # sıkışık yoğunluk, araç/km/şerit
VC_LIMIT = 0.85               # ana yollar için kabul edilebilir yük oranı
VC_LIMIT_SENSITIVE = 0.70     # mahalle içi ve okul bölgesi yolları için daha sıkı sınır
SENSITIVE_MAX_ADD = 150.0     # mahalle/okul yoluna yönlendirmeyle eklenebilecek en fazla akış (PCU/sa)


def bpr_time(t0: float, flow: float, cap: float, alpha: float = 0.15, beta: float = 4.0) -> float:
    return t0 * (1.0 + alpha * (max(flow, 0.0) / cap) ** beta)


def junction_delay(x: float, cap: float, cycle: float = 90.0, green_ratio: float = 0.45, period_h: float = 0.25) -> float:
    """Sinyalize kavşakta araç başına gecikme (sn), HCM 2000 biçimi: tekdüze (d1) + aşırı yük (d2) bileşeni.
    x: kolun yük oranı, cap: kol kapasitesi (PCU/sa). x>1 iken kuyruk birikir ve gecikme hızla artar."""
    x = max(x, 0.0)
    xd = min(x, 1.0)
    d1 = 0.5 * cycle * (1 - green_ratio) ** 2 / (1 - xd * green_ratio)
    d2 = 900 * period_h * ((x - 1) + math.sqrt((x - 1) ** 2 + 8 * 0.5 * x / (cap * period_h)))
    return d1 + d2


def greenshields_speed(vf: float, occupancy: float) -> float:
    """Doluluk (0-1) ≈ k/kj kabulüyle hız."""
    return vf * max(0.0, 1.0 - min(max(occupancy, 0.0), 1.0))


def load_ratio(flow_pcu_h: float, cap: float, occupancy: float | None = None) -> float:
    """Yük oranı. Sayım düşük ama doluluk yüksekse (sıkışık rejim, akış çökmüş) yoğunluk tarafını esas alır:
    x = max(q/c, k/kc), kc = kj/2 → k/kc = 2·doluluk."""
    x = flow_pcu_h / cap
    if occupancy is not None:
        x = max(x, 2.0 * occupancy)
    return x


def tod_profile(hour: float) -> float:
    """Gün içi talep profili (0-1), Malatya için TEMSİLİ: sabah 07:45, akşam 17:45 zirve, öğle platosu."""
    g = lambda mu, s, a: a * math.exp(-((hour - mu) ** 2) / (2 * s * s))  # noqa: E731
    return min(1.0, 0.12 + g(7.75, 0.9, 0.85) + g(17.75, 1.1, 0.95) + g(12.5, 2.5, 0.35))


def demand_hour(real_hour: float, peak_demo: bool) -> float:
    """Talep profilinde kullanılacak saat. Gösterim kipinde (sensörler zaten TEMSİLİ) akşam zirvesi civarında tutulur
    ki kararlar her saatte görülebilsin; gerçek kamera bağlanınca kapatılır."""
    if not peak_demo:
        return real_hour
    return 17.4 + 0.6 * math.sin(real_hour * math.pi / 3)   # 16:48-18:00 arasında yavaşça salınır


def holt_forecast(series: list[float], steps: list[int], alpha: float = 0.5, beta: float = 0.2) -> dict[int, float]:
    if not series:
        return {s: 0.0 for s in steps}
    level, trend = series[0], 0.0
    for y in series[1:]:
        prev = level
        level = alpha * y + (1 - alpha) * (level + trend)
        trend = beta * (level - prev) + (1 - beta) * trend
    return {s: max(0.0, level + s * trend) for s in steps}


def blended_forecast(series: list[float], bucket_min: int, now_hour: float, horizons_min=(5, 15, 30)) -> dict[int, float]:
    """Holt eğilimi (%60) ile gün içi profil oranı (%40) karışımı. Kısa ufukta ölçüm, uzun ufukta profil ağır basar."""
    steps = {h: max(1, round(h / bucket_min)) for h in horizons_min}
    holt = holt_forecast(series, list(steps.values()))
    last = series[-1] if series else 0.0
    p0 = max(tod_profile(now_hour), 0.05)
    out = {}
    for h, s in steps.items():
        prof = last * tod_profile(now_hour + h / 60) / p0
        w = 0.6 if h <= 15 else 0.45
        out[h] = w * holt[s] + (1 - w) * prof
    return out


# ---------------- yol grafı ----------------
@dataclass
class Edge:
    id: int
    u: str
    v: str
    cls: str
    name: str | None
    length_m: float
    cap: float
    vf: float
    sensitive: str | None = None   # "mahalle" | "okul" | None
    flow: float = 0.0              # PCU/sa, bu yönde
    measured: bool = False
    junction: bool = False         # bitiş düğümü ana yol kavşağı mı (kavşak gecikmesi eklenir)
    source: str = "model"          # model (gün içi profil) | kamera | tomtom_tile | tomtom_segment | tomtom_feed | tomtom_datex
    conf: float | None = None      # 0-1, ölçümün güveni
    obs_kmh: float | None = None   # dış kaynağın ölçtüğü ortalama hız (kavşak gecikmeleri dahil)
    jd_scale: float = 1.0          # kavşak gecikmesi ölçeği (TomTom kalibrasyonu)

    @property
    def t0(self) -> float:          # sn
        return self.length_m / (self.vf / 3.6)

    def time(self, extra: float = 0.0) -> float:
        if self.obs_kmh:
            # ölçülen süre esas; eklenen akışın etkisi BPR ve kavşak gecikmesindeki artış kadar eklenir
            # ölçülen hız yol kesiminin hızıdır; kavşakta bekleme ayrıca eklenir (TomTom güzergâh süresi de böyle hesaplanır)
            t = self.length_m / (max(self.obs_kmh, 3.0) / 3.6)
            if extra:
                t *= bpr_time(1.0, self.flow + extra, self.cap) / bpr_time(1.0, self.flow, self.cap)
            if self.junction:
                t += self.jd_scale * junction_delay(self.x(extra), self.cap)
            return t
        t = bpr_time(self.t0, self.flow + extra, self.cap)
        if self.junction:
            t += self.jd_scale * junction_delay(self.x(extra), self.cap)
        return t

    def x(self, extra: float = 0.0) -> float:
        return (self.flow + extra) / self.cap

    @property
    def limit(self) -> float:
        return VC_LIMIT_SENSITIVE if self.sensitive else VC_LIMIT


@dataclass
class Graph:
    edges: dict[tuple[str, str], Edge] = field(default_factory=dict)  # yönlü: (u,v)
    adj: dict[str, list[str]] = field(default_factory=dict)

    def add(self, e: Edge):
        self.edges[(e.u, e.v)] = e
        self.adj.setdefault(e.u, []).append(e.v)
        self.adj.setdefault(e.v, [])

    def shortest(self, src: str, dst: str, extra: dict | None = None, banned: set | None = None,
                 penalty: dict | None = None, classes: set[str] | None = None,
                 sensitive_factor: float = 1.0) -> tuple[float, list[tuple[str, str]]]:
        """Dijkstra, BPR süresiyle. extra: kenara eklenen akış, banned: kullanılamaz kenarlar, penalty: süre çarpanı."""
        extra, banned, penalty = extra or {}, banned or set(), penalty or {}
        dist, prev, pq = {src: 0.0}, {}, [(0.0, src)]
        while pq:
            d, n = heapq.heappop(pq)
            if n == dst:
                break
            if d > dist.get(n, math.inf):
                continue
            for m in self.adj.get(n, ()):
                k = (n, m)
                if k in banned:
                    continue
                e = self.edges[k]
                if classes and e.cls not in classes:
                    continue
                f = penalty.get(k, 1.0) * (sensitive_factor if e.sensitive else 1.0)
                nd = d + e.time(extra.get(k, 0.0)) * f
                if nd < dist.get(m, math.inf):
                    dist[m], prev[m] = nd, n
                    heapq.heappush(pq, (nd, m))
        if dst not in dist:
            return math.inf, []
        path, n = [], dst
        while n != src:
            path.append((prev[n], n))
            n = prev[n]
        return dist[dst], path[::-1]

    def within(self, src: str, max_m: float, classes: set[str] | None = None,
               avoid_node: str | None = None) -> dict[str, float]:
        """src'den ağ üzerinde max_m metre içindeki düğümler ve uzaklıkları (avoid_node üzerinden geçmeden)."""
        dist, pq = {src: 0.0}, [(0.0, src)]
        while pq:
            d, n = heapq.heappop(pq)
            if d > dist.get(n, math.inf):
                continue
            for m in self.adj.get(n, ()):
                e = self.edges[(n, m)]
                if (classes and e.cls not in classes) or m == avoid_node:
                    continue
                nd = d + e.length_m
                if nd <= max_m and nd < dist.get(m, math.inf):
                    dist[m] = nd
                    heapq.heappush(pq, (nd, m))
        return dist


def path_time(g: Graph, path: list[tuple[str, str]], extra: dict | None = None) -> float:
    extra = extra or {}
    return sum(g.edges[k].time(extra.get(k, 0.0)) for k in path)


def alternatives(g: Graph, src: str, dst: str, avoid: set, k: int = 3,
                 sensitive_factor: float = 3.0) -> list[list[tuple[str, str]]]:
    """Sıkışık kenarı kullanmayan k farklı güzergâh: her bulunan yolun kenarları cezalandırılarak yeniden aranır.
    Mahalle ve okul yolları aramada 3 kat pahalı sayılır: geçen trafik ana yollara yönlendirilir (yine de
    seçilen güzergâh yayılma denetiminden ayrıca geçer)."""
    out, penalty = [], {}
    for _ in range(k * 2):
        _, p = g.shortest(src, dst, banned=avoid, penalty=penalty, sensitive_factor=sensitive_factor)
        if not p:
            break
        if all(len(set(p) & set(q)) / max(len(p), 1) < 0.7 for q in out):
            out.append(p)
            if len(out) == k:
                break
        for e in p:
            penalty[e] = penalty.get(e, 1.0) * 2.5
    return out


def msa_assign(g: Graph, paths: list[list[tuple[str, str]]], demand: float, iters: int = 12) -> list[float]:
    """Kaydırılan talebi alternatif güzergâhlara MSA ile dağıtır (kullanıcı dengesine yaklaşım).
    Her adımda en kısa (o anki yüklerle) yola hep-ya-hiç atama yapılır, akışlar 1/n ağırlıkla ortalanır."""
    if not paths or demand <= 0:
        return [0.0] * len(paths)
    y = [0.0] * len(paths)
    for n in range(1, iters + 1):
        extra: dict = {}
        for p, f in zip(paths, y):
            for k in p:
                extra[k] = extra.get(k, 0.0) + f
        costs = [path_time(g, p, extra) for p in paths]
        best = min(range(len(paths)), key=costs.__getitem__)
        aon = [demand if i == best else 0.0 for i in range(len(paths))]
        y = [(1 - 1 / n) * yi + (1 / n) * ai for yi, ai in zip(y, aon)]
    return y


@dataclass
class ShiftResult:
    shift: float
    moved: float
    split: list[float]
    ok: bool
    saving_veh_h: float            # saatlik toplam araç-saat kazancı
    per_vehicle_min: float         # kaydırılan araç başına ortalama süre farkı (pozitif = kazanç)
    violations: list[dict]
    receiving: list[dict]
    corridor_x_before: float
    corridor_x_after: float


def evaluate_shift(g: Graph, corridor: list[tuple[str, str]], paths: list[list[tuple[str, str]]],
                   through: float, shift: float) -> ShiftResult:
    """Sıkışık koridordaki geçen trafiğin `shift` oranını alternatiflere kaydırır ve yayılma etkisini ölçer.
    Reddedilme: alıcı herhangi bir kenarın yük oranı sınırını aşarsa (mahalle/okul yolunda 0,70, diğerlerinde 0,85)
    ve kenar zaten sınırın altındaysa (sorunu taşımak yasak). Zaten sınırı aşan kenara ek yük de yasak."""
    moved = through * shift
    split = msa_assign(g, paths, moved)
    add: dict = {}
    for p, f in zip(paths, split):
        for k in p:
            add[k] = add.get(k, 0.0) + f
    for k in corridor:
        add[k] = add.get(k, 0.0) - moved
    viol, recv = [], []
    for k, a in add.items():
        if a <= 0:
            continue
        e = g.edges[k]
        xb, xa = e.x(), e.x(a)
        recv.append({"road_id": e.id, "name": e.name, "cls": e.cls, "sensitive": e.sensitive,
                     "x_before": round(xb, 2), "x_after": round(xa, 2), "added_pcu_h": round(a)})
        if xa > e.limit:
            viol.append(recv[-1] | {"limit": e.limit, "rule": "yük oranı"})
        elif e.sensitive and a > SENSITIVE_MAX_ADD:
            viol.append(recv[-1] | {"limit": e.limit, "rule": f"mahalle/okul yoluna en fazla {SENSITIVE_MAX_ADD:.0f} PCU/sa"})
    # sistem süresi: etkilenen kenarlarda Σ akış × süre (araç-saat/saat)
    before = sum(g.edges[k].flow * g.edges[k].time() for k in add) / 3600
    after = sum(max(g.edges[k].flow + a, 0) * g.edges[k].time(a) for k, a in add.items()) / 3600
    t_corr_b = path_time(g, corridor)
    extra = {k: a for k, a in add.items() if a > 0}
    t_alt = sum(f * path_time(g, p, extra) for p, f in zip(paths, split)) / moved if moved else t_corr_b
    cx_b = max(g.edges[k].x() for k in corridor)
    cx_a = max(g.edges[k].x(-moved) for k in corridor)
    recv.sort(key=lambda r: -r["x_after"])
    return ShiftResult(shift, moved, split, not viol, before - after, (t_corr_b - t_alt) / 60, viol, recv[:12],
                       cx_b, cx_a)


# ---------------- sinyal ----------------
def webster_delay(cycle: float, green: float, flow: float, sat: float) -> float:
    """Tekdüze gecikme (sn/araç). λ = g/C, x = q/(λ s)."""
    lam = green / cycle
    x = min(flow / max(lam * sat, 1e-6), 0.98)
    return cycle * (1 - lam) ** 2 / (2 * (1 - lam * x))


def green_split(approaches: list[dict], cycle: float = 90.0, lost: float = 12.0, min_green: float = 10.0) -> list[dict]:
    """Webster eşit doygunluk ilkesi: yeşil süre y_i = q_i/s_i ile orantılı. Mevcut plan eşit bölünmüş varsayılır."""
    eff = cycle - lost
    ys = [max(a["flow"] / a["sat"], 0.01) for a in approaches]
    Y = sum(ys)
    out = []
    for a, y in zip(approaches, ys):
        cur = eff / len(approaches)
        new = max(min_green, eff * y / Y)
        out.append(a | {"green_now": round(cur), "green_new": round(new),
                        "delay_now": webster_delay(cycle, cur, a["flow"], a["sat"]),
                        "delay_new": webster_delay(cycle, new, a["flow"], a["sat"])})
    # min_green taşmasını en büyükten düş
    over = sum(o["green_new"] for o in out) - round(eff)
    if over > 0:
        big = max(out, key=lambda o: o["green_new"])
        big["green_new"] -= over
        big["delay_new"] = webster_delay(cycle, big["green_new"], big["flow"], big["sat"])
    return out
