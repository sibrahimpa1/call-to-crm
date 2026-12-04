"""The service around the review desk: calls arrive from Zoom, Google Meet, Gong and Fireflies, get
checked and reviewed, and sync to HubSpot, Pipedrive or Salesforce, all as background jobs with
roles and a hash-chained audit log.

- A webhook is verified with its platform's signature before it is read, then becomes an ingest job
  keyed by platform and recording, so a webhook delivered twice is processed once. A transcript that
  isn't ready yet (Zoom posts it minutes after the recording) is retried with backoff.
- Before the model sees a call: internal meetings are skipped, a call with no recording notice is
  held until the rep confirms consent, and speakers who match no one are flagged.
- Reps review their own deals; the sales manager approves the big changes; the sync is a job that
  writes with idempotency keys and reads the deal back.
"""
from __future__ import annotations

import json
import logging

from . import crms
from . import sources as SRC
from .data import CALLS, DEALS, TEAM
from .desk import RECORDED, Desk, DeskError
from .platform.adapters import Mock
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Store

log = logging.getLogger("debrief")

PERMISSIONS = {
    "call.review": ["Rep", "Sales manager"],
    "call.approve_big": ["Sales manager"],
    "call.sync": ["Rep", "Sales manager"],
    "call.consent": ["Rep", "Sales manager"],
    "errors.manage": ["RevOps admin"],
    "settings.edit": ["RevOps admin"],
    "read": ["Rep", "Sales manager", "RevOps admin", "Viewer"],
}
USERS = {"maya": {"name": "Maya Chen", "role": "Rep"}, "priya": {"name": "Priya Nair", "role": "Rep"},
         "tom": {"name": "Tom Reyes", "role": "Sales manager"}, "lin": {"name": "Lin Park", "role": "RevOps admin"},
         "sara": {"name": "Sara Ali", "role": "Viewer"}}
DEFAULT_SETTINGS = {"crm": "hubspot", "skip_internal": True, "require_recording_notice": True, "max_attempts": 4,
                    "zoom_secret": "demo-zoom-secret", "fireflies_secret": "demo-fireflies-secret"}
SECRETS = ("zoom_secret", "fireflies_secret")
ENV = {"Zoom": ["ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET", "ZOOM_WEBHOOK_SECRET"], "Google Meet": ["GOOGLE_SERVICE_ACCOUNT_JSON"],
       "Gong": ["GONG_ACCESS_KEY", "GONG_ACCESS_KEY_SECRET"], "Fireflies": ["FIREFLIES_API_KEY", "FIREFLIES_WEBHOOK_SECRET"],
       "crm": ["HUBSPOT_TOKEN or PIPEDRIVE_API_TOKEN or SALESFORCE_* (OAuth)"], "claude": ["ANTHROPIC_API_KEY"], "gmail": ["GMAIL_CLIENT_ID", "GMAIL_REFRESH_TOKEN"]}

# Calls that only the service sees: an internal meeting, a call with no recording notice and a stranger
# on the line, and a recording deleted before its transcript could be fetched.
EXTRA = [
    {"id": "C-107", "deal": "D-201", "title": "Pipeline review (internal)", "at": "2026-11-24T16:00", "duration": 600, "source": "Zoom", "notice_shown": True,
     "speakers": {"maya": "Maya Chen", "tom": "Tom Reyes"},
     "lines": [{"t": 4, "who": "tom", "text": "Quick one: where are we on Kestrel and Alder?"},
               {"t": 15, "who": "maya", "text": "Kestrel wants a technical session next week. Alder asked for a fourteen-clinic quote."},
               {"t": 40, "who": "tom", "text": "Good. Send me the Alder number before it goes out."}]},
    {"id": "C-108", "deal": "D-206", "title": "Intro call: Pine Street Bakery (rescheduled)", "at": "2026-11-27T15:00", "duration": 420, "source": "Fireflies",
     "notice_shown": False, "speakers": {"maya": "Maya Chen", "unknown:Jordan": "Jordan"},
     "lines": [{"t": 6, "who": "maya", "text": "Hi Jordan, thanks for picking up. Is now still a good time?"},
               {"t": 14, "who": "unknown:Jordan", "text": "Yes, I run the books for both bakeries, so I'm the one to talk to."},
               {"t": 31, "who": "maya", "text": "Great. Tell me how invoicing works for your wholesale customers."}]},
    {"id": "C-109", "deal": "D-203", "title": "Follow-up: Brightline Schools", "at": "2026-11-27T17:00", "duration": 0, "source": "Zoom", "deleted": True,
     "speakers": {}, "lines": []},
]
NOTICE = {"C-101": True, "C-102": True, "C-103": True, "C-104": True, "C-105": True, "C-106": True}


