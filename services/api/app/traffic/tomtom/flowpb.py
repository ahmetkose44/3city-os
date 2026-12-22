"""TomTom TrafficFlowGroup (ProtobufTrafficFlow_v12.proto) ayrıştırıcı, üretilmiş koda gerek olmadan.

Çıktı: her konum için bir kayıt; hızlar `minutes_ahead` (0 = şimdi) ile listelenir. Bölüm (section) hızları
varsa konum uzunluğuna göre ağırlıklı ortalanır; kapanış bayrağı korunur.
"""
from __future__ import annotations

import gzip
from dataclasses import dataclass, field

from .wire import f32, fields, signed64

CONDITION = {1: "uzun_kuyruk", 2: "serbest", 3: "yogun", 4: "yavas", 5: "kuyruk", 6: "durgun", 7: "kapali", 8: "bilinmiyor"}
REF_TYPE = {0: "unspecified", 1: "osm_way_id", 2: "gers_id"}


@dataclass
class SegRef:
    type: str
    id: int                       # 64 bit veya (id_high<<64 | id) ile 128 bit
    backwards: bool = False
    start_m: int | None = None
    end_m: int | None = None

    @property
    def gers_hex(self) -> str | None:
        """Overture GERS kimliği: 128 bit, tiresiz 32 onaltılık karakter (road.gers_id aynı biçimde tutulur)."""
        return f"{self.id & ((1 << 128) - 1):032x}" if self.type == "gers_id" else None


@dataclass
class SpeedRec:
    minutes_ahead: int = 0
    speed_kmh: float | None = None
    travel_time_s: float | None = None
    confidence: float | None = None   # 0-1
    rel_speed: float | None = None    # 0-1
    condition: str | None = None
    closure: bool = False


@dataclass
class FlowRec:
    tmc: str | None = None
    openlr: bytes | None = None
    length_m: int | None = None
    refs: list[SegRef] = field(default_factory=list)
    speeds: list[SpeedRec] = field(default_factory=list)
    closure: bool = False
    time_to_usual_min: int | None = None


def _speed(b: bytes, minutes: int = 0) -> SpeedRec:
    s = SpeedRec(minutes_ahead=minutes)
    for no, _, v in fields(b):
        if no == 1:
            s.speed_kmh = float(signed64(v))
        elif no == 2:
            s.travel_time_s = float(signed64(v))
        elif no == 3:
            s.confidence = signed64(v) / 100.0
        elif no == 4:
            s.rel_speed = round(f32(v), 3)
        elif no == 5:
            s.condition = CONDITION.get(v, "bilinmiyor")
            s.closure = v == 7
    return s


def _location(b: bytes, rec: FlowRec):
    for no, _, v in fields(b):
        if no == 1:
            rec.tmc = v.decode()
        elif no == 2:
            rec.openlr = bytes(v)
        elif no == 3:
            rec.length_m = v
        elif no == 4:
            typ, group = "unspecified", []
            for sno, _, sv in fields(v):
                if sno == 1:
                    typ = REF_TYPE.get(sv, "unspecified")
                elif sno == 2:
                    r = SegRef(typ, 0)
                    hi = 0
                    for ino, _, iv in fields(sv):
                        if ino == 1:
                            r.id = iv          # ham 64 bit; 128 bitlik kimlikte alt yarı
                        elif ino == 2:
                            r.backwards = bool(iv)
                        elif ino == 3:
                            r.start_m = signed64(iv)
                        elif ino == 4:
                            r.end_m = signed64(iv)
                        elif ino == 5:
                            hi = iv
                    r.id = (hi << 64) | r.id if hi else r.id
                    group.append(r)
            for r in group:            # tür alanı kimliklerden sonra gelse de grup türünü alır
                r.type = typ
                if typ == "osm_way_id":
                    r.id = signed64(r.id)
            rec.refs += group


