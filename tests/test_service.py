import json

import pytest

from debrief import crms
from debrief import sources as SRC
from debrief.data import CALLS, DEALS
from debrief.platform.auth import Forbidden
from debrief.platform.store import Store
from debrief.service import Service, demo_run, zoom_body


@pytest.fixture(scope="module")
def svc():
    return demo_run()


def call(svc, cid):
    return svc.s.get("calls", cid)


@pytest.mark.parametrize("source", SRC.SOURCES)
def test_every_platform_round_trips_to_the_same_transcript(source):
    for c in CALLS:
        if not c["lines"]:
            continue
        lines, _, unknown = SRC.match_speakers(SRC.parse(source, SRC.render(c, source)), DEALS[c["deal"]]["contacts"])
        assert [(x["t"], x["who"], x["text"]) for x in lines] == [(x["t"], x["who"], x["text"]) for x in c["lines"]]
        assert not unknown


def test_unknown_speaker_is_flagged_not_guessed():
    lines, speakers, unknown = SRC.match_speakers([{"t": 1, "name": "Jordan", "email": None, "text": "hi"}], [])
    assert lines[0]["who"] == "unknown:Jordan" and unknown == ["Jordan"]


def test_gates(svc):
    assert call(svc, "C-107")["_status"] == "skipped"
    assert call(svc, "C-108")["_status"] == "held" and call(svc, "C-108")["unknown"] == ["Jordan"]
    assert call(svc, "C-106")["_status"] == "no transcript"
    assert "C-107" not in svc.desk.calls and "C-108" not in svc.desk.calls


def test_consent_releases_a_held_call():
    s = Service()
    b = json.dumps({"meetingId": "C-108"}).encode()
    s.webhook("Fireflies", {"x-hub-signature": SRC.fireflies_signature(s.s.setting("fireflies_secret"), b)}, b)
    s.jobs.run_due()
    assert s.s.get("calls", "C-108")["_status"] == "held"
    with pytest.raises(Forbidden):
        s.confirm_consent("sara", "C-108")
    with pytest.raises(Forbidden):
        s.confirm_consent("priya", "C-108")          # not her deal
    s.confirm_consent("maya", "C-108")
    s.jobs.run_due()
    assert s.s.get("calls", "C-108")["_status"] == "ingested"


def test_webhooks_signed_deduplicated_and_validated(svc):
    assert sum(1 for a in svc.audit.entries() if a["action"] == "recording.duplicate" and a["target"] == "call:C-101") == 1
    assert any(a["action"] == "webhook.rejected" for a in svc.audit.entries())
    v = SRC.zoom_url_validation("s", "abc")
    assert v["plainToken"] == "abc" and len(v["encryptedToken"]) == 64
    b = zoom_body("C-103")
    assert SRC.verify("Zoom", "s", {"x-zm-request-timestamp": "1", "x-zm-signature": SRC.zoom_signature("s", "1", b)}, b)
    assert not SRC.verify("Zoom", "s", {"x-zm-request-timestamp": "2", "x-zm-signature": SRC.zoom_signature("s", "1", b)}, b)


def test_retries_and_error_queue(svc):
    jobs = svc.jobs.list()
    zoom = next(j for j in jobs if j["payload"].get("call") == "C-103")
    assert zoom["status"] == "done" and zoom["attempts"] == 2              # transcript not ready, then fetched
    sync = next(j for j in jobs if j["kind"] == "crm.sync" and j["payload"]["call"] == "C-105")
    assert sync["status"] == "done" and sync["attempts"] == 2              # HubSpot 502, then synced
    dead = next(j for j in jobs if j["payload"].get("call") == "C-109")
    assert dead["status"] == "dropped"


def test_review_roles(svc):
    denied = {a["actor"] for a in svc.audit.entries() if a["action"] == "denied"}
    assert {"priya", "maya", "tom"} <= denied
    assert any(a["action"] == "item.approved" and a["actor"] == "tom" for a in svc.audit.entries())
    assert call(svc, "C-102")["_status"] == "synced" and call(svc, "C-105")["_status"] == "synced"


def test_sync_reads_back_and_never_sends_email(svc):
    s = svc.s.get("syncs", "C-105")
    assert any(st["step"] == "Read back" and st["ok"] for st in s["steps"])
    assert all(d.get("status", "draft") == "draft" for d in svc.desk.mail.drafts)


@pytest.mark.parametrize("crm", list(crms.CRMS))
def test_crm_mapping_round_trips(crm):
    fields = {"stage": "Negotiation", "amount": 48000, "close_date": "2026-12-31", "next_step": "Send order form"}
    assert crms.from_crm(crm, crms.to_crm(crm, fields)) == fields
    won = crms.from_crm(crm, crms.to_crm(crm, {"stage": "Closed Won"}))
    assert won == {"stage": "Closed Won"}
    reqs = crms.requests(crm, "D-205", fields, "note", [{"text": "Send the order form", "owner": "maya", "due": "2026-11-24"}], "C-105-r1")
    assert [r["method"] for r in reqs] == ["PATCH", "GET", "POST", "POST"]
    assert len({r["key"] for r in reqs}) == 4


def test_unmapped_field_is_refused_before_writing():
    with pytest.raises(ValueError):
        crms.to_crm("hubspot", {"budget_owner": "x"})


def test_audit_and_secrets(svc):
    assert svc.audit.verify()["ok"]
    snap = json.dumps(svc.snapshot())
    assert "demo-zoom-secret" not in snap and "demo-fireflies-secret" not in snap


def test_api_smoke():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app

    clock = [1795161600.0]
    c = TestClient(make_app(Service(Store(clock=lambda: clock[0]))))
    b = zoom_body("C-103")
    ts = "1795161600"
    assert c.post("/api/sources/zoom/events", content=b, headers={"x-zm-request-timestamp": ts, "x-zm-signature": "v0=bad"}).status_code == 401
    ok = c.post("/api/sources/zoom/events", content=b, headers={"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature("demo-zoom-secret", ts, b)})
    assert ok.status_code == 200
    assert c.get("/api/calls", headers={"X-User": "sara"}).json()["items"][0]["id"] == "C-103"
    assert c.put("/api/settings/crm", json={"value": "pipedrive"}, headers={"X-User": "maya"}).status_code == 403
    assert c.put("/api/settings/crm", json={"value": "pipedrive"}, headers={"X-User": "lin"}).status_code == 200
    assert c.get("/api/health").json()["crm"] == "pipedrive"
