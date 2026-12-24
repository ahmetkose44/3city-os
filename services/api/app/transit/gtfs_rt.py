"""GTFS-Realtime (FeedMessage) çözücü: araç konumu, sefer gecikmesi ve hizmet uyarıları.

Protobuf şeması: https://gtfs.org/realtime/reference/ (gtfs-realtime.proto). Ayrı protobuf paketi gerekmez;
TomTom için yazılmış küçük tel çözücü (traffic/tomtom/wire.py) kullanılır. Şehirden bağımsızdır: MTA LIRR,
metro, NICE otobüs ya da herhangi bir GTFS-RT akışı aynı kodla okunur.
"""
from ..traffic.tomtom.wire import f32, fields, signed64


def _msg(b: bytes) -> dict[int, list]:
    out: dict[int, list] = {}
    for no, _wt, v in fields(b):
        out.setdefault(no, []).append(v)
    return out


def _s(d: dict, no: int) -> str | None:
    v = d.get(no)
    return v[0].decode("utf-8", "replace") if v else None


def _i(d: dict, no: int) -> int | None:
    v = d.get(no)
    return signed64(v[0]) if v else None


def _text(b: bytes | None, lang: str = "en") -> str | None:
    """TranslatedString: tam istenen dil, yoksa aynı dilin başka biçimi, yoksa ilk çeviri.

    MTA aynı metni hem "en" (düz) hem "en-html" olarak gönderir; düz metin seçilmeli.
    """
    if not b:
        return None
    best, rank = None, 3
    for t in _msg(b).get(1, []):
        m = _msg(t)
        txt, lg = _s(m, 1), (_s(m, 2) or "").lower()
        r = 0 if lg == lang else 1 if lg.startswith(lang) else 2
        if r < rank:
            best, rank = txt, r
    return best


def _trip(b: bytes | None) -> dict:
    if not b:
        return {}
    m = _msg(b)
    return {"trip_id": _s(m, 1), "start_date": _s(m, 3), "route_id": _s(m, 5), "direction_id": _i(m, 6),
            "cancelled": _i(m, 4) == 3}


def _stop_event(b: bytes | None) -> tuple[int | None, int | None]:
    if not b:
        return None, None
    m = _msg(b)
    return _i(m, 1), _i(m, 2)      # delay (sn), time (epoch)


def parse(buf: bytes, lang: str = "en") -> dict:
    """Dönen: {timestamp, trips[], vehicles[], alerts[]}"""
    root = _msg(buf)
    head = _msg(root[1][0]) if root.get(1) else {}
    out = {"timestamp": _i(head, 3), "version": _s(head, 1), "trips": [], "vehicles": [], "alerts": []}
    for eb in root.get(2, []):
        e = _msg(eb)
        eid = _s(e, 1)
        if e.get(2) and e[2][0]:          # is_deleted
            continue
        if e.get(3):
            tu = _msg(e[3][0])
            trip = _trip(tu.get(1, [None])[0])
            delay = _i(tu, 5)
            nxt, n, times = None, 0, []
            for sb in tu.get(2, []):
                su = _msg(sb)
                n += 1
                d_arr, t_arr = _stop_event(su.get(2, [None])[0])
                d_dep, t_dep = _stop_event(su.get(3, [None])[0])
                if _i(su, 5) != 1:                       # 1 = SKIPPED
                    times.append({"stop_id": _s(su, 4), "arr": t_arr, "dep": t_dep, "delay": d_dep if d_dep is not None else d_arr})
                if nxt is None:
                    nxt = {"stop_id": _s(su, 4), "time": t_arr or t_dep, "delay": d_arr if d_arr is not None else d_dep}
            if delay is None and nxt:
                delay = nxt["delay"]
            out["trips"].append({"id": eid, **trip, "delay_s": delay, "next_stop": nxt and nxt["stop_id"],
                                 "next_time": nxt and nxt["time"], "stops": n, "timestamp": _i(tu, 4),
                                 "stop_times": times})
        if e.get(4):
            vp = _msg(e[4][0])
            pos = _msg(vp[2][0]) if vp.get(2) else {}
            veh = _msg(vp[8][0]) if vp.get(8) else {}
            out["vehicles"].append({"id": _s(veh, 1) or eid, "label": _s(veh, 2), **_trip(vp.get(1, [None])[0]),
                                    "lat": f32(pos[1][0]) if pos.get(1) else None,
                                    "lon": f32(pos[2][0]) if pos.get(2) else None,
                                    "bearing": f32(pos[3][0]) if pos.get(3) else None,
                                    "stop_id": _s(vp, 7), "status": _i(vp, 4), "timestamp": _i(vp, 5)})
        if e.get(5):
            al = _msg(e[5][0])
            routes, stops = set(), set()
            for ib in al.get(5, []):
                sel = _msg(ib)
                if _s(sel, 2):
                    routes.add(_s(sel, 2))
                if _s(sel, 5):
                    stops.add(_s(sel, 5))
                if sel.get(4):
                    r = _trip(sel[4][0]).get("route_id")
                    if r:
                        routes.add(r)
            periods = [_msg(p) for p in al.get(1, [])]
            out["alerts"].append({"id": eid, "header": _text(al.get(10, [None])[0], lang),
                                  "description": _text(al.get(11, [None])[0], lang),
                                  "effect": _i(al, 7), "cause": _i(al, 6), "routes": sorted(routes), "stops": sorted(stops),
                                  "start": min((_i(p, 1) for p in periods if _i(p, 1)), default=None),
                                  "end": max((_i(p, 2) for p in periods if _i(p, 2)), default=None)})
    return out


EFFECT = {1: "NO_SERVICE", 2: "REDUCED_SERVICE", 3: "SIGNIFICANT_DELAYS", 4: "DETOUR", 5: "ADDITIONAL_SERVICE",
          6: "MODIFIED_SERVICE", 7: "OTHER_EFFECT", 8: "UNKNOWN_EFFECT", 9: "STOP_MOVED", 10: "NO_EFFECT",
          11: "ACCESSIBILITY_ISSUE"}
