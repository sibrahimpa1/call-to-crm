"""Each test here failed, or had nothing to test, before the fix it covers."""
import csv
import io
import json
import os
import signal
import subprocess
import sys
import threading
import time

import pytest

from debrief import rules
from debrief import sources as SRC
from debrief import transcript as T
from debrief.desk import Desk, DeskError
from debrief.platform import egress, oidc
from debrief.platform.auth import Forbidden
from debrief.platform.jobs import Jobs
from debrief.platform.store import Store
from debrief.service import DEMO_AUDIENCE, DEMO_PUSHER, Service, csv_cell, slack_text, zoom_body

T0 = 1795161600.0
MEET = json.dumps({"call": "C-106"}).encode()


def fresh(path=":memory:", **kw):
    clock = [T0]
    return Service(Store(path, clock=lambda: clock[0]), **kw), clock


def reviewed(svc, *calls):
    for cid in calls:
        svc.poll("Gong", cid)
    svc.jobs.run_due()


def item(svc, cid, field):
    return next(i for i in svc.desk.calls[cid]["items"] if i.get("field") == field)


@pytest.fixture
def client():
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app
    svc, clock = fresh()
    reviewed(svc, "C-101", "C-102", "C-103")
    c = TestClient(make_app(svc), raise_server_exceptions=False)
    c.svc, c.clock = svc, clock
    return c


# ---------------------------------------------------------------- incoming webhooks
def meet(svc, token):
    return svc.webhook("Google Meet", {"Authorization": f"Bearer {token}"}, MEET)


def test_meet_push_needs_a_token_google_signed():
    svc, _ = fresh()
    g = oidc.demo_issuer()
    head, claims, sig = g.token(DEMO_AUDIENCE, DEMO_PUSHER, T0).split(".")
    other = oidc.b64e(json.dumps(dict(json.loads(oidc.b64d(claims)), email="x@y.example")).encode())
    none = oidc.b64e(json.dumps({"alg": "none", "kid": "demo"}).encode())
    hs = oidc.b64e(json.dumps({"alg": "HS256", "kid": "demo"}).encode())
    bad = ["x", "", "a.b.c", f"{head}.{other}.{sig}", f"{none}.{claims}.", f"{hs}.{claims}.{sig}",
           oidc.DemoIssuer().token(DEMO_AUDIENCE, DEMO_PUSHER, T0),                         # right claims, someone else's key
           g.token("https://other.example", DEMO_PUSHER, T0), g.token(DEMO_AUDIENCE, "someone@else.example", T0),
           g.token(DEMO_AUDIENCE, DEMO_PUSHER, T0 - 9000), g.token(DEMO_AUDIENCE, DEMO_PUSHER, T0, iss="https://evil.example"),
           g.token(DEMO_AUDIENCE, DEMO_PUSHER, T0, email_verified=False)]
    for t in bad:
        with pytest.raises(PermissionError):
            meet(svc, t)
    assert not svc.jobs.list()
    assert sum(r["outcome"] == "rejected" for r in svc.hooks.recent()) == len(bad)
    assert meet(svc, g.token(DEMO_AUDIENCE, DEMO_PUSHER, T0))["status"] == "queued"


def test_without_a_secret_every_webhook_is_refused(monkeypatch):
    for k in ("ZOOM_WEBHOOK_SECRET", "FIREFLIES_WEBHOOK_SECRET", "GOOGLE_PUBSUB_AUDIENCE", "GOOGLE_PUBSUB_EMAIL"):
        monkeypatch.delenv(k, raising=False)
    store = Store(clock=lambda: T0)
    Service(store)                                                   # a database that was once a demo
    svc = Service(store, demo=False)
    svc.google_keys = oidc.demo_issuer()
    b, ts = zoom_body("C-103"), str(int(T0))
    for secret in ("demo-zoom-secret", ""):
        with pytest.raises(PermissionError):
            svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature(secret, ts, b)}, b)
    with pytest.raises(PermissionError):
        meet(svc, oidc.demo_issuer().token("", "", T0))
    monkeypatch.setenv("ZOOM_WEBHOOK_SECRET", "a-real-looking-test-value")
    svc = Service(store, demo=False)
    assert svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature("a-real-looking-test-value", ts, b)}, b)["status"] == "queued"


