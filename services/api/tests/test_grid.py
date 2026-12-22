"""Grid yönetimi kuralları: hücre durumu, görevli vardiyası, sıradaki hücre seçimi, telefon giriş doğrulaması."""
import random
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.grid.feed import _next_cell, on_duty
from app.routers.grid import PATROL_ALERT_H, PATROL_WATCH_H, ReportIn, VerifyIn, cell_state


def c(h, open_=0, overdue=0):
    return {"hours_since": h, "open": open_, "overdue": overdue}


def test_cell_state_rules():
    assert cell_state(c(1)) == "ok"
    assert cell_state(c(PATROL_WATCH_H + 0.5)) == "watch"
    assert cell_state(c(1, open_=2)) == "watch"
    assert cell_state(c(1, open_=1, overdue=1)) == "alert"
    assert cell_state(c(PATROL_ALERT_H + 1)) == "alert"
    assert cell_state(c(None)) == "alert"          # hiç devriye kaydı yok


def test_on_duty_is_stable_and_mostly_daytime():
    day = datetime(2026, 12, 20, 9, tzinfo=timezone(timedelta(hours=3)))
    night = day.replace(hour=3)
    ids = [f"GRD-BG-{i:02d}" for i in range(1, 101)]
    assert [on_duty(i, day) for i in ids] == [on_duty(i, day) for i in ids]   # aynı gün aynı sonuç
    d = sum(on_duty(i, day) for i in ids)
    n = sum(on_duty(i, night) for i in ids)
    assert d >= 85 and n < d / 2


def test_next_cell_prefers_least_recent():
    now = datetime.now(timezone.utc)
    cells = [{"id": f"G{i}"} for i in range(6)]
    last = {f"G{i}": now - timedelta(hours=i) for i in range(6)}
    last.pop("G2")                                  # hiç uğranmamış hücre en önce gelir
    picks = {_next_cell(cells, last, random.Random(s))["id"] for s in range(50)}
    assert picks <= {"G2", "G5", "G4"} and "G2" in picks


def test_report_and_verify_validation():
    base = dict(client_action_id="6f1c2b8e-1d2a-4c3b-9e8f-0a1b2c3d4e5f", category="temizlik", description="Konteyner taşmış",
                lon=38.31, lat=38.35, photo="data:image/png;base64,AAAA")
    assert ReportIn(**base).priority == 2
    with pytest.raises(ValidationError):
        ReportIn(**{**base, "lon": 10.0})          # Malatya dışı konum
    with pytest.raises(ValidationError):
        VerifyIn(client_action_id=base["client_action_id"], result="delete")
