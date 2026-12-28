from datetime import datetime, timezone

from scripts.check_schedule import longest_gap, missed_posts


def t(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 24, hour, minute, tzinfo=timezone.utc)


def test_longest_gap_counts_the_window_edges():
    assert longest_gap([t(3), t(4)], t(2), t(10)) == (6.0, t(4), t(10))
    assert longest_gap([], t(2), t(10))[0] == 8.0


def test_missed_posts_only_closed_and_unforecast():
    posts = [
        {"id": 1, "scheduled_close_time": "2026-12-24T06:00:00Z"},  # missed
        {"id": 2, "scheduled_close_time": "2026-12-24T06:00:00Z"},  # forecast
        {"id": 3, "scheduled_close_time": "2026-12-24T12:00:00Z"},  # still open
        {"id": 4, "scheduled_close_time": "2026-12-24T01:00:00Z"},  # before the window
    ]
    assert [p["id"] for p in missed_posts(posts, {"2"}, t(2), t(10))] == [1]
