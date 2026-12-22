"""Mahalle puanı hesabı ve vatandaş uygulaması doğrulamaları."""
import pytest
from fastapi import HTTPException

from app.routers.citizen import _phone
from app.routers.performance import MIN_N, score


def row(resolve_h, sla_h=24, assign_min=20, rating=None, reopen=0):
    return {"resolve_h": resolve_h, "sla_h": sla_h, "assign_min": assign_min, "rating": rating, "reopen_count": reopen}


def test_score_needs_minimum_sample():
    assert score([row(2)] * (MIN_N - 1))["score"] is None
    assert score([row(2)] * MIN_N)["score"] is not None


def test_fast_and_happy_beats_slow_and_unhappy():
    good = score([row(4, rating=5)] * 10)
    bad = score([row(60, assign_min=180, rating=1, reopen=1)] * 10)
    assert good["score"] > 85 and bad["score"] < 25
    assert good["sla_pct"] == 100 and bad["sla_pct"] == 0


def test_unresolved_rows_count_but_do_not_break():
    s = score([row(4)] * 6 + [row(None)] * 4)
    assert s["n"] == 10 and s["resolved"] == 6 and s["score"] is not None


@pytest.mark.parametrize("raw,ok", [("0555 123 45 67", "5551234567"), ("+90 (532) 000-11-22", "5320001122"), ("5551234567", "5551234567")])
def test_phone_normalised(raw, ok):
    assert _phone(raw) == ok


@pytest.mark.parametrize("raw", ["0312 123 45 67", "12345", "abc"])
def test_phone_rejects_landline_and_garbage(raw):
    with pytest.raises(HTTPException):
        _phone(raw)
