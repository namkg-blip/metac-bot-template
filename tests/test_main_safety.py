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


def test_comment_is_posted_before_forecast():
    c = FakeClient()
    asyncio.run(main.publish(_report(_q()), c))
    assert [x[0] for x in c.calls] == ["comment", "forecast"]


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


def test_sanitize_removes_credentials():
    s = main.sanitize("error at https://x/y?key=AIzaSyA1234567890abcdefGHIJ and token: abcdefghijklmnop1234")
    assert "AIzaSy" not in s and "abcdefghijklmnop1234" not in s