def _calls():
    return {c["id"]: dict(c, notice_shown=NOTICE.get(c["id"], c.get("notice_shown"))) for c in CALLS + EXTRA}


class Service:
    def __init__(self, store=None):
        self.s = store or Store()
        self.audit = Audit(self.s)
        self.jobs = Jobs(self.s, self.audit, base_delay=120)
        self.roles = Roles(USERS, PERMISSIONS)
        self.desk = Desk(fail_first_patch=True, load_all=False)
        self.all = _calls()
        self.adapters = {"Zoom": Mock("Zoom"), "Google Meet": Mock("Google Meet"), "Gong": Mock("Gong"), "Fireflies": Mock("Fireflies"),
                         "crm": Mock("CRM (HubSpot)"), "claude": Mock("Claude (recorded outputs)"), "gmail": Mock("Gmail (drafts only)")}
        for k, v in DEFAULT_SETTINGS.items():
            if self.s.setting(k) is None:
                self.s.set_setting(k, v)

        @self.jobs.handler("recording.ingest")
        def ingest(p, job):
            return self._ingest(p["source"], p["call"], p.get("consented", False))

        @self.jobs.handler("crm.sync")
        def sync(p, job):
            return self._sync(p["call"], p["user"])

    def _role(self, who):
        return self.roles.user(who)["role"]

    def _deny(self, who, perm, target, why):
        self.audit.record(who, "denied", target, {"action": perm, "why": why}, role=self._role(who))
        raise Forbidden(why)

    def _need(self, who, perm, target, why=None):
        if not self.roles.can(who, perm):
            self._deny(who, perm, target, why or f"{self._role(who)} cannot do {perm}")

    def _settings(self):
        return {k: self.s.setting(k) for k in DEFAULT_SETTINGS}

    # ---------- arriving calls ----------
    def webhook(self, source, headers, body: bytes):
        if source == "Zoom" and json.loads(body).get("event") == "endpoint.url_validation":
            if not SRC.verify(source, self.s.setting("zoom_secret"), headers, body):
                raise PermissionError("bad signature")
            return SRC.zoom_url_validation(self.s.setting("zoom_secret"), json.loads(body)["payload"]["plainToken"])
        secret = self.s.setting({"Zoom": "zoom_secret", "Fireflies": "fireflies_secret"}.get(source, "zoom_secret"))
        if not SRC.verify(source, secret, headers, body):
            self.audit.record(source, "webhook.rejected", f"source:{source}", {"why": "bad signature"}, role="Service")
            raise PermissionError("bad signature")
        d = json.loads(body)
        call_id = d.get("payload", {}).get("object", {}).get("uuid") or d.get("meetingId") or d.get("call")
        return self._queue(source, call_id, "webhook")

    def poll(self, source, call_id):
        """Gong has no transcript webhook: a scheduled job asks /v2/calls for new calls."""
        return self._queue(source, call_id, "poll")

    def _queue(self, source, call_id, via):
        job = self.jobs.enqueue("recording.ingest", {"source": source, "call": call_id}, key=f"ingest:{source}:{call_id}",
                                max_attempts=int(self.s.setting("max_attempts")))
        self.audit.record(source, "recording.duplicate" if job["duplicate"] else "recording.received", f"call:{call_id}", {"via": via}, role="Service")
        return job

    def _ingest(self, source, call_id, consented=False):
        c = self.all[call_id]
        self.adapters[source].call("transcript.get", call=call_id)
        if c.get("deleted"):
            raise Permanent(f"{source} 404: the recording was deleted before its transcript was fetched")
        raw = SRC.render(c, source) if c["lines"] else ""
        rows = SRC.parse(source, raw) if raw else []
        lines, speakers, unknown = SRC.match_speakers(rows, DEALS[c["deal"]]["contacts"])
        cfg = self._settings()
        if consented:
            cfg["require_recording_notice"] = False
        why = SRC.gate(lines, c, cfg)
        rec = {"id": call_id, "source": source, "title": c["title"], "deal": c["deal"], "at": c["at"], "unknown": unknown,
               "lines": len(lines), "raw_bytes": len(raw), "gate": why}
        if why and not why.startswith("no transcript"):
            status = "skipped" if why.startswith("internal") else "held"
            self.s.put("calls", call_id, rec, status=status)
            self.audit.record("system", f"call.{status}", f"call:{call_id}", {"why": why, "unknown_speakers": unknown}, role="system")
            return {"status": status, "why": why}
        if call_id not in RECORDED and not c.get("failed"):
            self.s.put("calls", call_id, rec | {"gate": "consent confirmed; extraction runs with the live model"}, status="ingested")
            return {"status": "ingested"}
        self.desk.load(dict(c, lines=lines, speakers=speakers or c["speakers"]))
        status = "no transcript" if why else "in review"
        self.s.put("calls", call_id, rec, status=status)
        self.audit.record("system", "call.ingested", f"call:{call_id}", {"source": source, "lines": len(lines),
                                                                        "proposals": len(self.desk.calls[call_id]["items"])}, role="system")
        return {"status": status, "proposals": len(self.desk.calls[call_id]["items"])}

    def confirm_consent(self, who, call_id):
        row = self.s.get("calls", call_id)
        self._need(who, "call.consent", f"call:{call_id}")
        if DEALS[row["deal"]]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, "call.consent", f"call:{call_id}", "only the deal owner or the sales manager confirms consent")
        self.audit.record(who, "call.consent_confirmed", f"call:{call_id}", {}, role=self._role(who))
        return self.jobs.enqueue("recording.ingest", {"source": row["source"], "call": call_id, "consented": True}, key=f"ingest:{row['source']}:{call_id}:consent")

    # ---------- review ----------
    def decide(self, who, item_id, accept=True):
        entry, it = self.desk.item(item_id)
        cid = entry["call"]["id"]
        self._need(who, "call.review", f"item:{item_id}")
        if DEALS[entry["call"]["deal"]]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, "call.review", f"item:{item_id}", f"{entry['call']['deal']} is {TEAM[DEALS[entry['call']['deal']]['owner']]['name']}'s deal")
        was = it["state"]
        self.desk.decide(item_id, who, accept)
        self.audit.record(who, "item." + ("approved" if was == "awaiting_manager" and it["state"] == "accepted" else it["state"]), f"item:{item_id}",
                          {"call": cid, "kind": it["kind"], "field": it.get("field"), "to": it.get("to")}, role=self._role(who))
        self._refresh(cid)
        return it

    def accept_clean(self, who, call_id):
        n = 0
        for it in list(self.desk.calls[call_id]["items"]):
            if it["state"] == "proposed" and not it["problems"]:
                self.decide(who, it["id"], True)
                n += 1
        return n

    def resolve_conflict(self, who, item_id, keep):
        entry, _ = self.desk.item(item_id)
        self._need(who, "call.review", f"item:{item_id}")
        it = self.desk.resolve_conflict(item_id, who, keep)
        self.audit.record(who, "item.conflict_resolved", f"item:{item_id}", {"kept": keep}, role=self._role(who))
        return it

    def request_sync(self, who, call_id):
        self._need(who, "call.sync", f"call:{call_id}")
        e = self.desk.calls[call_id]
        if e["status"] != "ready":
            raise ValueError({"review": "decide every proposal first", "manager": "waiting for the manager", "synced": "already synced",
                              "failed": "no transcript to sync"}[e["status"]])
        job = self.jobs.enqueue("crm.sync", {"call": call_id, "user": who}, key=f"sync:{call_id}:r{e['rev']}")
        self.audit.record(who, "sync.requested", f"call:{call_id}", {"crm": self.s.setting("crm")}, role=self._role(who))
        return job

    def _sync(self, call_id, user):
        crm = self.s.setting("crm")
        self.adapters["crm"].call("deals.batch_read", call=call_id)          # a 502 here retries the job before anything is written
        e = self.desk.calls[call_id]
        acc = [i for i in e["items"] if i["state"] == "accepted"]
        fields = {i["field"]: i["to"] for i in acc if i["kind"] == "crm"}
        crms.to_crm(crm, fields)                                             # refuse an unmapped field before writing
        done = self.desk.sync(call_id, user, at=e["call"]["at"][:10] + "T18:00")
        tasks = [{"text": i["text"], "owner": i["owner"], "due": i["due"]} for i in acc if i["kind"] == "action" and i.get("owner")]
        reqs = crms.requests(crm, e["call"]["deal"], fields, RECORDED.get(call_id, {}).get("summary", ""), tasks, f"{call_id}-r{e['rev']}")
        self.s.put("syncs", call_id, {"call": call_id, "crm": crm, "by": user, "steps": done["steps"], "requests": reqs}, status="done")
        self._refresh(call_id)
        self.audit.record(user, "sync.done", f"call:{call_id}", {"crm": crm, "fields": sorted(fields), "tasks": len(tasks)}, role=self._role(user))
        return {"steps": len(done["steps"])}

    def _refresh(self, call_id):
        row = self.s.get("calls", call_id)
        if row:
            st = {"review": "in review", "manager": "waiting for the manager", "ready": "ready to sync", "synced": "synced", "failed": "no transcript"}
            self.s.put("calls", call_id, {k: v for k, v in row.items() if not k.startswith("_")}, status=st[self.desk.calls[call_id]["status"]])

    # ---------- operations ----------
    def error_action(self, who, job_id, what):
        self._need(who, "errors.manage", f"job:{job_id}")
        getattr(self.jobs, what)(job_id, who)
        return self.jobs.get(job_id)

    def update_setting(self, who, key, value):
        self._need(who, "settings.edit", key)
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        if key == "crm" and value not in crms.CRMS:
            raise ValueError(value)
        old = self.s.setting(key)
        self.s.set_setting(key, value)
        hide = key in SECRETS
        self.audit.record(who, "settings.changed", key, {"old": "(hidden)" if hide else old, "new": "(hidden)" if hide else value}, role=self._role(who))

    def integrations(self):
        return [dict(a.status(), key=k, needs=ENV[k]) for k, a in self.adapters.items()]

    def snapshot(self):
        clean = lambda r: {k: v for k, v in r.items() if k != "_version"}  # noqa: E731
        return {"calls": [clean(r) for r in self.s.list("calls")], "syncs": [clean(r) for r in self.s.list("syncs")],
                "jobs": self.jobs.list(limit=300), "job_counts": self.jobs.counts(), "audit": self.audit.entries(limit=300),
                "audit_ok": self.audit.verify(), "integrations": self.integrations(), "roles": self.roles.matrix(), "users": self.roles.users,
                "settings": {k: "(set)" if k in SECRETS else self.s.setting(k) for k in DEFAULT_SETTINGS}}


