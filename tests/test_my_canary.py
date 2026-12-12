"""B1 — test riêng cho canary sticky theo session (slide §3).

Các test này được thiết kế để FAIL nếu `assign` "bốc thăm lại" theo tỉ lệ hiện tại ở mỗi lượt
(tức là trả về `bucket(sid) < canary_percent` mà không nhớ cohort đã gán).
"""

from lab.canary import StickyRouter

SESSIONS = [f"TICKET-{i:04d}" for i in range(400)]


def _bucket_between(router: StickyRouter, lo: int, hi: int) -> str:
    """Tìm một session có bucket trong [lo, hi) để test không phụ thuộc may rủi của hash."""
    return next(s for s in SESSIONS if lo <= router.bucket(s) < hi)


def test_ramp_up_does_not_move_open_stable_session_to_canary():
    r = StickyRouter()
    r.set_percent(5)
    sid = _bucket_between(r, 5, 25)          # ở 5% là stable, nếu bốc lại ở 25% sẽ thành canary
    assert r.assign(sid) == "stable"
    r.set_percent(25)
    assert r.assign(sid) == "stable"          # lượt 2 của cùng ticket: KHÔNG được đổi bundle
    r.set_percent(50)
    assert r.assign(sid) == "stable"
    # Session MỚI có cùng bucket thì áp tỉ lệ hiện tại -> canary.
    new_sid = next(s for s in SESSIONS if s != sid and 5 <= r.bucket(s) < 50)
    assert r.assign(new_sid) == "canary"


def test_ramp_down_does_not_move_open_canary_session_to_stable():
    r = StickyRouter()
    r.set_percent(50)
    sid = _bucket_between(r, 5, 50)
    assert r.assign(sid) == "canary"
    r.set_percent(5)                          # hạ tỉ lệ: ticket đang mở vẫn giữ canary
    assert r.assign(sid) == "canary"


def test_every_open_session_keeps_cohort_through_5_25_50_ramp():
    r = StickyRouter()
    r.set_percent(5)
    first = {s: r.assign(s) for s in SESSIONS}
    for pct in (25, 50):
        r.set_percent(pct)
        assert {s: r.assign(s) for s in SESSIONS} == first
    # Tỉ lệ canary ban đầu xấp xỉ 5% (hash phân bố đều), không phải 50%.
    share = sum(c == "canary" for c in first.values()) / len(first)
    assert 0.0 < share < 0.15


def test_abort_drains_canary_sessions_and_new_sessions_go_stable():
    r = StickyRouter()
    r.set_percent(25)
    canary = sorted(s for s in SESSIONS[:100] if r.assign(s) == "canary")
    stable = [s for s in SESSIONS[:100] if s not in canary]
    assert canary, "cần ít nhất một session canary để kiểm tra abort"

    drained = r.abort()
    assert drained == canary                  # đúng danh sách, sắp xếp tăng dần
    assert r.aborted and r.canary_percent == 0
    # Session đang mở giữ nguyên cohort (drain có kiểm soát, không cắt ngang).
    assert all(r.assign(s) == "canary" for s in canary)
    assert all(r.assign(s) == "stable" for s in stable)
    # Mọi session mới (kể cả bucket rất thấp) đi stable, kể cả khi ai đó lỡ set_percent lại.
    r.set_percent(100)
    assert all(r.assign(s) == "stable" for s in SESSIONS[100:])


def test_end_session_releases_assignment():
    r = StickyRouter()
    r.set_percent(50)
    sid = _bucket_between(r, 5, 50)
    assert r.assign(sid) == "canary"
    r.end_session(sid)
    r.set_percent(5)
    assert r.assign(sid) == "stable"          # ticket mới mở lại -> đánh giá theo tỉ lệ hiện tại
