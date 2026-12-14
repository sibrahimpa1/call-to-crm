"""Round 2: review state that survives a restart, If-Match, edits re-checked, the manager threshold as
a setting with a what-if, webhooks with an age window and handled once, the deal risk watch, the call
search, outgoing webhooks, API keys, rate limits, exports, the digest and the worker tick."""
import csv
import io
import json

import pytest

from debrief import sources as SRC
from debrief.platform.access import sign
from debrief.platform.auth import Forbidden
from debrief.platform.store import MIGRATIONS, Conflict, Store
from debrief.service import Service, demo_run, zoom_body

T0 = 1795161600.0


@pytest.fixture(scope="module")
def week():
    return demo_run()


def fresh(path=":memory:", t=T0):
    clock = [t]
    svc = Service(Store(path, clock=lambda: clock[0]))
    return svc, clock


def reviewed(svc, *calls):
    for cid in calls:
        svc.poll("Gong", cid)
    svc.jobs.run_due()


def test_migrations_are_ordered_and_recorded():
    s = Store()
    assert s.schema_version() == MIGRATIONS[-1][0]
    assert [v for v, _ in MIGRATIONS] == sorted(v for v, _ in MIGRATIONS)


def test_review_survives_a_restart(tmp_path):
    db = str(tmp_path / "d.db")
    svc, _ = fresh(db)
    reviewed(svc, "C-102")
    svc.accept_clean("maya", "C-102")
    amount = next(i for i in svc.desk.calls["C-102"]["items"] if i.get("field") == "amount")
    svc.resolve_conflict("maya", amount["id"], "call")
    svc.decide("maya", amount["id"], True)
    again, _ = fresh(db)
    e = again.desk.calls["C-102"]
    assert next(i for i in e["items"] if i["id"] == amount["id"])["state"] == "awaiting_manager"
    assert sum(i["state"] == "accepted" for i in e["items"]) == sum(i["state"] == "accepted" for i in svc.desk.calls["C-102"]["items"])
    again.decide("tom", amount["id"], True)                 # the manager approves after the restart
    assert again.desk.calls["C-102"]["status"] in ("review", "ready")


def test_if_match_refuses_a_stale_version():
    svc, _ = fresh()
    reviewed(svc, "C-101")
    v = svc.version("C-101")
    item = svc.desk.calls["C-101"]["items"][0]["id"]
    svc.decide("maya", item, True, expect=v)
    with pytest.raises(Conflict):
        svc.decide("maya", svc.desk.calls["C-101"]["items"][1]["id"], True, expect=v)


def test_edit_is_rechecked_and_owner_enforced():
    svc, _ = fresh()
    reviewed(svc, "C-103")
    amount = next(i for i in svc.desk.calls["C-103"]["items"] if i.get("field") == "amount")
    assert any(p["level"] == "block" for p in amount["problems"])
    with pytest.raises(Forbidden):
        svc.edit("priya", amount["id"], {"to": 18000})
    with pytest.raises(ValueError):
        svc.edit("maya", amount["id"], {"subject": "x"})
    task = next(i for i in svc.desk.calls["C-103"]["items"] if i["kind"] == "action" and i.get("owner") == "maya")
    with pytest.raises(ValueError):
        svc.edit("maya", task["id"], {"owner": "someone-else"})
    assert any(a["action"] == "denied" and a["actor"] == "priya" for a in svc.audit.entries())


def test_threshold_what_if_then_apply():
    svc, _ = fresh()
    reviewed(svc, "C-102", "C-104")
    p = svc.threshold_preview(30)
    alder = next(x for x in p["items"] if x["call"] == "C-102")
    assert alder["change_pct"] == 20 and alder["now"] and not alder["would"] and alder["item"] in p["no_longer_manager"]
    assert svc.desk.rules["manager_amount_change_pct"] == 20        # a preview changes nothing
    with pytest.raises(Forbidden):
        svc.update_setting("tom", "manager_amount_change_pct", 30)
    d = svc.update_setting("lin", "manager_amount_change_pct", 30)
    assert alder["item"] in d["rechecked"]
    assert next(i for i in svc.desk.calls["C-102"]["items"] if i["id"] == alder["item"])["needs"] == "ae"
    assert svc.threshold_preview(10)["newly_manager"]                 # Ferro's -10% would need Tom at 10%


