"""Safety rules in main.py (inspection r1): publish order, close check, selection."""

import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault("GEMINI_API_KEY", "offline-test")

from forecasting_tools import BinaryQuestion  # noqa: E402

import main  # noqa: E402


class FakeClient:
    def __init__(self):
        self.calls = []

    def post_question_comment(self, post_id, text, *a, **k):
        self.calls.append(("comment", post_id))

    def post_binary_question_prediction(self, qid, p):
        self.calls.append(("forecast", qid))


def _q(qid=1, minutes_left=120, history=()):
    return BinaryQuestion(
        question_text="q?",
        id_of_question=qid,
        id_of_post=qid,
        page_url=f"https://example.org/{qid}",
        close_time=datetime.now(timezone.utc) + timedelta(minutes=minutes_left),
        already_forecasted=bool(history),
        api_json={"question": {"my_forecasts": {"history": list(history)}}},
    )


def _report(q):
    from forecasting_tools import BinaryReport

    return BinaryReport(question=q, prediction=0.3, explanation="# SUMMARY\nreasoning")


def test_forecast_then_comment():
    c = FakeClient()
    asyncio.run(main.publish(_report(_q()), c))
    assert [x[0] for x in c.calls] == ["forecast", "comment"]


def test_no_comment_when_forecast_fails():
    class Boom(FakeClient):
        def post_binary_question_prediction(self, qid, p):
            raise RuntimeError("down")

    c = Boom()
    try:
        asyncio.run(main.publish(_report(_q()), c))
        raise AssertionError("should have raised")
    except RuntimeError:
        pass
    assert c.calls == []


def test_comment_read_timeout_is_not_retried():
    import requests

    class Slow(FakeClient):
        def post_question_comment(self, post_id, text, *a, **k):
            self.calls.append(("comment", post_id))
            raise requests.exceptions.ReadTimeout("slow")

    c = Slow()
    try:
        asyncio.run(main.publish(_report(_q()), c))
        raise AssertionError("should have raised")
    except main.CommentFailed:
        pass
    assert [x[0] for x in c.calls] == ["forecast", "comment"]


def test_post_retries_are_disabled():
    from forecasting_tools import MetaculusClient

    c = MetaculusClient(token="x")
    main.disable_post_retries(c)
    for name in main._POST_METHODS:
        assert getattr(c, name).__func__ is getattr(MetaculusClient, name).__wrapped__


def test_identity_requires_exact_names(monkeypatch):
    class B:
        def __init__(self, label, tok):
            self.bot_label = label
            self.metaculus_client = type("C", (), {"token": tok})()

    accounts = {
        "a": {"username": "WaypointRefiner-gatebot", "is_bot": True},
        "b": {"username": "WaypointRefiner-gatebot-v2", "is_bot": True},
        "c": {"username": "someone-else", "is_bot": True},
        "d": {"username": "WaypointRefiner-gatebot"},
    }
    monkeypatch.setattr(main, "me", lambda tok: accounts[tok])
    main.verify_identities([B("gated", "a"), B("ungated", "b")])
    for bots in ([B("gated", "b"), B("ungated", "a")], [B("gated", "c")], [B("gated", "d")]):
        try:
            main.verify_identities(bots)
            raise AssertionError("should have stopped")
        except SystemExit:
            pass


def test_no_publish_when_question_about_to_close():
    c = FakeClient()
    q = _q(minutes_left=0.5)
    try:
        asyncio.run(main.publish(_report(q), c))
        raise AssertionError("should have refused")
    except RuntimeError:
        pass
    assert c.calls == []


class ListClient:
    def __init__(self, qs):
        self.qs = qs

    def get_all_open_questions_from_tournament(self, tid):
        return self.qs


