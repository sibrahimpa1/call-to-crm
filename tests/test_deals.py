"""Across calls: promises, changed facts, the buying group, the forecast and undo."""
import copy

import pytest

from debrief import deals, past
from debrief.data import DEALS, TODAY
from debrief.desk import Desk
from debrief.platform.auth import Forbidden
from debrief.service import Conflict, Service
from debrief.platform.store import Store

T0 = 1795161600.0
NO = {"rep": "pipeline"}


def view(d, deal, state=NO, today=TODAY):
    return deals.view(deal, d.crm.get(deal), d.entries(deal), state, today)


def promise(v, pid):
    return next(p for p in v["promises"] if p["id"] == pid)


@pytest.fixture
def svc():
    s = Service(Store(clock=lambda: T0))
    for cid in ("C-101", "C-102", "C-103", "C-104", "C-105"):
        s.poll("Gong", cid)
    s.jobs.run_due()
    return s


# ---------------------------------------------------------------- reading a call
def test_only_what_the_call_backs_gets_in():
    lines = [{"t": 1, "who": "maya", "text": "I'll send the plan by Friday. The price is $9,000 a year."}, {"t": 5, "who": "c-dana", "text": "Greg Moss signs everything here. It looks good to me."}]
    call = {"id": "C-1", "at": "2026-11-23T10:00"}
    r = deals.check_read(call, lines, {
        "promises": [{"text": "Send", "by": "c-dana", "due_phrase": "by Monday", "about": ["plan", "invoice"], "evidence": "I'll send the plan by Friday"},
                     {"text": "Refund", "by": "maya", "about": ["refund"], "evidence": "We will refund you"}],
        "facts": [{"key": "price", "value": 9000, "evidence": "The price is $9,000 a year."}, {"key": "budget", "value": 9000, "evidence": "The price is $9,000 a year."},
                  {"key": "price", "value": 8000, "evidence": "The price is $9,000 a year."}],
        "people": [{"name": "Greg Moss", "role": "signer", "evidence": "Greg Moss signs everything here.", "stance": "for", "stance_evidence": "It looks good to me."},
                   {"name": "Paul Reed", "role": "legal", "evidence": "Greg Moss signs everything here."}, {"name": "Greg Moss", "role": "king", "evidence": "Greg Moss signs everything here."}]}, ["c-dana"])
    p = r["promises"][0]
    assert (p["by"], p["due"], p["about"]) == ("maya", None, ["plan"])       # the speaker owes it; a date nobody said is no date
    assert [f["key"] for f in r["facts"]] == ["price"]
    assert [(x["name"], x["stance"]) for x in r["people"]] == [("Greg Moss", None)]
    assert [x["why"] for x in r["dropped"]] == ["the quote isn't in the call", "said by the wrong side", "the quoted line doesn't say it",
                                                "a stance needs that person's own words", "the quoted line isn't about them", "the quoted line isn't about them"]


# ---------------------------------------------------------------- promises and facts
def test_a_promise_is_settled_by_a_later_line():
    d = Desk()
    v = view(d, "D-202")
    broken = promise(v, "C-092-p2")
    e = d.calls[broken["evidence"]["call"]]
    assert broken["state"] == "broken" and "security questionnaire" in e["lines"][broken["evidence"]["line"]]["text"]
    assert promise(v, "C-092-p1")["state"] == "kept" and v["tally"]["us"]["broken"] == 1
    assert promise(view(d, "D-204"), "C-094-p2")["moved_to"] == "C-104-p2"


def test_a_promise_with_no_later_word_is_overdue_only_after_its_date():
    d = Desk()
    assert promise(view(d, "D-201", today="2026-11-13"), "C-091-p1")["state"] == "open"
    p = promise(view(d, "D-201", today="2026-11-14"), "C-091-p1")
    assert (p["state"], p["late"]) == ("overdue", 1)


def test_bringing_someone_is_kept_when_they_speak_on_the_next_call():
    d = Desk()
    assert promise(view(d, "D-203"), "C-093-p1")["state"] == "kept"
    e = copy.deepcopy(d.entries("D-203"))
    del e[-1]["call"]["speakers"]["priya"]
    assert promise(deals.view("D-203", d.crm.get("D-203"), e, NO, TODAY), "C-093-p1")["state"] == "broken"


def test_the_reviewers_decision_beats_the_model():
    d = Desk()
    amount = next(i for i in d.calls["C-102"]["items"] if i.get("field") == "amount")
    price = lambda: next(f for f in view(d, "D-202")["facts"] if f["key"] == "price")  # noqa: E731
    assert [x["value"] for x in price()["values"]] == [36000, 48000]
    d.decide(amount["id"], "maya", False)
    assert [x["value"] for x in price()["values"]] == [36000] and not price()["changed"]


