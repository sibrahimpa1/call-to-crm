"""Third pass: spoken dates and amounts, closed deals, a real yes, and syncs that outlive an outage."""
import copy

import pytest

from debrief import deals, desk as desk_mod, past, risk, rules
from debrief import transcript as T
from debrief.data import DEALS, TODAY
from debrief.desk import Desk
from debrief.platform.store import Store
from debrief.service import Service

T0 = 1795161600.0


@pytest.fixture
def svc():
    clock = [T0]
    s = Service(Store(clock=lambda: clock[0]))
    s.tick = lambda sec: clock.__setitem__(0, clock[0] + sec)
    for cid in ("C-101", "C-102", "C-103", "C-104", "C-105"):
        s.poll("Gong", cid)
    s.jobs.run_due()
    return s


@pytest.mark.parametrize("phrase,want", [
    ("by the end of January 2027", "2027-01-31"), ("January 31, 2028", "2028-01-31"), ("by 10 December", "2026-12-10"), ("December 19th", "2026-12-19"),
    ("before January", "2026-12-31"), ("before the end of January", "2027-01-31"), ("by mid January", None), ("by early January", None),
    ("the day after tomorrow", "2026-11-26"), ("tomorrow", "2026-11-25"), ("end of March next year", "2027-03-31"), ("by March 2027", "2027-03-31")])
def test_spoken_dates(phrase, want):
    assert rules.resolve_date(phrase, "2026-11-24T14:00") == want


@pytest.mark.parametrize("text,want", [
    ("It's $1.2M a year", [1200000]), ("about $2 million", [2000000]), ("$30 kids tickets", [30]), ("$30k", [30000]), ("$48,000, onboarding included", [48000]),
    ("$1.15m now", [1150000]), ("$5 more", [5]), ("$12 Thousand", [12000])])
def test_spoken_amounts(text, want):
    assert T.money(text) == want


def closing(line, who):
    call = {"id": "X", "at": "2026-11-24T14:00", "speakers": {"maya": "Maya Chen", "c-elena": "Elena Brooks"}, "deal": "D-202"}
    lines = [{"t": 1, "who": who, "text": line}]
    r = rules.check_crm({"field": "stage", "value": "Closed Won", "evidence": line}, call, lines, dict(DEALS["D-202"], stage="Negotiation", history=[]))
    return [p for p in r["problems"] if p["level"] == "block"]


def test_only_the_customers_own_yes_closes_a_deal():
    assert not closing("Yes, let’s do it, send the paperwork over.", "c-elena")
    assert closing("Great, so go ahead and sign it when you can.", "maya")            # our own words
    assert closing("We haven't signed anything with you yet.", "c-elena")
    assert closing("If the price holds then we agree on the terms.", "c-elena")
    assert closing("Should we go ahead with this one now?", "c-elena")
    assert closing("I can't go ahead before the board meets.", "c-elena")


def test_a_no_is_not_a_yes_in_the_forecast():
    d = Desk()
    ents = [copy.deepcopy(e) for e in d.entries("D-205")]
    for e in ents:
        for ln in e["lines"]:
            if rules.SIGNED.search(ln["text"]):
                ln["text"] = "We are not ready to move forward yet."
    r = deals.row("D-205", d.crm.get("D-205"), ents, {"rep": "commit"}, TODAY, past.QUARTER["end"])
    assert not next(c for c in r["checks"] if c["id"] == "yes")["ok"] and r["backed"] != "commit"


@pytest.mark.parametrize("stage,won", [("Closed Lost", 0), ("Closed Won", 21600)])
def test_a_closed_deal_leaves_the_open_forecast(stage, won):
    d = Desk()
    states = {k: {"rep": v, "marks": past.MARKS} for k, v in past.REP_CALLS.items()}
    before = deals.forecast(d.crm.deals, d.entries(), states, TODAY, past.QUARTER)["total"]
    d.crm.deals["D-205"].update(stage=stage, amount=21600)
    f = deals.forecast(d.crm.deals, d.entries(), states, TODAY, past.QUARTER)
    assert f["total"]["rep"] == before["rep"] - 21600 and f["total"]["backed"] == before["backed"] - 21600
    assert f["total"]["won"] == past.QUARTER["won"] + won
    assert "D-205" not in [m["deal"] for m in f["moves"]]
    assert deals.view("D-205", d.crm.get("D-205"), d.entries("D-205"), {}, TODAY)["gaps"] == []
    r = risk.assess("D-205", d.crm.get("D-205"), d.entries("D-205"), "2027-02-01")
    assert (r["score"], r["signals"]) == (0, [])


