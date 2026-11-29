import json

import pytest

from debrief import evals, rules
from debrief import transcript as T
from debrief.data import CALLS, DEALS
from debrief.desk import Desk, DeskError


def call(cid):
    return next(c for c in CALLS if c["id"] == cid)


@pytest.mark.parametrize("phrase,ref,want", [
    ("by Wednesday", "2026-11-23T10:00", "2026-11-25"),
    ("Tuesday next week", "2026-11-23T10:00", "2026-12-01"),
    ("before the end of January", "2026-11-24T14:00", "2027-01-31"),
    ("the week of the 8th", "2026-11-24T14:00", "2026-12-08"),
    ("by the 10th of December", "2026-11-26T09:30", "2026-12-10"),
    ("in two weeks", "2026-11-25T11:00", "2026-12-09"),
    ("by end of next week", "2026-11-25T11:00", "2026-12-04"),
    ("tomorrow", "2026-11-26T09:30", "2026-11-27"),
    ("by the middle of next year", "2026-11-23T10:00", None),
])
def test_dates_are_resolved_by_code(phrase, ref, want):
    assert rules.resolve_date(phrase, ref) == want


def test_redaction_removes_personal_numbers():
    text, kinds = T.redact("call me on 555-0142 or card 4111 1111 1111 1111, mail x@y.example")
    assert "555-0142" not in text and "4111" not in text and "x@y" not in text
    assert sorted(kinds) == ["card number", "email address", "phone number"]


def test_quotes_must_exist_and_be_long_enough():
    lines = call("C-101")["lines"]
    assert T.find_quote(lines, "the board wants us under 45") == 4
    assert T.find_quote(lines, "SOC 2 report as well") is None
    assert T.find_quote(lines, "Tuesday afternoon") is None   # too short to count as evidence


def test_owner_follows_who_made_the_promise():
    d = Desk()
    items = d.calls["C-103"]["items"]
    export = next(i for i in items if "sample" in i["text"].lower())
    assert export["owner"] is None and export["waiting_on"] == "c-sam"
    writeup = next(i for i in d.calls["C-101"]["items"] if "NetSuite" in i.get("text", ""))
    assert writeup["owner"] == "priya"   # "I'll ask Priya to…" keeps the person named


def test_amount_must_be_said_and_big_changes_need_the_manager():
    d = Desk()
    a = next(i for i in d.calls["C-103"]["items"] if i.get("field") == "amount")
    assert rules.blocked(a)
    with pytest.raises(DeskError):
        d.decide(a["id"], "maya", True)
    b = next(i for i in d.calls["C-102"]["items"] if i.get("field") == "amount")
    assert b["needs"] == "manager" and b["conflict"]["by"] == "tom"


def test_stage_rules():
    deal = dict(DEALS["D-201"])
    c = call("C-101")
    skip = rules.check_crm({"field": "stage", "value": "Negotiation", "evidence": "the board wants us under 45 by the middle"}, c, c["lines"], deal)
    assert rules.blocked(skip) and "Skips 2 stages" in skip["problems"][0]["text"]
    won = rules.check_crm({"field": "stage", "value": "Closed Won", "evidence": "We're ready to move forward for all six practices."},
                          call("C-105"), call("C-105")["lines"], dict(DEALS["D-205"]))
    assert not rules.blocked(won) and won["needs"] == "manager"


def test_full_review_and_sync_flow():
    d = Desk()
    e = d.calls["C-102"]
    with pytest.raises(DeskError):
        d.sync("C-102", "maya")
    d.accept_clean("C-102", "maya")
    amount = next(i for i in e["items"] if i.get("field") == "amount")
    email = next(i for i in e["items"] if i["kind"] == "email")
    d.resolve_conflict(amount["id"], "maya", "call")
    d.decide(amount["id"], "maya", True)
    d.edit(email["id"], "maya", body=email["body"].replace(", and we'll hold the 2026 rate for the second year", ""))
    d.decide(email["id"], "maya", True)
    assert e["status"] == "manager"
    d.decide(amount["id"], "tom", True)
    assert e["status"] == "ready"
    out = d.sync("C-102", "maya")
    assert d.crm.get("D-202")["amount"] == 48000 and d.crm.get("D-202")["stage"] == "Negotiation"
    assert any("Read back" == s["step"] and s["ok"] for s in out["steps"])
    assert len(d.tasks.tasks) == 4 and len(d.mail.drafts) == 1
    with pytest.raises(DeskError):
        d.edit(email["id"], "maya", body="changed")


def test_failed_call_has_no_proposals():
    d = Desk()
    e = d.calls["C-106"]
    assert e["status"] == "failed" and not e["items"]
    with pytest.raises(DeskError):
        d.sync("C-106", "maya")


def test_live_schema_is_valid_json_and_matches_recorded_shape():
    from pathlib import Path
    schema = json.loads((Path(__file__).parent.parent / "debrief" / "schema.json").read_text())
    rec = json.loads((Path(__file__).parent.parent / "debrief" / "recorded.json").read_text())
    for cid, out in rec.items():
        if cid.startswith("_"):
            continue
        assert set(schema["required"]) <= set(out)


def test_evals_pass():
    r = evals.run()
    assert r["ok"], json.dumps(r)