def zoom_body(call_id):
    c = _calls()[call_id]
    return json.dumps({"event": "recording.transcript_completed", "event_ts": 1795000000000,
                       "payload": {"account_id": "demo", "object": {"uuid": call_id, "topic": c["title"], "start_time": c["at"] + ":00Z",
                                                                    "recording_files": [{"file_type": "TRANSCRIPT", "file_extension": "VTT",
                                                                                         "download_url": f"https://zoom.us/rec/download/{call_id}.vtt"}]}}}).encode()


def demo_run(path=":memory:"):
    """The week through the service: recordings arrive from four platforms (a Zoom transcript that
    isn't ready yet, a webhook delivered twice, a forged one refused, a deleted recording parked in
    the error queue), an internal meeting skipped, a call held for consent with a stranger on the
    line, reviews with a refusal for the wrong rep, the manager's approval, and syncs that recover
    from a CRM outage and read the deal back."""
    from .platform import logs
    logs.setup()
    clock = [1795161600.0]  # 2026-11-20 08:00 UTC
    svc = Service(Store(path, clock=lambda: clock[0]))
    tick = lambda s: clock.__setitem__(0, clock[0] + s)  # noqa: E731
    ts = "1795161600"
    zs = svc.s.setting("zoom_secret")

    def zoom(cid):
        b = zoom_body(cid)
        return svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature(zs, ts, b)}, b)

    def ff(cid):
        b = json.dumps({"meetingId": cid, "eventType": "Transcription completed"}).encode()
        return svc.webhook("Fireflies", {"x-hub-signature": SRC.fireflies_signature(svc.s.setting("fireflies_secret"), b)}, b)

    hello = json.dumps({"event": "endpoint.url_validation", "payload": {"plainToken": "qgg8vlvZRS6UYooatFL8Aw"}}).encode()
    svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature(zs, ts, hello)}, hello)
    svc.adapters["Zoom"].fail_next(1, ConnectionError("Zoom: transcript not ready yet (still processing)"))
    svc.adapters["crm"].fail_next(1, ConnectionError("HubSpot 502: bad gateway"))
    svc.poll("Gong", "C-105")
    svc.jobs.run_due()
    svc.accept_clean("maya", "C-105")
    svc.request_sync("maya", "C-105")
    svc.jobs.run_due()
    tick(130)
    svc.jobs.run_due()

    ff("C-101")
    ff("C-101")                                            # the same webhook again: processed once
    svc.poll("Gong", "C-102")
    zoom("C-103")
    ff("C-104")
    zoom("C-107")
    svc.webhook("Google Meet", {"Authorization": "Bearer demo-oidc-token"}, json.dumps({"call": "C-106"}).encode())
    ff("C-108")
    zoom("C-109")
    try:
        b = zoom_body("C-103")
        svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": "v0=forged"}, b)
    except PermissionError as e:
        log.info("webhook refused", extra={"ctx": {"source": "Zoom", "why": str(e)}})
    for _ in range(6):
        svc.jobs.run_due()
        tick(300)

    try:
        svc.decide("priya", svc.desk.calls["C-102"]["items"][0]["id"], True)
    except Forbidden as e:
        log.info("review refused", extra={"ctx": {"who": "priya", "why": str(e)}})
    svc.accept_clean("maya", "C-102")
    amount = next(i for i in svc.desk.calls["C-102"]["items"] if i.get("field") == "amount")
    svc.resolve_conflict("maya", amount["id"], "call")
    svc.decide("maya", amount["id"], True)                   # 20% or more: waits for the manager
    try:
        svc.request_sync("maya", "C-102")
    except ValueError as e:
        log.info("sync refused", extra={"ctx": {"why": str(e)}})
    svc.decide("tom", amount["id"], True)
    for it in svc.desk.calls["C-102"]["items"]:
        if it["state"] == "proposed":
            svc.decide("maya", it["id"], False)
    svc.request_sync("maya", "C-102")
    svc.jobs.run_due()
    for j in svc.jobs.list("dead"):
        try:
            svc.error_action("maya", j["id"], "drop")
        except Forbidden as e:
            log.info("drop refused", extra={"ctx": {"who": "maya", "why": str(e)}})
        svc.error_action("lin", j["id"], "drop")
    try:
        svc.update_setting("tom", "crm", "salesforce")
    except Forbidden as e:
        log.info("setting refused", extra={"ctx": {"who": "tom", "why": str(e)}})
    return svc