def test_selection_fails_closed_and_uses_ledger():
    unreadable = _q(1)
    unreadable.api_json = {"question": {}}
    done = _q(2, history=[{"x": 1}])
    in_ledger = _q(3)
    failed3 = _q(4)
    fresh = _q(5)
    closing = _q(6, minutes_left=3)
    ledger = ({("gated", "3")}, {("gated", "4"): 3})
    got = main.pick_questions(ListClient([unreadable, done, in_ledger, failed3, fresh, closing]), "minibench", "gated", False, ledger)
    assert [q.id_of_question for q in got] == [5]
    assert any("unreadable" in p for p in main.SELECTION_PROBLEMS)  # makes the run exit non-zero
    main.SELECTION_PROBLEMS.clear()


def test_sanitize_removes_credentials():
    s = main.sanitize("error at https://x/y?key=AIzaSyA1234567890abcdefGHIJ and token: abcdefghijklmnop1234")
    assert "AIzaSy" not in s and "abcdefghijklmnop1234" not in s


def test_library_warnings_are_masked():
    import logging

    rec = logging.LogRecord("forecasting_tools.x", logging.WARNING, "f", 1, "draft probability 0.87", None, None)
    main._MaskLibraryWarnings().filter(rec)
    assert "87" not in rec.getMessage()
    info = logging.LogRecord("forecasting_tools.x", logging.INFO, "f", 1, "Posted prediction on question 43325", None, None)
    main._MaskLibraryWarnings().filter(info)
    assert "43325" in info.getMessage()


def test_bold_answer_lines_parse():
    from gatebot.parse import parse_binary

    assert parse_binary("**Probability:** 35%") == 0.35
    assert parse_binary("**Probability**: 35%") == 0.35


# ---- other series (Market Pulse, ACX), 2026-12-03

def _sq(qid, close_minutes, spot_minutes=None, history=()):
    """A question with an API spot_scoring_time (minutes from now)."""
    from datetime import datetime, timedelta, timezone

    q = _q(qid, minutes_left=close_minutes, history=history)
    if spot_minutes is not None:
        spot = datetime.now(timezone.utc) + timedelta(minutes=spot_minutes)
        q.api_json["question"]["spot_scoring_time"] = spot.isoformat()
    return q


def test_market_pulse_ids_follow_quarter_edges_and_floor():
    from datetime import datetime, timezone

    utc = timezone.utc
    assert main.market_pulse_ids(datetime(2026, 12, 3, tzinfo=utc)) == []  # 26q4 below floor, 27q1 looked up from 12-11
    assert main.market_pulse_ids(datetime(2026, 12, 15, tzinfo=utc)) == ["market-pulse-27q1"]
    assert main.market_pulse_ids(datetime(2027, 1, 5, tzinfo=utc)) == ["market-pulse-27q1"]  # prev 26q4 below floor
    assert main.market_pulse_ids(datetime(2027, 2, 1, tzinfo=utc)) == ["market-pulse-27q1"]
    assert main.market_pulse_ids(datetime(2027, 3, 20, tzinfo=utc)) == ["market-pulse-27q1", "market-pulse-27q2"]
    assert main.market_pulse_ids(datetime(2027, 4, 3, tzinfo=utc)) == ["market-pulse-27q1", "market-pulse-27q2"]


def test_bad_market_pulse_setting_does_not_stop_the_run(monkeypatch):
    from datetime import datetime, timezone

    monkeypatch.setattr(main, "MARKET_PULSE_FROM", "2027q1")
    main.SELECTION_PROBLEMS.clear()
    out = main.series_for("tournament", datetime(2027, 1, 10, tzinfo=timezone.utc))
    assert not any(t.startswith("market-pulse") for t in out) and "ACX2027" in out
    assert any("Market Pulse setting" in p for p in main.SELECTION_PROBLEMS)
    main.SELECTION_PROBLEMS.clear()


def test_series_only_in_tournament_mode():
    from datetime import datetime, timezone

    assert main.series_for("minibench", datetime(2027, 1, 10, tzinfo=timezone.utc)) == {}


