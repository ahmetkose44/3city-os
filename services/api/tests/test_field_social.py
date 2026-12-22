from datetime import datetime, timedelta, timezone

from app.routers import field, social


def test_small_groups_are_suppressed():
    assert social.suppress(9) is None and social.suppress(10) == 10 and social.suppress(0) == 0
    assert social.suppress(None) is None


def test_photo_data_url_accepts_images_only():
    assert field.DATA_URL.match("data:image/jpeg;base64,AAAA")
    assert field.DATA_URL.match("data:image/webp;base64,AAAA")
    assert not field.DATA_URL.match("data:text/html;base64,AAAA")


def test_offline_action_time_is_bounded():
    now = datetime.now(timezone.utc)
    k = {"assigned_at": now - timedelta(hours=2), "created_at": now - timedelta(hours=3)}
    t = now - timedelta(minutes=40)                        # çevrimdışıyken 40 dk önce yapılmış
    assert field._when(None, k, t) == t
    assert field._when(None, k, now - timedelta(days=1)) > now - timedelta(seconds=5)   # atamadan önce: sunucu saati
    assert field._when(None, k, now + timedelta(hours=1)) < now + timedelta(seconds=5)  # gelecekte: sunucu saati