# ---------------------------------------------------------------- buying group
def test_gaps_name_who_to_ask_and_become_one_task(svc):
    v = svc.deal("maya", "D-201")
    g = next(x for x in v["gaps"] if x["person"] == "Greg Moss")
    assert (g["ask"], g["role"]) == ("c-dana", "signer")
    before = len(svc.desk.tasks.tasks)
    v = svc.plan_gap("maya", "D-201", g["id"], v["version"])
    svc.plan_gap("maya", "D-201", g["id"])
    assert len(svc.desk.tasks.tasks) == before + 1
    assert svc.desk.tasks.tasks[-1]["title"] == "Ask Dana Whitfield to bring Greg Moss to the next call"
    assert next(x for x in v["gaps"] if x["id"] == g["id"])["task"]


def test_a_role_set_by_hand_wins_and_can_be_taken_back(svc):
    v = svc.set_role("maya", "D-203", "Sam Okafor", "sponsor")
    assert "unknown:sponsor" not in {g["id"] for g in v["gaps"]}
    v = svc.set_role("maya", "D-203", "Sam Okafor", None, v["version"])
    assert "unknown:sponsor" in {g["id"] for g in v["gaps"]}
    with pytest.raises(ValueError):
        svc.set_role("maya", "D-203", "Sam Okafor", "king")
    with pytest.raises(KeyError):
        svc.set_role("maya", "D-203", "Nobody", "signer")


# ---------------------------------------------------------------- forecast
def test_the_calls_back_less_than_the_reps_commit(svc):
    f = svc.forecast("tom")
    r = {x["deal"]: x for x in f["rows"]}
    assert (r["D-202"]["backed"], r["D-204"]["backed"], r["D-205"]["backed"]) == ("later", "best", "commit")
    assert (f["total"]["rep"], f["total"]["backed"], f["total"]["best"]) == (91600, 21600, 27000)
    assert f["total"]["short"] == 130000 - 45000 - 21600
    for row in f["rows"]:                                              # every failed or passed check with a line points at a real one
        for c in row["checks"]:
            if c["evidence"]:
                e = next(x for x in svc.desk.entries() if x["call"]["id"] == c["evidence"]["call"])
                assert e["lines"][c["evidence"]["line"]]["text"]


def test_what_if_saves_nothing(svc):
    f = svc.forecast("tom", ["D-204:yes", "D-204:promises", "D-204:rival", "D-999:yes", "junk"])
    row = next(x for x in f["rows"] if x["deal"] == "D-204")
    assert row["backed"] == "commit" and sum(c["assumed"] for c in row["checks"]) == 3 and f["total"]["backed"] == 48600
    assert svc.forecast("tom")["total"]["backed"] == 21600


def test_keeping_the_promise_moves_the_forecast(svc):
    owed = lambda: next(c for c in svc.deal("maya", "D-202")["forecast"]["checks"] if c["id"] == "promises")["ok"]  # noqa: E731
    assert not owed()
    v = svc.mark_promise("maya", "C-092-p2", "kept")
    assert promise(v, "C-092-p2")["marked_by"] == "maya" and owed()
    svc.mark_promise("maya", "C-092-p2", None, v["version"])
    assert not owed()


def test_the_manager_calls_it_next_to_the_rep_with_a_reason(svc):
    with pytest.raises(ValueError):
        svc.call_deal("tom", "D-202", "best")
    v = svc.call_deal("tom", "D-202", "best", "Board meets in January")
    assert (v["forecast"]["rep"], v["forecast"]["manager"]["call"]) == ("commit", "best")
    f = svc.forecast("tom")["total"]
    assert (f["rep"], f["manager"]) == (91600, 51600)
    v = svc.call_deal("maya", "D-202", "pipeline", expect=v["version"])
    assert v["forecast"]["manager"]["call"] == "best"
    with pytest.raises(Conflict):
        svc.call_deal("maya", "D-202", "commit", expect=0)
    with pytest.raises(ValueError):
        svc.call_deal("maya", "D-202", "certain")
    assert svc.call_deal("tom", "D-202", None)["forecast"]["manager"] is None
    assert svc.audit.entries()[0]["action"] == "forecast.called"