def test_a_replay_with_another_delivery_id_is_still_a_duplicate():
    svc, _ = fresh()
    b = json.dumps({"meetingId": "C-104"}).encode()
    h = {"x-hub-signature": SRC.fireflies_signature("demo-fireflies-secret", b)}
    svc.webhook("Fireflies", dict(h, **{"x-event-id": "1"}), b)
    assert svc.webhook("Fireflies", dict(h, **{"x-event-id": "2"}), b)["duplicate"]


def test_odd_events_are_refused_not_crashed(client):
    ts = str(int(T0))
    for body in (b"{", b"[]", b'{"payload": 3}', b"{}", b'{"payload":{"object":{"uuid":{"a":1}}}}', b"\xff\xfe"):
        r = client.post("/api/sources/zoom/events", content=body, headers={"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature("demo-zoom-secret", ts, body)})
        assert r.status_code == 400, body
    r = client.post("/api/sources/zoom/events", content=b"{}", headers={"x-zm-request-timestamp": ts, "x-zm-signature": "v0=\u00e9".encode("latin-1")})
    assert r.status_code == 401
    b = zoom_body("C-103").replace(b"C-103", b"C-999")                # signed, but no such recording: straight to the error queue
    client.post("/api/sources/zoom/events", content=b, headers={"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature("demo-zoom-secret", ts, b)})
    assert client.svc.jobs.list("dead")[0]["attempts"] == 1


# ---------------------------------------------------------------- what is stored, what is read
def test_only_redacted_words_are_saved():
    svc, _ = fresh()
    reviewed(svc, "C-103")
    assert all("555-0142" not in r[0] for r in svc.s.x("SELECT data FROM records").fetchall())


@pytest.mark.parametrize("said", ["(415) 555-0142", "415 555 0142", "415.555.0142", "+387 61 123 456", "+44 (0)20 7946 0958", "1-415-555-0142",
                                  "4111-1111-1111-1111", "DE89 3704 0044 0532 0130 00", "123-45-6789", "a.b+c@mail.example"])
def test_personal_numbers_people_really_say_are_redacted(said):
    text, kinds = T.redact(f"It's {said}, call after five.")
    assert len(kinds) == 1 and not any(ch.isdigit() for ch in text) and text.endswith(", call after five.")


@pytest.mark.parametrize("said", ["We invoice 1,900 shippers for $30,000 in 2027.", "$1,250,000 over 36 months", "On 2026-11-27 at 14:30", "SOC 2 and 14 clinics"])
def test_ordinary_numbers_stay(said):
    assert T.redact(said) == (said, [])


def test_a_rep_reads_only_their_deals_and_calls_they_were_on(client):
    p = {"X-User": "priya"}
    assert client.get("/api/calls/C-103", headers=p).status_code == 200            # she was on it
    assert client.get("/api/calls/C-102", headers=p).status_code == 404            # Maya's deal
    assert [x["id"] for x in client.get("/api/calls", headers=p).json()["items"]] == ["C-103"]
    assert {h["call"] for h in client.get("/api/search", params={"q": "price budget"}, headers=p).json()["hits"]} <= {"C-103"}
    client.post("/api/risks/run", headers={"X-User": "tom"})
    assert {r["deal"] for r in client.get("/api/risks", headers=p).json()} == {"D-203"}
    assert {x["call"] for x in client.get("/api/settings/preview/manager-threshold", params={"pct": 10}, headers=p).json()["items"]} == {"C-103"}
    for path in ("/api/audit", "/api/errors", "/api/webhooks", "/api/logs"):
        assert client.get(path, headers=p).status_code == 403
    assert client.get("/api/calls/C-102", headers={"X-User": "tom"}).status_code == 200


# ---------------------------------------------------------------- edits, consent, sync
@pytest.mark.parametrize("cid,field,value", [("C-101", "close_date", "zzzz"), ("C-101", "close_date", "2027-02-30"), ("C-101", "close_date", None), ("C-102", "amount", {"a": 1}),
                                             ("C-102", "amount", "48000"), ("C-102", "amount", -5), ("C-102", "amount", True), ("C-102", "amount", float("inf")),
                                             ("C-101", "next_step", "x" * 500), ("C-101", "next_step", " "), ("C-101", "competitor", ["x"])])
def test_an_edit_with_the_wrong_kind_of_value_changes_nothing(cid, field, value):
    svc, _ = fresh()
    reviewed(svc, cid)
    before = json.dumps(svc.desk.calls[cid])
    with pytest.raises(ValueError):
        svc.edit("maya", item(svc, cid, field)["id"], {"to": value})
    svc.version(cid)
    with svc.unit():
        assert json.dumps(svc.desk.calls[cid]) == before


def test_checking_a_call_again_does_not_unblock_a_missing_close_date():
    svc, _ = fresh()
    reviewed(svc, "C-101")
    it = item(svc, "C-101", "close_date")
    svc.desk.recheck(svc.desk.calls["C-101"], it)
    assert it["to"] is None and rules.blocked(it)
    with pytest.raises(DeskError):
        svc.decide("maya", it["id"], True)


def test_a_customer_promise_cannot_be_given_to_the_team():
    d = Desk()
    promise = next(i for i in d.calls["C-103"]["items"] if i.get("waiting_on"))
    with pytest.raises(DeskError):
        d.edit(promise["id"], "maya", owner="maya")


def test_consent_never_restarts_a_finished_review():
    svc, clock = fresh()
    reviewed(svc, "C-105")
    svc.accept_clean("maya", "C-105")
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced"
    with pytest.raises(ValueError):
        svc.confirm_consent("maya", "C-105")
    with pytest.raises(KeyError):
        svc.confirm_consent("maya", "C-999")
    svc.poll("Fireflies", "C-105")                                    # the same call arriving from a second recorder
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced" and len(svc.desk.crm.notes) == 1


def test_a_change_made_in_the_crm_after_the_review_stops_the_sync():
    svc, _ = fresh()
    reviewed(svc, "C-105")
    svc.accept_clean("maya", "C-105")
    with svc.unit():
        svc.desk.crm.fail_next = False
        svc.desk.crm.patch("D-205", {"next_step": "Legal has the form"}, "outside", by="tom", at="2026-11-27T09:00")
        svc._save("C-105")
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    e = svc.desk.calls["C-105"]
    assert svc.desk.crm.get("D-205")["next_step"] == "Legal has the form"                 # not overwritten
    step = item(svc, "C-105", "next_step")
    assert e["status"] == "review" and step["conflict"]["by"] == "tom" and not svc.desk.mail.drafts
    svc.jobs.run_due()
    assert "was not synced" in svc.adapters["slack"].sent[-1]["text"]
    svc.resolve_conflict("maya", step["id"], "call")
    svc.decide("maya", step["id"], True)
    svc.request_sync("maya", "C-105")                                                    # a new revision, so a new job
    svc.jobs.run_due()
    assert svc.desk.calls["C-105"]["status"] == "synced" and svc.desk.crm.get("D-205")["next_step"].startswith("Order form sent")


def test_the_manager_is_not_asked_twice_about_the_same_value():
    svc, _ = fresh()
    reviewed(svc, "C-104")
    svc.update_setting("lin", "manager_amount_change_pct", 5)
    a = item(svc, "C-104", "amount")["id"]
    svc.decide("maya", a, True)
    svc.jobs.run_due()
    first = len(svc.adapters["slack"].sent)
    svc.edit("maya", a, {"to": 27000})
    svc.decide("maya", a, True)
    svc.jobs.run_due()
    assert len(svc.adapters["slack"].sent) == first


# ---------------------------------------------------------------- two processes, crashes
def test_the_api_and_the_worker_see_each_others_work(tmp_path):
    db = str(tmp_path / "d.db")
    api, _ = fresh(db)
    worker, _ = fresh(db)
    reviewed(api, "C-101", "C-104")
    first = worker.desk.calls or worker.call_detail("maya", "C-101")
    assert first
    api.decide("maya", api.desk.calls["C-101"]["items"][0]["id"], True)
    worker.decide("maya", "C-101-02", False)                          # would have saved over the API's decision
    api.update_setting("lin", "manager_amount_change_pct", 10)
    states = {i["id"]: i["state"] for i in api.call_detail("maya", "C-101")["review"]["items"]}
    assert states["C-101-01"] == "accepted" and states["C-101-02"] == "rejected"
    assert worker.threshold_preview(20)["current"] == 10 and worker.audit.verify()["ok"]


def test_two_workers_run_each_job_once(tmp_path):
    db = str(tmp_path / "j.db")
    ran, lock = [], threading.Lock()

    def worker():
        jobs = Jobs(Store(db))

        @jobs.handler("n")
        def n(p, job):
            with lock:
                ran.append(p["n"])
        jobs.run_due(limit=200)
    q = Jobs(Store(db))
    for k in range(60):
        q.enqueue("n", {"n": k})
    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(ran) == list(range(60)) and q.counts() == {"done": 60}


class Killed(BaseException):
    pass


def test_a_worker_killed_during_a_sync_leaves_nothing_half_written(tmp_path):
    db = str(tmp_path / "k.db")
    svc, clock = fresh(db)
    reviewed(svc, "C-105")
    svc.accept_clean("maya", "C-105")
    svc.request_sync("maya", "C-105")

    def die(*a, **k):
        raise Killed()
    svc.desk.mail.save_draft = die                                    # after the deal, tasks and note, before the draft
    with pytest.raises(Killed):
        svc.jobs.run_due()
    again, clock2 = fresh(db)
    assert again.desk.calls["C-105"]["status"] == "ready" and not again.desk.crm.notes
    assert again.jobs.run_due() == []                                 # the lease still holds
    clock2[0] += 121
    again.jobs.run_due()
    assert again.desk.calls["C-105"]["status"] == "synced"
    assert (len(again.desk.crm.notes), len(again.desk.mail.drafts), len(again.desk.tasks.tasks)) == (1, 1, 1)


def test_a_job_that_kills_its_worker_every_time_ends_in_the_error_queue():
    c = [1000.0]
    j = Jobs(Store(clock=lambda: c[0]))

    @j.handler("boom")
    def boom(p, job):
        raise Killed()
    j.enqueue("boom", {}, max_attempts=2)
    for _ in range(2):
        with pytest.raises(Killed):
            j.run_due()
        c[0] += 121
    assert j.run_due() == [] and j.list("dead")[0]["attempts"] == 2


def test_a_slow_worker_that_lost_its_lease_cannot_finish_the_job(tmp_path):
    c = [1000.0]
    a, b = Jobs(Store(str(tmp_path / "l.db"), clock=lambda: c[0])), Jobs(Store(str(tmp_path / "l.db"), clock=lambda: c[0]))

    @b.handler("slow")
    def quick(p, job):
        return "b"

    @a.handler("slow", external=True)
    def slow(p, job):
        c[0] += 500
        b.run_due()
        return "a"
    a.enqueue("slow", {})
    assert a.run_due()[0]["status"] == "lost" and a.list()[0]["result"] == "b"


def test_the_worker_stops_cleanly(tmp_path):
    env = dict(os.environ, DEBRIEF_DEMO="1", DEBRIEF_DB=str(tmp_path / "w.db"), PYTHONUNBUFFERED="1")
    p = subprocess.Popen([sys.executable, "-m", "debrief", "worker"], env=env)
    s = None
    for _ in range(100):
        time.sleep(0.1)
        if (tmp_path / "w.db").exists():
            s = s or Store(str(tmp_path / "w.db"))
            if s.setting("worker_seen_at"):
                break
    p.send_signal(signal.SIGTERM)
    assert p.wait(10) == 0 and s.setting("worker_seen_at") and not s.x("SELECT 1 FROM jobs WHERE status='running'").fetchone()


# ---------------------------------------------------------------- outgoing
@pytest.mark.parametrize("url", ["http://hooks.example.com/x", "https://localhost/x", "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://10.0.0.4/", "https://[::1]/",
                                 "https://[::ffff:10.0.0.1]/", "https://2130706433/", "https://0x7f000001/", "https://intranet/x", "https://db.internal/x", "https://u:p@hooks.example.com/",
                                 "https://hooks.example.com:8443/", "https://hooks.example.com/a b", "https://", "file:///etc/passwd", 7])
def test_webhook_urls_that_reach_inside_are_refused(url):
    svc, _ = fresh()
    with pytest.raises(ValueError):
        svc.subscribe("lin", url, ["sync.done"])
    assert not svc.subscriptions()


def test_delivery_checks_dns_and_connects_to_the_address_it_checked():
    seen = {}

    class Conn:
        def __init__(self, host, ip, port, timeout):
            seen.update(host=host, ip=ip, timeout=timeout)

        def request(self, method, path, body, headers):
            seen["path"] = path

        def getresponse(self):
            return type("R", (), {"status": seen["status"]})

        def close(self):
            seen["closed"] = True
    url = "https://hooks.example.com/in?x=1"
    for ips in (["10.1.2.3"], ["93.184.216.34", "127.0.0.1"], []):
        with pytest.raises(egress.Refused):
            egress.post(url, b"{}", {}, resolver=lambda h, p, ips=ips: ips, connection=Conn)
    assert not seen
    seen["status"] = 204
    egress.post(url, b"{}", {}, resolver=lambda h, p: ["93.184.216.34"], connection=Conn)
    assert (seen["host"], seen["ip"], seen["path"], seen["closed"]) == ("hooks.example.com", "93.184.216.34", "/in?x=1", True)
    seen["status"] = 302                                              # a redirect is a failure, never followed
    with pytest.raises(ConnectionError):
        egress.post(url, b"{}", {}, resolver=lambda h, p: ["93.184.216.34"], connection=Conn)


def test_words_from_a_call_cannot_run_in_slack_or_a_spreadsheet():
    assert slack_text("<!channel> <https://evil.example|invoice>") == "&lt;!channel&gt; &lt;https://evil.example|invoice&gt;"
    assert [csv_cell(v) for v in ("=HYPERLINK(1)", "+1", "-2", "@x", "ok", -5)] == ["'=HYPERLINK(1)", "'+1", "'-2", "'@x", "ok", -5]
    svc, _ = fresh()
    reviewed(svc, "C-101")
    svc.edit("maya", item(svc, "C-101", "next_step")["id"], {"to": '=IMPORTXML("https://evil.example")'})
    rows = csv.DictReader(io.StringIO(svc.export_csv("tom", "proposals")))
    assert not any((v or "").startswith("=") for r in rows for v in r.values())


def test_an_email_draft_never_carries_a_link_the_model_wrote():
    d = Desk()
    em = next(i for i in d.calls["C-105"]["items"] if i["kind"] == "email")
    assert rules.blocked(d.edit(em["id"], "maya", body=em["body"] + "\nPay here: https://evil.example/pay"))


# ---------------------------------------------------------------- API edge, settings
def test_limits_and_headers(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and "default-src 'none'" in r.headers["content-security-policy"] and "audit" not in r.json()

    def chunks():
        for _ in range(20):
            yield b"x" * 100_000
    assert client.post("/api/sources/zoom/events", content=chunks()).status_code == 413     # no Content-Length to trust
    assert client.post("/api/items/C-101-01/accept", headers={"X-User": "maya", "If-Match": "abc"}).status_code == 400
    assert client.patch("/api/items/C-102-06", json={"to": {"a": 1}}, headers={"X-User": "maya"}).status_code == 422
    assert client.get("/api/search", params={"q": "x" * 300}, headers={"X-User": "maya"}).status_code == 422
    assert client.post("/api/calls/C-999/consent", headers={"X-User": "maya"}).status_code == 404
    assert client.post("/api/errors/999/retry", headers={"X-User": "lin"}).status_code == 404
    codes = [client.get("/api/calls", headers={"X-API-Key": f"db_guess{n}"}).status_code for n in range(40)]
    assert codes[0] == 401 and codes[-1] == 429


def test_ready_needs_a_worker(client):
    assert client.get("/api/ready").status_code == 503
    client.svc.schedule()
    assert client.get("/api/ready").json() == {"ready": True, "checks": {"database": True, "worker": True}}


@pytest.mark.parametrize("env,header,docs", [({}, 401, 404), ({"DEBRIEF_DEMO": "1"}, 200, 200), ({"DEBRIEF_DEMO": "1", "AUTH": "keys"}, 401, 404)])
def test_header_sign_in_exists_only_in_the_demo(monkeypatch, env, header, docs):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from debrief.api import make_app
    for k in ("DEBRIEF_DEMO", "AUTH"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    c = TestClient(make_app())
    assert c.get("/api/calls", headers={"X-User": "lin"}).status_code == header
    assert c.get("/docs").status_code == docs


def test_first_key_comes_from_the_command_line(tmp_path):
    env = dict(os.environ, DEBRIEF_DB=str(tmp_path / "c.db"))
    key = subprocess.run([sys.executable, "-m", "debrief", "key", "lin", "laptop"], env=env, capture_output=True, text=True, check=True).stdout.strip()
    svc = Service(Store(str(tmp_path / "c.db")), demo=False)
    assert svc.keys.verify(key) == "lin" and key not in json.dumps(svc.audit.entries())


@pytest.mark.parametrize("key,value", [("zoom_secret", ""), ("zoom_secret", None), ("fireflies_secret", "short"), ("alert_channel", "<!channel>"), ("crm", ["hubspot"])])
def test_settings_refuse_unsafe_values(key, value):
    svc, _ = fresh()
    with pytest.raises(ValueError):
        svc.update_setting("lin", key, value)


def test_a_refusal_is_kept_in_the_audit_trail():
    svc, _ = fresh()
    reviewed(svc, "C-102")
    with pytest.raises(Forbidden):
        svc.accept_clean("priya", "C-102")
    assert svc.audit.entries()[0]["action"] == "denied" and all(i["state"] == "proposed" for i in svc.desk.calls["C-102"]["items"])


# ---------------------------------------------------------------- dates and stages
@pytest.mark.parametrize("phrase,want", [("by February 30", None), ("the 31st of November", None), ("we may decide by Friday", "2026-11-27"), ("by the 5th of May", "2027-05-05"),
                                         ("before the end of May", "2027-05-31")])
def test_dates_that_do_not_exist_and_the_word_may(phrase, want):
    assert rules.resolve_date(phrase, "2026-11-23T10:00") == want


def test_a_closed_deal_cannot_be_moved_by_a_call():
    d = Desk()
    d.crm.deals["D-201"]["stage"] = "Closed Won"
    call = dict(d.calls["C-101"]["call"])
    r = rules.check_crm({"field": "stage", "value": "Discovery", "evidence": call["lines"][4]["text"]}, call, call["lines"], d.crm.get("D-201"))
    assert rules.blocked(r)
