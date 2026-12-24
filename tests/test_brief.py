"""The brief for the next call: what to raise, in order, each with the line behind it."""
import copy

import pytest

from debrief import brief, past
from debrief.data import DEALS, TODAY
from debrief.desk import Desk
from debrief.platform.store import Store
from debrief.service import Service

STATE = {"marks": past.MARKS}


def make(deal, d=None, entries=None):
    d = d or Desk()
    return brief.brief(deal, d.crm.get(deal), entries or d.entries(deal), STATE, TODAY)


def test_alder_opens_with_the_question_we_put_off():
    b = make("D-202")
    assert [p["kind"] for p in b["points"]] == ["answer", "owe", "owe", "owe", "confirm", "confirm", "meet", "meet", "meet", "close"]
    q = b["points"][0]
    assert "hold the 2026 rate" in q["text"] and q["evidence"]["call"] == "C-102"
    assert [p["text"] for p in b["points"]].count("Send the security questionnaire answers") == 1        # promised twice, raised once
    assert (b["last"]["call"], b["last"]["days"], b["with"]) == ("C-102", 3, ["Elena Brooks"])


def test_an_answered_question_is_not_raised():
    d = Desk()
    ents = [copy.deepcopy(e) for e in d.entries("D-202")]
    q = make("D-202")["points"][0]["evidence"]["line"]
    ents[-1]["lines"][q + 1]["text"] = "Yes, the 2026 rate stays for year two."
    assert "answer" not in [p["kind"] for p in make("D-202", d, ents)["points"]]


def test_every_quote_points_at_a_real_line():
    d = Desk()
    for deal in DEALS:
        for p in make(deal, d)["points"]:
            if p["evidence"]:
                e = next(e for e in d.entries(deal) if e["call"]["id"] == p["evidence"]["call"])
                assert e["lines"][p["evidence"]["line"]]["text"]


def test_a_closed_deal_and_a_silent_one_have_nothing_to_raise():
    d = Desk()
    d.crm.deals["D-202"]["stage"] = "Closed Lost"
    assert make("D-202", d)["points"] == [] and make("D-206", d)["last"] is None


def test_text_reads_on_its_own():
    t = brief.text(make("D-204"), TODAY)
    assert t.startswith("Ferro Tools: next call\nLast call Nov 26:") and "Corvid Pay" in t and "\nConfirm\n- The price, $27,000 (The CRM says $30,000)" in t


def test_api_shows_it_only_to_people_on_the_deal():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app
    svc = Service(Store(clock=lambda: 1795161600.0))
    for cid in ("C-102", "C-103"):
        svc.poll("Gong", cid)
    svc.jobs.run_due()
    c = TestClient(make_app(svc))
    got = c.get("/api/deals/D-202/brief", headers={"X-User": "maya"})
    assert got.status_code == 200 and got.json()["points"][0]["kind"] == "answer" and got.json()["text"].startswith("Alder Health Clinics")
    assert c.get("/api/deals/D-202/brief", headers={"X-User": "priya"}).status_code == 404
    assert c.get("/api/deals/D-203/brief", headers={"X-User": "priya"}).status_code == 200       # on the call, so on the deal
    assert c.get("/api/deals/D-999/brief", headers={"X-User": "tom"}).status_code == 404
    assert c.get("/api/deals/D-202/brief").status_code == 401
