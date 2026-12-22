"""Check every source once: python -m nassau_feeds [station id, default 132 = Mineola]"""
import sys
import time

from .catalog import FEEDS
from .transit import departures, reference


def main() -> int:
    station = sys.argv[1] if len(sys.argv) > 1 else "132"
    bad = 0
    for name, feed in FEEDS.items():
        r = feed.get()
        d = r["data"]
        bad += r["status"] != "live"
        size = "" if d is None else f"{len(d['trips'])} trips" if isinstance(d, dict) and "trips" in d else \
            f"{d['level_ft']} ft" if isinstance(d, dict) else f"{len(d)} items"
        print(f"{r['status']:12} {name:24} {size or r['error']}")
        if name == "lirr" and d:
            print(f"  Next departures, {reference()['stations'][station]['name']}:")
            for x in departures(d["trips"], station, time.time(), 5):
                print("   ", x["at"], x["destination"], "|", x["branch"], "| delay", x["delay_min"])
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