def test_window_uses_spot_scoring_time_not_close():
    rule = main.SeriesRule(window_hours=12, optional=False)
    # close in 3 days, but scored in 5 hours (MP 26Q4 had 3 such questions)
    early = _sq(11, close_minutes=60 * 72, spot_minutes=60 * 5)
    # close in 6 hours, no spot field -> close time is the moment
    plain = _sq(12, close_minutes=60 * 6)
    # scored in 2 days -> not yet
    later = _sq(13, close_minutes=60 * 60, spot_minutes=60 * 48)
    got = main.pick_questions(ListClient([early, plain, later]), "market-pulse-27q1", "gated", False, (set(), {}), rule)
    assert sorted(q.id_of_question for q in got) == [11, 12]


def test_acx_year_long_question_scored_at_snapshot():
    rule = main.SeriesRule(window_hours=24, optional=False)
    year_long = _sq(14, close_minutes=60 * 24 * 300, spot_minutes=60 * 10)
    got = main.pick_questions(ListClient([year_long]), "ACX2027", "gated", False, (set(), {}), rule)
    assert [q.id_of_question for q in got] == [14]


def test_far_series_question_never_hits_history_check():
    rule = main.SeriesRule(window_hours=12, optional=False)
    far = _sq(15, close_minutes=60 * 24 * 30, spot_minutes=60 * 24 * 20)
    far.api_json["question"].pop("my_forecasts")
    main.SELECTION_PROBLEMS.clear()
    assert main.pick_questions(ListClient([far]), "market-pulse-27q1", "gated", False, (set(), {}), rule) == []
    assert main.SELECTION_PROBLEMS == []


def test_already_forecast_still_skipped_in_series():
    rule = main.SeriesRule(window_hours=12, optional=False)
    done = _sq(16, close_minutes=60, history=[{"x": 1}])
    assert main.pick_questions(ListClient([done]), "market-pulse-27q1", "gated", False, (set(), {}), rule) == []


def test_publish_refuses_after_scoring_deadline():
    from datetime import datetime, timedelta, timezone

    c = FakeClient()
    q = _q(17, minutes_left=60 * 24 * 300)  # closes next year
    try:
        asyncio.run(main.publish(_report(q), c, datetime.now(timezone.utc) + timedelta(seconds=30)))
        raise AssertionError("should have refused")
    except RuntimeError:
        pass
    assert c.calls == []


def test_missing_tournament_page_is_skipped_quietly(monkeypatch):
    # the questions endpoint answers 400 for a tournament that does not exist yet
    # (2026-12-03, market-pulse-27q1), so existence is checked on the project endpoint
    calls = []

    class Client:
        token = "x"

        def get_all_open_questions_from_tournament(self, tid):
            calls.append(tid)
            return []

    monkeypatch.setattr(main, "tournament_exists", lambda token, tid: False)
    assert main.pick_questions(Client(), "market-pulse-27q1", "gated", False, (set(), {}), main.SeriesRule()) == []
    assert calls == []
    main.pick_questions(Client(), "minibench", "gated", False, (set(), {}))  # plain path does not check
    assert calls == ["minibench"]


def test_tournament_exists_404_and_errors(monkeypatch):
    import requests

    class R:
        def __init__(self, code):
            self.status_code = code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise requests.exceptions.HTTPError(str(self.status_code))

    monkeypatch.setattr(main.requests, "get", lambda *a, **k: R(404))
    assert main.tournament_exists("t", "market-pulse-27q1") is False
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: R(200))
    assert main.tournament_exists("t", "market-pulse-26q4") is True
    monkeypatch.setattr(main.requests, "get", lambda *a, **k: R(500))
    try:
        main.tournament_exists("t", "market-pulse-26q4")
        raise AssertionError("server errors must not be silent")
    except requests.exceptions.HTTPError:
        pass


def test_seen_ids_collects_unfiltered_listing():
    seen = set()
    rule = main.SeriesRule(window_hours=48, optional=False)
    far = _q(21, minutes_left=60 * 24 * 10)
    assert main.pick_questions(ListClient([far]), "market-pulse-27q1", "gated", False, (set(), {}), rule, seen_ids=seen) == []
    assert seen == {"21"}  # known as a series question even outside its window