def _section_avg(sections: list[tuple[int, SpeedRec]], length: int | None, minutes: int) -> SpeedRec:
    """Bölüm hızlarını uzunluk ağırlıklı birleştirir (seyahat süresi toplanır, hız harmonik ortalanır)."""
    if not sections:
        return SpeedRec(minutes_ahead=minutes)
    sections.sort(key=lambda t: t[0])
    total = length or (sections[-1][0] + 100)
    tt = w = conf = rel = 0.0
    closure = False
    for i, (start, s) in enumerate(sections):
        end = sections[i + 1][0] if i + 1 < len(sections) else total
        seg = max(end - start, 1)
        closure |= s.closure
        if s.speed_kmh:
            tt += seg / (s.speed_kmh / 3.6)
        w += seg
        conf += seg * (s.confidence or 0)
        rel += seg * (s.rel_speed if s.rel_speed is not None else 1)
    return SpeedRec(minutes_ahead=minutes, speed_kmh=round(w / tt * 3.6, 1) if tt else None, travel_time_s=round(tt, 1) or None,
                    confidence=round(conf / w, 3), rel_speed=round(rel / w, 3), closure=closure)


def _sections(b: bytes) -> list[tuple[int, SpeedRec]]:
    out = []
    for no, _, v in fields(b):
        if no == 2:   # SectionSpeed
            start, sp, cl = 0, None, False
            for sno, _, sv in fields(v):
                if sno == 1:
                    start = sv
                elif sno == 2:
                    sp = _speed(sv)
                elif sno == 3:
                    cl = bool(sv)
            if sp:
                sp.closure |= cl
                out.append((start, sp))
    return out


def parse(data: bytes) -> tuple[dict, list[FlowRec]]:
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    meta: dict = {}
    recs: list[FlowRec] = []
    for no, _, v in fields(data):
        if no == 1:
            for mno, _, mv in fields(v):
                if mno == 1:
                    meta["created_utc_s"] = mv
                elif mno == 3:
                    meta["format_version"] = signed64(mv)
                elif mno == 4:
                    meta.setdefault("map_version", []).append(mv.decode())
            continue
        rec = FlowRec()
        sections: list[tuple[int, SpeedRec]] = []
        for fno, _, fv in fields(v):
            if fno == 1:
                _location(fv, rec)
            elif fno == 2:
                if no == 2:           # TrafficFlow: Speed
                    rec.speeds.append(_speed(fv))
                elif no == 3:         # SpeedWithTimeStamp
                    minutes, inner = 0, []
                    for sno, _, sv in fields(fv):
                        if sno == 1:
                            minutes = sv
                        elif sno == 2:
                            inner.append(sv)
                    rec.speeds += [_speed(x, minutes) for x in inner[:1]]
                else:                 # SpeedVector (bölüm bazlı tahmin)
                    minutes = 0
                    for sno, _, sv in fields(fv):
                        if sno == 1:
                            minutes = sv
                    rec.speeds.append(_section_avg(_sections(fv), rec.length_m, minutes))
            elif fno == 3 and no != 4:
                rec.closure = bool(fv)
            elif fno == 3 and no == 4 or fno == 4 and no == 3:
                rec.time_to_usual_min = fv
            elif fno == 4 and no == 2:  # TrafficFlow.sectionSpeed
                start, sp, cl = 0, None, False
                for sno, _, sv in fields(fv):
                    if sno == 1:
                        start = sv
                    elif sno == 2:
                        sp = _speed(sv)
                    elif sno == 3:
                        cl = bool(sv)
                if sp:
                    sp.closure |= cl
                    sections.append((start, sp))
        if sections and not any(s.minutes_ahead == 0 and s.speed_kmh for s in rec.speeds):
            rec.speeds.insert(0, _section_avg(sections, rec.length_m, 0))
        for s in rec.speeds:
            s.closure |= rec.closure
        recs.append(rec)
    return meta, recs