def ready(svc, cid="C-105"):
    svc.accept_clean("maya", cid)
    assert svc.desk.calls[cid]["status"] == "ready"


def test_a_sync_that_died_can_be_asked_for_again(svc):
    ready(svc)
    svc.adapters["crm"].fail_next(4, ConnectionError("HubSpot 502"))
    svc.request_sync("maya", "C-105")
    for _ in range(6):
        svc.jobs.run_due()
        svc.tick(3600)
    assert svc.jobs.list("dead") and svc.desk.calls["C-105"]["status"] == "ready"
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced"


def test_a_dropped_sync_can_be_asked_for_again(svc):
    ready(svc)
    svc.adapters["crm"].fail_next(1, ConnectionError("HubSpot 502"))
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    svc.error_action("lin", svc.jobs.list("retry")[0]["id"], "drop")
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced"


def test_a_waiting_retry_does_not_sync_a_review_that_changed(svc):
    ready(svc)
    svc.adapters["crm"].fail_next(1, ConnectionError("HubSpot 502"))
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    it = next(i for i in svc.desk.calls["C-105"]["items"] if i["kind"] == "action")
    svc.decide("maya", it["id"], False)                      # still 'ready', but not what was asked to sync
    svc.tick(3600)
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "ready"
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced"


def test_a_second_accept_does_not_take_back_the_managers_approval(svc):
    svc.resolve_conflict("maya", amount(svc)["id"], "call")
    svc.decide("maya", amount(svc)["id"], True)
    svc.decide("tom", amount(svc)["id"], True)
    svc.decide("maya", amount(svc)["id"], True)
    assert (amount(svc)["state"], amount(svc)["decided_by"]) == ("accepted", "tom")


def amount(svc):
    return next(i for i in svc.desk.calls["C-102"]["items"] if i.get("field") == "amount")


def test_the_receipt_says_when_the_sync_ran_and_whose_mailbox(svc):
    ready(svc)
    svc.tick(3 * 86400)
    svc.request_sync("tom", "C-105")
    svc.jobs.run_due()
    s = svc.desk.calls["C-105"]["synced"]
    assert s["at"][:10] == "2026-11-23"
    assert "Maya's mailbox" in next(x for x in s["steps"] if x["step"] == "Email")["detail"]


def test_the_call_note_uses_what_the_model_wrote(monkeypatch):
    real = desk_mod.extract
    monkeypatch.setattr(desk_mod, "extract", lambda call, lines: dict(real(call, lines), summary="A live summary."))
    d = Desk()
    d.accept_clean("C-105", "maya")
    d.sync("C-105", "maya")
    assert d.crm.notes[0]["text"].startswith("A live summary.")


@pytest.mark.parametrize("value", [None, "48000", True])
def test_an_amount_that_is_not_a_number_is_blocked_not_a_crash(value):
    call = {"id": "X", "at": "2026-11-24T14:00", "speakers": {}, "deal": "D-202"}
    lines = [{"t": 1, "who": "maya", "text": "The annual price is $48,000 for you."}]
    r = rules.check_crm({"field": "amount", "value": value, "evidence": lines[0]["text"]}, call, lines, dict(DEALS["D-202"], history=[]))
    assert rules.blocked(r)


def test_keeping_the_crm_amount_does_not_bring_back_an_older_price(svc):
    """Alder heard $36,000, then $48,000; Tom set $40,000 in the CRM and the reviewer kept it."""
    svc.resolve_conflict("maya", amount(svc)["id"], "crm")
    row = next(r for r in svc.forecast("tom")["rows"] if r["deal"] == "D-202")
    assert row["amount"] == 40000