@pytest.mark.parametrize("key,value", [("manager_amount_change_pct", 2), ("manager_amount_change_pct", "30"), ("rate_per_minute", 5),
                                       ("risk_alert_level", "low"), ("crm", "zoho"), ("max_attempts", True)])
def test_settings_have_ranges(key, value):
    svc, _ = fresh()
    with pytest.raises(ValueError):
        svc.update_setting("lin", key, value)


def test_zoom_age_window_and_once():
    svc, clock = fresh()
    b = zoom_body("C-103")
    ts = str(int(T0))
    h = {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature("demo-zoom-secret", ts, b)}
    svc.webhook("Zoom", h, b)
    assert svc.webhook("Zoom", h, b)["duplicate"]
    clock[0] += 3600
    with pytest.raises(PermissionError):
        svc.webhook("Zoom", h, b)
    outcomes = [r["outcome"] for r in svc.hooks.recent()]
    assert outcomes.count("accepted") == 1 and "duplicate" in outcomes and "rejected" in outcomes


def test_risk_watch_alerts_once_per_new_risk(week):
    sent = list(week.adapters["slack"].sent)
    risky = [m for m in sent if m["channel"] == "#deal-desk"]
    assert {m["text"].split(" is at")[0] for m in risky} == {r["company"] for r in week.snapshot()["risks"] if r["score"] >= 25}
    week.schedule()
    week.jobs.run_due()
    assert week.adapters["slack"].sent == sent                       # the same day again: nothing new
    week._risk_watch("2026-11-30")
    week.jobs.run_due()
    assert len(week.adapters["slack"].sent) == len(sent)              # run by hand with the same signals: still nothing
    week._risk_watch("2026-12-01")
    week.jobs.run_due()
    new = week.adapters["slack"].sent[len(sent):]                     # a day later Kestrel has gone quiet: only that is new
    assert len(new) == 1 and new[0]["text"].startswith("Kestrel Freight") and "No call for 8 days" in new[0]["text"] and "Greg Moss" not in new[0]["text"]


def test_risk_signals_quote_real_lines(week):
    for r in week.snapshot()["risks"]:
        for s in r["signals"]:
            if s["evidence"]:
                e = week.desk.calls[s["evidence"]["call"]]
                assert any(ln["t"] == s["evidence"]["t"] and ln["text"] == s["evidence"]["text"] for ln in e["lines"])
    ferro = next(r for r in week.snapshot()["risks"] if r["deal"] == "D-204")
    assert ferro["level"] == "high" and {"competitor", "price_pressure"} <= {s["kind"] for s in ferro["signals"]}


def test_a_new_risk_alerts_again():
    svc, clock = fresh()
    reviewed(svc, "C-105")
    svc._risk_watch("2026-11-24")
    svc.jobs.run_due()
    before = len(svc.adapters["slack"].sent)
    svc._risk_watch("2026-12-02")                                     # twelve quiet days: a new signal
    svc.jobs.run_due()
    assert len(svc.adapters["slack"].sent) == before + 1 and "No call for" in svc.adapters["slack"].sent[-1]["text"]


def test_search(week):
    hits = week.search("sara", "competitor", speaker="customer")["hits"]
    assert hits and all(h["customer"] for h in hits) and {"C-101", "C-104"} <= {h["call"] for h in hits[:3]}
    assert week.search("sara", '"sign before"')["hits"][0]["call"] == "C-102"
    assert week.search("sara", "555-0142")["total"] == 0              # redacted before anything is stored
    assert all(h["deal"] == "D-204" for h in week.search("sara", "price", deal="D-204")["hits"])
    with pytest.raises(ValueError):
        week.search("sara", "x", speaker="robots")


def test_outgoing_webhooks_are_signed_and_retried(week):
    sub = week.s.x("SELECT * FROM subscriptions").fetchone()
    deliveries = [d for d in week.adapters["webhooks"].calls]
    events = {json.loads(d["body"])["event"] for d in deliveries}
    assert {"item.awaiting_manager", "sync.done", "deal.at_risk"} <= events
    for d in deliveries:
        h = d["headers"]
        assert h["X-Debrief-Signature"] == sign(sub["secret"], h["X-Debrief-Timestamp"], d["body"].encode())
    ids = [json.loads(d["body"])["id"] for d in deliveries]
    assert len(ids) - len(set(ids)) == 1                              # the one failed delivery was retried, nothing else twice