def test_deal_work_is_for_its_owner_and_the_manager(svc):
    for who, deal, err in (("priya", "D-203", Forbidden), ("priya", "D-202", KeyError), ("lin", "D-202", Forbidden)):
        with pytest.raises(err):
            svc.call_deal(who, deal, "commit")
        with pytest.raises(err):
            svc.plan_gap(who, deal, "deal")
    with pytest.raises(KeyError):
        svc.deal("priya", "D-202")
    assert [r["deal"] for r in svc.forecast("priya")["rows"]] == ["D-203"]
    with pytest.raises(KeyError):
        svc.mark_promise("maya", "C-999-p1", "kept")


# ---------------------------------------------------------------- undo
def states(svc, cid):
    return {i["id"]: i["state"] for i in svc.desk.calls[cid]["items"]}


def test_accepting_everything_is_one_step_to_undo(svc):
    before = states(svc, "C-101")
    assert svc.accept_clean("maya", "C-101") > 3
    assert svc.call_detail("maya", "C-101")["can_undo"]
    svc.undo("maya", "C-101")
    assert states(svc, "C-101") == before and svc.desk.calls["C-101"]["status"] == "review"
    with pytest.raises(ValueError):
        svc.undo("maya", "C-101")


def test_undo_puts_an_edited_value_back(svc):
    it = next(i for i in svc.desk.calls["C-101"]["items"] if i.get("field") == "next_step")
    was = it["to"]
    svc.edit("maya", it["id"], {"to": "Something else"})
    svc.undo("maya", "C-101")
    assert next(i for i in svc.desk.calls["C-101"]["items"] if i["id"] == it["id"])["to"] == was


def test_undo_takes_a_request_back_from_the_manager(svc):
    amount = next(i["id"] for i in svc.desk.calls["C-102"]["items"] if i.get("field") == "amount")
    svc.resolve_conflict("maya", amount, "call")
    svc.decide("maya", amount, True)
    svc.jobs.run_due()
    assert states(svc, "C-102")[amount] == "awaiting_manager"
    svc.undo("maya", "C-102")
    svc.jobs.run_due()
    assert states(svc, "C-102")[amount] == "proposed" and "withdrew amount" in svc.adapters["slack"].sent[-1]["text"]
    svc.decide("maya", amount, True)
    svc.jobs.run_due()
    assert "withdrew" not in svc.adapters["slack"].sent[-1]["text"]     # asked again


def test_undo_stops_at_a_sync_and_at_someone_elses_step(svc):
    svc.accept_clean("maya", "C-105")
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    with pytest.raises(ValueError, match="already synced"):
        svc.undo("maya", "C-105")
    first = next(i["id"] for i in svc.desk.calls["C-101"]["items"] if i["state"] == "proposed" and not i["problems"])
    svc.decide("maya", first, True)
    with pytest.raises(ValueError, match="Maya Chen made the last change"):
        svc.undo("tom", "C-101")
    with pytest.raises(Forbidden):
        svc.undo("priya", "C-101")


# ---------------------------------------------------------------- earlier calls and the API
def test_earlier_calls_are_searchable_and_read_only(svc):
    assert any(h["call"] == "C-092" for h in svc.search("maya", "security questionnaire")["hits"])
    d = svc.call_detail("maya", "C-092")
    assert d["review"]["status"] == "synced" and not d["can_undo"] and not d["review"]["items"]
    assert "C-092" not in svc.desk.calls and set(DEALS) >= {c["deal"] for c in past.PAST}


def test_api_round_trip(svc):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app
    c, m = TestClient(make_app(svc)), {"X-User": "maya"}
    v = c.get("/api/deals/D-202", headers=m).json()
    r = c.put("/api/promises/C-092-p2", json={"state": "kept"}, headers=dict(m, **{"If-Match": str(v["version"])}))
    assert r.status_code == 200 and r.json()["version"] == v["version"] + 1
    assert c.put("/api/deals/D-202/call", json={"call": "best"}, headers=dict(m, **{"If-Match": str(v["version"])})).status_code == 409
    assert c.put("/api/deals/D-202/call", json={"call": ["x"]}, headers=m).status_code == 422
    assert c.put("/api/deals/D-202/role", json={"name": {"a": 1}, "role": "signer"}, headers=m).status_code in (404, 422)
    assert c.post("/api/deals/D-202/task", json={}, headers=m).status_code == 404
    assert c.get("/api/deals/D-202", headers={"X-User": "priya"}).status_code == 404
    assert c.get("/api/forecast", params={"assume": "D-204:yes"}, headers=m).json()["total"]["backed"] == 21600
    c.post("/api/calls/C-101/accept-clean", headers=m)
    assert c.post("/api/calls/C-101/undo", headers=m).json()["status"] == "review"
    assert c.post("/api/calls/C-101/undo", headers=m).status_code == 422