def test_digest_once_a_week(week):
    d = [m for m in week.adapters["slack"].sent if m["channel"] == "@maya"]
    assert len(d) == 1 and "to review" in d[0]["text"] and "high risk" in d[0]["text"]


def test_exports_role_checked(week):
    with pytest.raises(Forbidden):
        week.export_csv("maya", "proposals")
    rows = list(csv.DictReader(io.StringIO(week.export_csv("tom", "risks"))))
    assert rows[0]["level"] == "high" and rows[0]["signals"]
    assert {r["item"] for r in csv.DictReader(io.StringIO(week.export_csv("lin", "proposals")))} >= {"C-102-06"}
    with pytest.raises(KeyError):
        week.export_csv("lin", "passwords")


def test_secrets_not_in_snapshot(week):
    snap = json.dumps(week.snapshot())
    full = week.s.x("SELECT secret FROM subscriptions").fetchone()[0]
    assert "demo-zoom-secret" not in snap and full not in snap
    assert all(s["secret"].endswith("…") for s in week.snapshot()["subscriptions"])
    assert all("hash" not in k for k in week.snapshot()["keys"])


def test_api_keys_rate_limits_and_if_match():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app

    svc, clock = fresh()
    reviewed(svc, "C-101", "C-104")
    c = TestClient(make_app(svc))
    key = c.post("/api/keys", json={"user": "maya", "label": "CRM sidebar"}, headers={"X-User": "lin"}).json()
    km = {"X-API-Key": key["key"]}
    assert c.post("/api/keys", json={"user": "maya"}, headers={"X-User": "maya"}).status_code == 403
    d = c.get("/api/calls/C-101", headers=km).json()
    first = d["review"]["items"][0]["id"]
    ok = c.post(f"/api/items/{first}/accept", headers=dict(km, **{"If-Match": str(d["version"])}))
    assert ok.status_code == 200
    stale = c.post(f"/api/items/{d['review']['items'][1]['id']}/accept", headers=dict(km, **{"If-Match": str(d["version"])}))
    assert stale.status_code == 409
    amount = next(i for i in svc.desk.calls["C-104"]["items"] if i.get("field") == "amount")
    e = c.patch(f"/api/items/{amount['id']}", json={"to": 25000}, headers=km)
    assert e.status_code == 200 and any(p["level"] == "block" for p in e.json()["problems"])
    assert c.get("/api/search", params={"q": "competitor", "speaker": "customer"}, headers=km).json()["total"] >= 2
    assert c.get("/api/calls", params={"deal": "D-204"}, headers=km).json()["total"] == 1
    assert c.get("/api/settings/preview/manager-threshold", params={"pct": 10}, headers=km).json()["newly_manager"]
    assert c.get("/api/export/risks.csv", headers=km).status_code == 403
    assert c.post("/api/risks/run", headers={"X-User": "tom"}).status_code == 200
    assert c.get("/api/risks", headers=km).json()[0]["level"] == "high"
    c.delete(f"/api/keys/{key['id']}", headers={"X-User": "lin"})
    assert c.get("/api/calls", headers=km).status_code == 401
    svc.update_setting("lin", "rate_per_minute", 10)
    codes = [c.get("/api/health/../calls", headers={"X-User": "sara"}).status_code for _ in range(14)]
    assert 429 in codes
    svc.allow_user_header = False
    assert c.get("/api/calls", headers={"X-User": "sara"}).status_code == 401


def test_worker_tick_is_idempotent(tmp_path):
    svc, clock = fresh(str(tmp_path / "w.db"), t=1796025600.0)      # a Monday
    reviewed(svc, "C-101")
    for _ in range(3):
        svc.schedule()
        svc.jobs.run_due()
    kinds = [j["kind"] for j in svc.jobs.list(limit=100)]
    assert kinds.count("risk.watch") == 1 and kinds.count("digest.weekly") == 1


def test_live_demo_page_carries_the_new_parts(tmp_path):
    from debrief import sitebuild
    out = tmp_path / "index.html"
    sitebuild.build(out)
    html = out.read_text()
    for marker in ('href="#deals"', 'href="#ask"', 'id="coach"', "R.assess", "R.search", "whatIf(", "data-csv"):
        assert marker in html, marker
    p = sitebuild.payload()
    assert p["risk"][0]["level"] == "high" and all(s["next"] for r in p["risk"] for s in r["signals"])
    assert p["svc"]["slack"] and p["svc"]["subscriptions"] and p["svc"]["keys"]
