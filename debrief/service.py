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
- Review state (every proposal, edit and decision) is saved in the store after each change and loaded
  back on start, so a restart loses nothing; changes take If-Match against the call's version.
- Every operation is one database transaction that first loads whatever another process saved, so the API and
  the worker can run side by side; a crash leaves either all of an operation or none of it.
- A rep reads their own deals and the calls they were on; managers, RevOps and viewers read everything.
- A daily risk watch reads every call on a deal and the CRM and alerts the deal owner and the manager
  once per new risk; a Monday digest tells each rep what is waiting.
"""
from __future__ import annotations

import copy
import csv
import functools
import io
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from datetime import datetime, timezone

from . import brief as BRIEF
from . import crms, deals, past, risk
from . import search as SEARCH
from . import sources as SRC
from .data import CALLS, DEALS, RULES, TEAM
from .connectors import MockCRM, MockMail, MockTasks
from .desk import RECORDED, ChangedInCRM, Desk, DeskError
from .platform.access import ApiKeys, RateLimit, WebhookLog, event_id, sign
from .platform import egress, oidc
from .platform.adapters import Mock
from .platform.audit import Audit
from .platform.auth import Forbidden, Roles
from .platform.jobs import Jobs, Permanent
from .platform.store import Conflict, Store

log = logging.getLogger("debrief")

PERMISSIONS = {
    "call.review": ["Rep", "Sales manager"],
    "call.approve_big": ["Sales manager"],
    "call.sync": ["Rep", "Sales manager"],
    "deal.edit": ["Rep", "Sales manager"],
    "forecast.call": ["Rep", "Sales manager"],
    "call.consent": ["Rep", "Sales manager"],
    "errors.manage": ["RevOps admin"],
    "settings.edit": ["RevOps admin"],
    "keys.manage": ["RevOps admin"],
    "webhooks.manage": ["RevOps admin"],
    "risk.run": ["Sales manager", "RevOps admin"],
    "export": ["Sales manager", "RevOps admin"],
    "audit.read": ["Sales manager", "RevOps admin", "Viewer"],
    "read": ["Rep", "Sales manager", "RevOps admin", "Viewer"],
}
USERS = {"maya": {"name": "Maya Chen", "role": "Rep"}, "priya": {"name": "Priya Nair", "role": "Rep"},
         "tom": {"name": "Tom Reyes", "role": "Sales manager"}, "lin": {"name": "Lin Park", "role": "RevOps admin"},
         "sara": {"name": "Sara Ali", "role": "Viewer"}}
DEFAULT_SETTINGS = {"crm": "hubspot", "skip_internal": True, "require_recording_notice": True, "max_attempts": 4,
                    "zoom_secret": "demo-zoom-secret", "fireflies_secret": "demo-fireflies-secret",
                    "manager_amount_change_pct": RULES["manager_amount_change_pct"], "webhook_tolerance_seconds": 300,
                    "rate_per_minute": 120, "risk_alert_level": "medium", "alert_channel": "#deal-desk"}
SECRETS = ("zoom_secret", "fireflies_secret")
SECRET_ENV = {"zoom_secret": "ZOOM_WEBHOOK_SECRET", "fireflies_secret": "FIREFLIES_WEBHOOK_SECRET"}
DEMO_AUDIENCE, DEMO_PUSHER = "https://debrief.example/api/sources/meet/events", "pubsub-push@debrief-demo.example"
CALL_ID = re.compile(r"[\w.:/+=-]{1,100}")
LIMITS = {"max_attempts": (1, 8), "manager_amount_change_pct": (5, 100), "webhook_tolerance_seconds": (30, 3600), "rate_per_minute": (10, 10000)}
CHOICES = {"risk_alert_level": ("medium", "high"), "skip_internal": (True, False), "require_recording_notice": (True, False)}
EVENTS = ("call.ready", "item.awaiting_manager", "sync.done", "deal.at_risk")
ENV = {"Zoom": ["ZOOM_ACCOUNT_ID", "ZOOM_CLIENT_ID", "ZOOM_CLIENT_SECRET", "ZOOM_WEBHOOK_SECRET"], "Google Meet": ["GOOGLE_SERVICE_ACCOUNT_JSON", "GOOGLE_PUBSUB_AUDIENCE", "GOOGLE_PUBSUB_EMAIL"],
       "Gong": ["GONG_ACCESS_KEY", "GONG_ACCESS_KEY_SECRET"], "Fireflies": ["FIREFLIES_API_KEY", "FIREFLIES_WEBHOOK_SECRET"],
       "crm": ["HUBSPOT_TOKEN or PIPEDRIVE_API_TOKEN or SALESFORCE_* (OAuth)"], "claude": ["ANTHROPIC_API_KEY"], "gmail": ["GMAIL_CLIENT_ID", "GMAIL_REFRESH_TOKEN"],
       "slack": ["SLACK_BOT_TOKEN"], "webhooks": ["(per subscription)"]}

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


class Outbound(Mock):
    """Outgoing webhooks to the team's own URLs. Mock: records each delivery; a URL can be told to fail."""

    def __init__(self, name):
        super().__init__(name)
        self.failing, self.live = {}, os.environ.get("DEBRIEF_WEBHOOKS_LIVE") == "1"

    def call(self, op, **kw):
        url = kw.get("url", "")
        egress.check_url(url)
        if self.live:
            super().call(op, **kw)
            return egress.post(url, kw["body"].encode(), kw["headers"])
        if self.failing.get(url):
            self.failing[url] -= 1
            super().call(op, **kw)
            raise ConnectionError(f"{url} answered 503")
        return super().call(op, **kw)


def slack_text(s):
    """Words from a call can't become a mention or a disguised link in Slack."""
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def csv_cell(v):
    """A cell a spreadsheet would run as a formula is written as text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


class Idem(Mock):
    """Slack: one message per idempotency key, however often the job runs."""

    def __init__(self, name, prefix):
        super().__init__(name)
        self.prefix, self.refs, self.sent = prefix, {}, []

    def call(self, op, **kw):
        kw["text"] = slack_text(kw.get("text") or "")
        super().call(op, **kw)
        k = kw["key"]
        if k not in self.refs:
            self.refs[k] = f"{self.prefix}-{100 + len(self.refs) + 1}"
            self.sent.append({"ref": self.refs[k], "channel": kw.get("channel"), "text": kw.get("text")})
        return {"ref": self.refs[k]}


def _clean(row):
    return {k: v for k, v in row.items() if not k.startswith("_")}


def atomic(fn):
    """One operation, one transaction (see Service.unit)."""
    @functools.wraps(fn)
    def run(self, *a, **kw):
        with self.unit():
            return fn(self, *a, **kw)
    return run


class Service:
    """demo=True uses the published demo secrets and a stand-in for Google. demo=False takes them from the
    environment, and a source without a secret refuses every webhook."""

    def __init__(self, store=None, token=None, allow_user_header=True, demo=True):
        self.s, self.demo = store or Store(), demo
        self.audit = Audit(self.s)
        self.jobs = Jobs(self.s, self.audit, base_delay=120, unit=self.unit)
        self.roles = Roles(USERS, PERMISSIONS)
        self.all = _calls()
        self.adapters = {"Zoom": Mock("Zoom"), "Google Meet": Mock("Google Meet"), "Gong": Mock("Gong"), "Fireflies": Mock("Fireflies"),
                         "crm": Mock("CRM (HubSpot)"), "claude": Mock("Claude (sample outputs)"), "gmail": Mock("Gmail (drafts only)"),
                         "slack": Idem("Slack", "MSG"), "webhooks": Outbound("Outgoing webhooks")}
        with self.s.tx():
            for k, v in DEFAULT_SETTINGS.items():
                now = self.s.setting(k)
                if k in SECRETS and not demo:
                    v, now = os.environ.get(SECRET_ENV[k]) or "", None if now in (None, DEFAULT_SETTINGS[k]) or os.environ.get(SECRET_ENV[k]) else now
                if now is None:
                    self.s.set_setting(k, v)
        issuer = oidc.demo_issuer() if demo else None
        self.google_keys = issuer or oidc.GoogleKeys(self.s.clock)
        self.google_audience = DEMO_AUDIENCE if demo else os.environ.get("GOOGLE_PUBSUB_AUDIENCE", "")
        self.google_pusher = DEMO_PUSHER if demo else os.environ.get("GOOGLE_PUBSUB_EMAIL", "")
        self.desk = Desk(fail_first_patch=True, load_all=False, cfg=dict(RULES, manager_amount_change_pct=self.s.setting("manager_amount_change_pct")))
        self.keys = ApiKeys(self.s, self.roles, token=token)
        self.hooks = WebhookLog(self.s)
        self.limits = RateLimit(self.s.clock, per_minute=self.s.setting("rate_per_minute"))
        self.allow_user_header = allow_user_header
        self._stale, self._seen = True, None
        with self.unit():
            pass

        @self.jobs.handler("slack.alert", external=True)
        def slack(p, job):
            return {"ts": self.adapters["slack"].call("chat.postMessage", key=p["key"], channel=p["channel"], text=p["text"])["ref"]}

        @self.jobs.handler("webhook.deliver", external=True)
        def deliver(p, job):
            sub = self.s.x("SELECT * FROM subscriptions WHERE id=?", (p["sub"],)).fetchone()
            if sub is None or sub["disabled_at"]:
                raise Permanent("subscription removed")
            body = json.dumps({"id": p["id"], "event": p["event"], "data": p["data"]}, sort_keys=True).encode()
            ts = str(int(self.s.clock()))
            return self.adapters["webhooks"].call("post", url=sub["url"], body=body.decode(), headers={
                "X-Debrief-Event": p["event"], "X-Debrief-Timestamp": ts, "X-Debrief-Signature": sign(sub["secret"], ts, body)})

        @self.jobs.handler("risk.watch")
        def watch(p, job):
            return self._risk_watch(p["day"])

        @self.jobs.handler("digest.weekly")
        def digest(p, job):
            return self._digest(p["week"])

        @self.jobs.handler("recording.ingest")
        def ingest(p, job):
            return self._ingest(p["source"], p["call"], p.get("consented", False))

        @self.jobs.handler("crm.sync")
        def sync(p, job):
            return self._sync(p["call"], p["user"], p.get("rev"))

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

    # ---------- who sees what ----------
    def _sees(self, who, deal, call_id=None):
        """A rep reads their own deals, and calls they were on."""
        if self._role(who) != "Rep" or DEALS[deal]["owner"] == who:
            return True
        return any(who in e["call"]["speakers"] for e in self.desk.entries(deal) if call_id in (None, e["call"]["id"]))

    # ---------- persistence ----------
    @contextmanager
    def unit(self):
        """A write transaction around one operation. If another process has written since we last looked, its work
        is loaded first; if the operation fails, memory goes back to what is saved. A refusal is still recorded."""
        refused = None
        with self.s.lock:
            outer = self.s.depth == 0
            try:
                with self.s.tx():
                    if outer and (self._stale or self.s.data_version() != self._seen):
                        self._restore()
                        self._stale, self._seen = False, self.s.data_version()
                    try:
                        yield
                    except (Forbidden, PermissionError) as e:
                        refused = e
            except BaseException:
                self._stale = True
                raise
        if refused is not None:
            raise refused

    def _restore(self):
        """Load every saved review and setting, and the mock systems' state (the real ones keep their own)."""
        d = self.desk
        d.calls, d.log = {}, []
        d.crm, d.tasks, d.mail = MockCRM(DEALS, fail_first_patch=True), MockTasks(), MockMail()
        d.rules["manager_amount_change_pct"] = self.s.setting("manager_amount_change_pct")
        self.limits.per_minute = self.s.setting("rate_per_minute")
        for row in self.s.list("reviews", limit=100000):
            self.desk.calls[row["call"]["id"]] = _clean(row)
        m = self.s.get("mocks", "state")
        if m:
            crm, self.desk.tasks.tasks, self.desk.mail.drafts = self.desk.crm, m["tasks"], m["drafts"]
            crm.deals, crm.notes, crm.seen, crm.fail_next = m["deals"], m["notes"], m["seen"], m["fail_next"]
            self.desk.tasks.seen = {k: v for k, v in m["task_seen"].items()}
            self.desk.mail.seen = {k: v for k, v in m["mail_seen"].items()}
            self.desk.log = m["log"]

    def _save(self, call_id):
        e = self.desk.calls[call_id]
        self.s.put("reviews", call_id, e, status=e["status"])
        self._save_mocks()

    def _save_mocks(self):
        crm = self.desk.crm
        self.s.put("mocks", "state", {"deals": crm.deals, "notes": crm.notes, "seen": crm.seen, "fail_next": crm.fail_next,
                                      "tasks": self.desk.tasks.tasks, "task_seen": self.desk.tasks.seen, "drafts": self.desk.mail.drafts,
                                      "mail_seen": self.desk.mail.seen, "log": self.desk.log})

    def version(self, call_id):
        row = self.s.get("reviews", call_id)
        if row is None:
            raise KeyError(call_id)
        return row["_version"]

    def _expect(self, call_id, expect):
        if expect is not None and self.version(call_id) != int(expect):
            raise Conflict(f"{call_id} changed since you loaded it (version {self.version(call_id)}, you had {expect}): reload and try again")

    def today(self):
        return datetime.fromtimestamp(self.s.clock(), timezone.utc).strftime("%Y-%m-%d")

    # ---------- arriving calls ----------
    def _refuse(self, source, why):
        self.hooks.log(source, None, "rejected", why)
        self.audit.record(source, "webhook.rejected", f"source:{source}", {"why": why}, role="Service")
        raise PermissionError(why)

    @atomic
    def webhook(self, source, headers, body: bytes):
        h = {k.lower(): v for k, v in headers.items()}
        if source == "Zoom":
            try:
                age = abs(self.s.clock() - int(h.get("x-zm-request-timestamp", "0")))
            except ValueError:
                age = float("inf")
            if age > int(self.s.setting("webhook_tolerance_seconds")):
                self._refuse(source, "timestamp outside the window")
        if source == "Google Meet":
            scheme, _, token = h.get("authorization", "").partition(" ")
            try:
                oidc.verify(token if scheme.lower() == "bearer" else "", self.google_keys(), self.google_audience, self.google_pusher, self.s.clock())
            except PermissionError as e:
                self._refuse(source, str(e))
        else:
            secret = self.s.setting({"Zoom": "zoom_secret", "Fireflies": "fireflies_secret"}[source])
            if not SRC.verify(source, secret, headers, body):
                self._refuse(source, "bad signature" if secret else "no signing secret is set")
        try:                                                   # nothing in the body is read before its signature holds
            d = json.loads(body)
            if source == "Zoom" and d.get("event") == "endpoint.url_validation":
                return SRC.zoom_url_validation(secret, str(d["payload"]["plainToken"])[:200])
            call_id = d.get("payload", {}).get("object", {}).get("uuid") or d.get("meetingId") or d.get("call")
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ValueError("the event body can't be read")
        if not isinstance(call_id, str) or not CALL_ID.fullmatch(call_id):
            raise ValueError("the event names no recording")
        if not self.hooks.once(source, event_id(source, body)):
            self.audit.record(source, "recording.duplicate", f"call:{call_id}", {"via": "webhook", "handled": "once"}, role="Service")
            return {"duplicate": True, "call": call_id}
        return self._queue(source, call_id, "webhook")

    @atomic
    def poll(self, source, call_id):
        """Gong has no transcript webhook: a scheduled job asks /v2/calls for new calls."""
        return self._queue(source, call_id, "poll")

    def _queue(self, source, call_id, via):
        job = self.jobs.enqueue("recording.ingest", {"source": source, "call": call_id}, key=f"ingest:{source}:{call_id}",
                                max_attempts=int(self.s.setting("max_attempts")))
        self.audit.record(source, "recording.duplicate" if job["duplicate"] else "recording.received", f"call:{call_id}", {"via": via}, role="Service")
        return job

    def _ingest(self, source, call_id, consented=False):
        c = self.all.get(call_id)
        if c is None:
            raise Permanent(f"{source} has no recording {call_id}")
        if call_id in self.desk.calls:                          # a second trigger never starts a review over
            return {"status": "already reviewed", "review": self.desk.calls[call_id]["status"]}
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
        self._save(call_id)
        status = "no transcript" if why else "in review"
        self.s.put("calls", call_id, rec, status=status)
        self.audit.record("system", "call.ingested", f"call:{call_id}", {"source": source, "lines": len(lines),
                                                                        "proposals": len(self.desk.calls[call_id]["items"])}, role="system")
        return {"status": status, "proposals": len(self.desk.calls[call_id]["items"])}

    @atomic
    def confirm_consent(self, who, call_id):
        row = self.s.get("calls", call_id)
        if row is None:
            raise KeyError(call_id)
        self._need(who, "call.consent", f"call:{call_id}")
        if DEALS[row["deal"]]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, "call.consent", f"call:{call_id}", "only the deal owner or the sales manager confirms consent")
        if row["_status"] != "held":
            raise ValueError("this call isn't waiting for consent")
        self.audit.record(who, "call.consent_confirmed", f"call:{call_id}", {}, role=self._role(who))
        return self.jobs.enqueue("recording.ingest", {"source": row["source"], "call": call_id, "consented": True}, key=f"ingest:{row['source']}:{call_id}:consent")

    # ---------- review ----------
    def _owner_check(self, who, entry, perm, target):
        self._need(who, perm, target)
        deal = entry["call"]["deal"]
        if DEALS[deal]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, perm, target, f"{deal} is {TEAM[DEALS[deal]['owner']]['name']}'s deal")

    @atomic
    def decide(self, who, item_id, accept=True, expect=None):
        entry, it = self.desk.item(item_id)
        cid = entry["call"]["id"]
        self._owner_check(who, entry, "call.review", f"item:{item_id}")
        self._expect(cid, expect)
        if accept and (it["state"] == "accepted" or (it["state"] == "awaiting_manager" and self._role(who) != "Sales manager")):
            return it                                              # someone already did this: keep their decision and their undo step
        self._remember(who, entry)
        self._decide(who, entry, it, accept)
        self._refresh(cid)
        return it

    def _decide(self, who, entry, it, accept):
        item_id, cid, was = it["id"], entry["call"]["id"], it["state"]
        self.desk.decide(item_id, who, accept)
        self.audit.record(who, "item." + ("approved" if was == "awaiting_manager" and it["state"] == "accepted" else it["state"]), f"item:{item_id}",
                          {"call": cid, "kind": it["kind"], "field": it.get("field"), "to": it.get("to")}, role=self._role(who))
        if it["state"] == "awaiting_manager":
            self._awaiting(entry, it, who)

    def _remember(self, who, entry):
        """Keep the review as it was, so the last ten steps can be undone."""
        self._changed(entry)
        entry["undo"] = [*entry.get("undo", []), {"by": who, "items": copy.deepcopy(entry["items"])}][-10:]

    def _changed(self, entry):
        """A sync that is still waiting to run was asked for before this change, so it no longer counts."""
        if entry.get("asked") == entry["rev"]:
            entry["rev"] += 1

    @atomic
    def undo(self, who, call_id, expect=None):
        """Take back your own last step on a call. Someone else's step on top of it blocks this, and so does a sync."""
        entry = self.desk.calls[call_id]
        self._owner_check(who, entry, "call.review", f"call:{call_id}")
        self._expect(call_id, expect)
        if entry["status"] == "synced":
            raise ValueError("this call is already synced")
        if not entry.get("undo"):
            raise ValueError("nothing to undo")
        if entry["undo"][-1]["by"] != who:
            raise ValueError(f"{USERS[entry['undo'][-1]['by']]['name']} made the last change")
        self._changed(entry)
        waiting = {i["id"]: i for i in entry["items"] if i["state"] == "awaiting_manager"}
        entry["items"] = entry["undo"].pop()["items"]
        for it in entry["items"]:
            if it.get("field") == "amount" and it["state"] in ("proposed", "awaiting_manager"):
                self.desk.recheck(entry, it)                       # the threshold may have moved since
        entry["status"] = "review"
        self.desk._status(entry)
        withdrawn = [i for i in entry["items"] if i["id"] in waiting and i["state"] != "awaiting_manager"]
        if withdrawn:                                              # the manager was already asked: say it's off, and ask afresh next time
            entry["rev"] += 1
            mgr = next(u for u, x in USERS.items() if x["role"] == "Sales manager")
            for i in withdrawn:
                key = f"withdrawn:{i['id']}:r{entry['rev']}"
                self.jobs.enqueue("slack.alert", {"key": key, "channel": f"@{mgr}", "text": f"{USERS[who]['name']} withdrew {i['field'].replace('_', ' ')} on "
                                                  f"{DEALS[entry['call']['deal']]['company']}. Nothing to approve."}, key=f"slack:{key}")
        self.audit.record(who, "review.undone", f"call:{call_id}", {"withdrawn": [i["id"] for i in withdrawn]}, role=self._role(who))
        self._refresh(call_id)
        return {"status": entry["status"], "left": len(entry["undo"])}

    def _awaiting(self, entry, it, who):
        c = entry["call"]
        mgr = next(u for u, x in USERS.items() if x["role"] == "Sales manager")
        line = entry["lines"][it["line"]] if it.get("line") is not None else None
        fmt = (lambda v: f"${v:,}") if it["field"] == "amount" else str  # noqa: E731
        text = (f"{USERS[who]['name']} asks you to approve {it['field'].replace('_', ' ')} {fmt(it['from'])} → {fmt(it['to'])} on {DEALS[c['deal']]['company']}"
                f" ({c['title']})." + (f" The call: “{line['text']}”" if line else ""))
        key = f"approve:{it['id']}:r{entry['rev']}:{it['to']}"          # a new value is a new question
        self.jobs.enqueue("slack.alert", {"key": key, "channel": f"@{mgr}", "text": text}, key=f"slack:{key}")
        self.emit("item.awaiting_manager", {"item": it["id"], "call": c["id"], "deal": c["deal"], "field": it["field"], "from": it["from"], "to": it["to"],
                                            "requested_by": who}, key=f"{it['id']}:r{entry['rev']}:{it['to']}")

    @atomic
    def accept_clean(self, who, call_id, expect=None):
        entry = self.desk.calls[call_id]
        self._owner_check(who, entry, "call.review", f"call:{call_id}")
        self._expect(call_id, expect)
        clean = [it for it in entry["items"] if it["state"] == "proposed" and not it["problems"]]
        if clean:
            self._remember(who, entry)                             # one step, however many proposals
            for it in clean:
                self._decide(who, entry, it, True)
            self._refresh(call_id)
        return len(clean)

    @atomic
    def resolve_conflict(self, who, item_id, keep, expect=None):
        entry, _ = self.desk.item(item_id)
        self._owner_check(who, entry, "call.review", f"item:{item_id}")
        self._expect(entry["call"]["id"], expect)
        if keep not in ("call", "crm"):
            raise ValueError("keep is 'call' or 'crm'")
        self._remember(who, entry)
        it = self.desk.resolve_conflict(item_id, who, keep)
        self.audit.record(who, "item.conflict_resolved", f"item:{item_id}", {"kept": keep}, role=self._role(who))
        self._refresh(entry["call"]["id"])
        return it

    @atomic
    def edit(self, who, item_id, changes, expect=None):
        """Fix a proposal by hand; every check runs again on the new value before it can be accepted."""
        entry, _ = self.desk.item(item_id)
        self._owner_check(who, entry, "call.review", f"item:{item_id}")
        self._expect(entry["call"]["id"], expect)
        self._remember(who, entry)
        try:
            it = self.desk.edit(item_id, who, **{str(k): v for k, v in changes.items() if k not in ("item_id", "user")})
        except DeskError as e:
            raise ValueError(str(e))
        self.audit.record(who, "item.edited", f"item:{item_id}", {"fields": sorted(changes), "problems": [p["level"] for p in it["problems"]]}, role=self._role(who))
        self._refresh(entry["call"]["id"])
        return it

    @atomic
    def request_sync(self, who, call_id, expect=None):
        self._need(who, "call.sync", f"call:{call_id}")
        e = self.desk.calls[call_id]
        if DEALS[e["call"]["deal"]]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, "call.sync", f"call:{call_id}", "only the deal owner or the sales manager syncs")
        self._expect(call_id, expect)
        if e["status"] != "ready":
            raise ValueError({"review": "decide every proposal first", "manager": "waiting for the manager", "synced": "already synced",
                              "failed": "no transcript to sync"}[e["status"]])
        def ask():
            return self.jobs.enqueue("crm.sync", {"call": call_id, "user": who, "rev": e["rev"]}, key=f"sync:{call_id}:r{e['rev']}")
        job = ask()
        if job["duplicate"] and job["status"] == "dead":             # it gave up during an outage: try again
            self.jobs.retry(job["id"], who)
            job["status"] = "queued"
        elif job["duplicate"] and job["status"] == "dropped":
            e["rev"] += 1
            job = ask()
        e["asked"] = e["rev"]
        self._save(call_id)
        self.audit.record(who, "sync.requested", f"call:{call_id}", {"crm": self.s.setting("crm")}, role=self._role(who))
        return job

    def _sync(self, call_id, user, rev=None):
        crm = self.s.setting("crm")
        self.adapters["crm"].call("deals.batch_read", call=call_id)          # a 502 here retries the job before anything is written
        e = self.desk.calls[call_id]
        if rev not in (None, e["rev"]):
            return {"stopped": "the review changed after this sync was asked for"}
        acc = [i for i in e["items"] if i["state"] == "accepted"]
        fields = {i["field"]: i["to"] for i in acc if i["kind"] == "crm"}
        crms.to_crm(crm, fields)                                             # refuse an unmapped field before writing
        if e["status"] == "synced":                                          # the job ran twice: nothing left to write
            return {"steps": len(e["synced"]["steps"])}
        try:
            done = self.desk.sync(call_id, user, at=e["call"]["at"][:10] + "T18:00",
                                  done_at=datetime.fromtimestamp(self.s.clock(), timezone.utc).strftime("%Y-%m-%dT%H:%M"))
        except ChangedInCRM as err:
            self._refresh(call_id)
            self.audit.record("system", "sync.stopped", f"call:{call_id}", {"why": str(err)}, role="system")
            key = f"conflict:{call_id}:r{e['rev']}"
            self.jobs.enqueue("slack.alert", {"key": key, "channel": f"@{DEALS[e['call']['deal']]['owner']}",
                                              "text": f"{e['call']['title']} was not synced. {err}. Pick which value to keep."}, key=f"slack:{key}")
            return {"stopped": str(err)}
        tasks = [{"text": i["text"], "owner": i["owner"], "due": i["due"]} for i in acc if i["kind"] == "action" and i.get("owner")]
        reqs = crms.requests(crm, e["call"]["deal"], fields, e.get("summary") or RECORDED.get(call_id, {}).get("summary", ""), tasks, f"{call_id}-r{e['rev']}")
        self.s.put("syncs", call_id, {"call": call_id, "crm": crm, "by": user, "steps": done["steps"], "requests": reqs}, status="done")
        self._refresh(call_id)
        self.emit("sync.done", {"call": call_id, "deal": e["call"]["deal"], "crm": crm, "fields": fields, "tasks": len(tasks)}, key=f"{call_id}:r{e['rev']}")
        self.audit.record(user, "sync.done", f"call:{call_id}", {"crm": crm, "fields": sorted(fields), "tasks": len(tasks)}, role=self._role(user))
        return {"steps": len(done["steps"])}

    def _refresh(self, call_id):
        was = (self.s.get("reviews", call_id) or {}).get("status")
        self._save(call_id)
        e = self.desk.calls[call_id]
        if e["status"] == "ready" and was != "ready":
            self.emit("call.ready", {"call": call_id, "deal": e["call"]["deal"], "accepted": sum(i["state"] == "accepted" for i in e["items"])},
                      key=f"{call_id}:r{e['rev']}")
        row = self.s.get("calls", call_id)
        if row:
            st = {"review": "in review", "manager": "waiting for the manager", "ready": "ready to sync", "synced": "synced", "failed": "no transcript"}
            self.s.put("calls", call_id, {k: v for k, v in row.items() if not k.startswith("_")}, status=st[self.desk.calls[call_id]["status"]])

    # ---------- operations ----------
    @atomic
    def error_action(self, who, job_id, what):
        self._need(who, "errors.manage", f"job:{job_id}")
        getattr(self.jobs, what)(job_id, who)
        return self.jobs.get(job_id)

    @atomic
    def update_setting(self, who, key, value):
        self._need(who, "settings.edit", key)
        if key not in DEFAULT_SETTINGS:
            raise KeyError(key)
        if key in SECRETS and not (isinstance(value, str) and 16 <= len(value) <= 200):
            raise ValueError(f"{key} must be 16 to 200 characters")
        if key == "alert_channel" and not (isinstance(value, str) and re.fullmatch(r"#[a-z0-9_-]{1,79}", value)):
            raise ValueError("alert_channel looks like #deal-desk")
        if key == "crm" and not (isinstance(value, str) and value in crms.CRMS):
            raise ValueError(f"crm is one of {sorted(crms.CRMS)}")
        if key in LIMITS:
            lo, hi = LIMITS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
                raise ValueError(f"{key} must be a whole number from {lo} to {hi}")
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} is one of {list(CHOICES[key])}")
        old = self.s.setting(key)
        self.s.set_setting(key, value)
        hide = key in SECRETS
        detail = {"old": "(hidden)" if hide else old, "new": "(hidden)" if hide else value}
        if key == "manager_amount_change_pct":
            detail["rechecked"] = self._apply_threshold(value)
        if key == "rate_per_minute":
            self.limits = RateLimit(self.s.clock, per_minute=value)
        self.audit.record(who, "settings.changed", key, detail, role=self._role(who))
        return detail

    def _open_amounts(self):
        for cid, e in self.desk.calls.items():
            if e["status"] in ("synced", "failed"):
                continue
            for it in e["items"]:
                if it["kind"] == "crm" and it["field"] == "amount" and it["state"] in ("proposed", "awaiting_manager"):
                    yield cid, e, it

    @atomic
    def threshold_preview(self, pct, who=None):
        """What-if: which open amount changes would need the manager at another threshold, before anyone changes it."""
        lo, hi = LIMITS["manager_amount_change_pct"]
        if not lo <= int(pct) <= hi:
            raise ValueError(f"threshold must be {lo} to {hi}")
        out = []
        for cid, e, it in self._open_amounts():
            deal = self.desk.crm.get(e["call"]["deal"])
            if not deal.get("amount") or it["to"] is None or (who and not self._sees(who, e["call"]["deal"])):
                continue
            change = round(100 * (it["to"] - deal["amount"]) / deal["amount"])
            out.append({"item": it["id"], "call": cid, "company": deal["company"], "from": deal["amount"], "to": it["to"], "change_pct": change,
                        "now": it["needs"] == "manager", "would": abs(change) >= int(pct)})
        return {"pct": int(pct), "current": self.desk.rules["manager_amount_change_pct"], "items": out,
                "newly_manager": [x["item"] for x in out if x["would"] and not x["now"]], "no_longer_manager": [x["item"] for x in out if x["now"] and not x["would"]]}

    def _apply_threshold(self, pct):
        self.desk.rules["manager_amount_change_pct"] = pct
        changed = []
        for cid, e, it in list(self._open_amounts()):
            before = it["needs"]
            self.desk.recheck(e, it)
            if it["needs"] != before:
                changed.append(it["id"])
                if it["state"] == "awaiting_manager" and it["needs"] != "manager":
                    it["state"] = "accepted"
            self.desk._status(e)
            self._refresh(cid)
        return changed

    # ---------- finding things ----------
    @atomic
    def list_calls(self, who, status=None, deal=None, q=None, limit=25, offset=0):
        self._need(who, "read", "calls")
        ql = (q or "").lower()

        def where(r):
            company = DEALS[r["deal"]]["company"].lower()
            return self._sees(who, r["deal"], r["id"]) and (not deal or r["deal"] == deal) and (not ql or ql in r["title"].lower() or ql in company)
        p = self.s.page("calls", status=status, where=where, limit=max(1, min(int(limit), 100)), offset=max(0, int(offset)))
        p["items"] = [dict(_clean(r), status=r["_status"]) for r in p["items"]]
        return p

    @atomic
    def call_detail(self, who, call_id):
        self._need(who, "read", f"call:{call_id}")
        row = self.s.get("calls", call_id)
        if row is None and call_id in self.desk.past:
            e = self.desk.past[call_id]
            row = {"id": call_id, "title": e["call"]["title"], "deal": e["call"]["deal"], "at": e["call"]["at"], "source": e["call"]["source"], "_status": "synced"}
        if row is None or not self._sees(who, row["deal"], call_id):      # the same answer either way, so an id reveals nothing
            raise KeyError(call_id)
        e = self.desk.calls.get(call_id) or self.desk.past.get(call_id)
        return {"call": dict(_clean(row), status=row["_status"]), "review": e and {k: e[k] for k in ("status", "items", "rev", "synced", "redacted")},
                "summary": e and (e.get("summary") or e["call"].get("summary") or RECORDED.get(call_id, {}).get("summary")), "lines": e and e.get("lines"), "stats": e and e.get("stats"), "version": e and (1 if e.get("past") else self.version(call_id)),
                "can_undo": bool(e and e["status"] != "synced" and e.get("undo") and e["undo"][-1]["by"] == who)}

    @atomic
    def search(self, who, q, speaker=None, deal=None, limit=30):
        self._need(who, "read", "search")
        if speaker not in (None, "customer", "team"):
            raise ValueError("speaker is customer or team")
        if len(q) > 200:
            raise ValueError("a question is up to 200 characters")
        return SEARCH.search([e for e in self.desk.entries() if self._sees(who, e["call"]["deal"], e["call"]["id"])], q, who=speaker, deal=deal, limit=limit)

    # ---------- deals across calls ----------
    def _state(self, deal):
        """What people added to a deal: forecast calls, promises marked by hand, roles set by hand, tasks for gaps."""
        row = self.s.get("deals", deal)
        if row:
            return _clean(row), row["_version"]
        return {"rep": past.REP_CALLS.get(deal, "pipeline"), "manager": None, "roles": {}, "tasks": {},
                "marks": {k: v for k, v in past.MARKS.items() if any(k.startswith(e["call"]["id"] + "-") for e in self.desk.entries(deal))}}, 0

    def _change(self, who, deal, perm, expect):
        if deal not in DEALS or not self._sees(who, deal):
            raise KeyError(deal)
        self._need(who, perm, f"deal:{deal}")
        if DEALS[deal]["owner"] != who and self._role(who) != "Sales manager":
            self._deny(who, perm, f"deal:{deal}", f"{deal} is {TEAM[DEALS[deal]['owner']]['name']}'s deal")
        state, version = self._state(deal)
        if expect is not None and int(expect) != version:
            raise Conflict(f"{deal} changed since you loaded it (version {version}, you had {expect}): reload and try again")
        return state

    def _view(self, deal, state):
        return deals.view(deal, self.desk.crm.get(deal), self.desk.entries(deal), state, self.today())

    @atomic
    def deal(self, who, deal):
        self._need(who, "read", f"deal:{deal}")
        if deal not in DEALS or not self._sees(who, deal):
            raise KeyError(deal)
        state, version = self._state(deal)
        crm = self.desk.crm.get(deal)
        return dict(self._view(deal, state), crm=crm, version=version,
                    forecast=deals.row(deal, crm, self.desk.entries(deal), state, self.today(), past.QUARTER["end"]))

    @atomic
    def brief(self, who, deal):
        """What to bring to the next call. Seen by whoever can read the deal; it changes nothing."""
        self._need(who, "read", f"deal:{deal}")
        if deal not in DEALS or not self._sees(who, deal):
            raise KeyError(deal)
        b = BRIEF.brief(deal, self.desk.crm.get(deal), self.desk.entries(deal), self._state(deal)[0], self.today())
        return dict(b, text=BRIEF.text(b, self.today()))

    @atomic
    def forecast(self, who, assume=()):
        """The quarter over the deals this person can see. `assume` treats named failing checks as done, and saves nothing."""
        self._need(who, "read", "forecast")
        seen = {d: self.desk.crm.get(d) for d in DEALS if self._sees(who, d)}
        return deals.forecast(seen, self.desk.entries(), {d: self._state(d)[0] for d in seen}, self.today(), past.QUARTER, set(assume))

    @atomic
    def call_deal(self, who, deal, call, note="", expect=None):
        """The owner sets the rep's forecast call. The manager sets their own next to it, with a reason, and never overwrites the rep's."""
        state = self._change(who, deal, "forecast.call", expect)
        if call not in deals.CATEGORIES and not (call is None and self._role(who) == "Sales manager"):
            raise ValueError(f"call is one of {', '.join(deals.CATEGORIES)}")
        if not isinstance(note, str) or len(note) > 300:
            raise ValueError("a note is up to 300 characters")
        if self._role(who) == "Sales manager":
            if call and call != state["rep"] and not note.strip():
                raise ValueError("say why your call differs from the rep's")
            state["manager"] = {"call": call, "note": note.strip(), "by": who, "at": self.today()} if call else None
        else:
            state["rep"] = call
        self.s.put("deals", deal, state)
        self.audit.record(who, "forecast.called", f"deal:{deal}", {"call": call, "note": note.strip()}, role=self._role(who))
        return self.deal(who, deal)

    @atomic
    def mark_promise(self, who, promise, state, expect=None):
        """What a person knows beats what the calls show. state=None goes back to the calls."""
        deal = next((e["call"]["deal"] for e in self.desk.entries() for p in (e.get("read") or {}).get("promises", []) if p["id"] == promise), None)
        if deal is None:
            raise KeyError(promise)
        st = self._change(who, deal, "deal.edit", expect)
        if state is None:
            st["marks"].pop(promise, None)
        elif state in deals.STATES:
            st["marks"][promise] = {"state": state, "by": who, "at": self.today()}
        else:
            raise ValueError("state is kept, broken or null")
        self.s.put("deals", deal, st)
        self.audit.record(who, "promise.marked", f"promise:{promise}", {"state": state}, role=self._role(who))
        return self.deal(who, deal)

    @atomic
    def set_role(self, who, deal, name, role, expect=None):
        st = self._change(who, deal, "deal.edit", expect)
        if not any(p["name"] == name for p in self._view(deal, st)["people"]):
            raise KeyError(name)
        if role is None:
            st["roles"].pop(name, None)
        elif role in deals.ROLES:
            st["roles"][name] = role
        else:
            raise ValueError(f"role is one of {', '.join(deals.ROLES)}")
        self.s.put("deals", deal, st)
        self.audit.record(who, "role.set", f"deal:{deal}", {"name": name, "role": role}, role=self._role(who))
        return self.deal(who, deal)

    @atomic
    def plan_gap(self, who, deal, gap, expect=None):
        """Turn a gap in the buying group into a task for the deal's owner, once."""
        st = self._change(who, deal, "deal.edit", expect)
        g = next((x for x in self._view(deal, st)["gaps"] if x["id"] == gap), None)
        if g is None:
            raise KeyError(gap)
        if not g["task"]:
            t = self.desk.tasks.create(deals.gap_task(g, DEALS[deal]["company"]), DEALS[deal]["owner"], None, key=f"gap:{deal}:{gap}")
            st["tasks"][gap] = t["id"]
            self.s.put("deals", deal, st)
            self._save_mocks()
            self.audit.record(who, "task.created", f"deal:{deal}", {"gap": gap, "task": t["id"]}, role=self._role(who))
        return self.deal(who, deal)

    # ---------- deal risk ----------
    def assess(self, day=None):
        day = day or self.today()
        by = {}
        for e in self.desk.calls.values():
            by.setdefault(e["call"]["deal"], []).append(e)
        return [risk.assess(d, self.desk.crm.get(d), es, day) for d, es in sorted(by.items())]

    @atomic
    def risks(self, who):
        self._need(who, "read", "risks")
        return sorted([dict(_clean(r), level=r["_status"]) for r in self.s.list("risks") if self._sees(who, r["deal"])], key=lambda r: -r["score"])

    @atomic
    def run_risk_watch(self, who, day=None):
        self._need(who, "risk.run", "risk")
        day = day or self.today()
        return self.jobs.enqueue("risk.watch", {"day": day}, key=f"risk:{day}:manual:{who}")

    def _risk_watch(self, day):
        floor = {"medium": 25, "high": 45}[self.s.setting("risk_alert_level")]
        alerts = 0
        for r in self.assess(day):
            prev = self.s.get("risks", r["deal"]) or {}
            told = set(prev.get("alerted", []))
            new = [s for s in r["signals"] if s["kind"] not in told]
            if r["score"] >= floor and new:
                owner = r["owner"]
                top = "; ".join(s["text"].rstrip(".") for s in new[:3]) + "."
                key = f"risk:{r['deal']}:{','.join(sorted(s['kind'] for s in new))}"
                text = f"{r['company']} is at {r['level']} risk ({r['score']}): {top}"
                self.jobs.enqueue("slack.alert", {"key": key, "channel": self.s.setting("alert_channel"), "text": text + f" Owner: {USERS[owner]['name']}."},
                                  key=f"slack:{key}")
                self.emit("deal.at_risk", {"deal": r["deal"], "score": r["score"], "level": r["level"], "new": [s["kind"] for s in new]}, key=key)
                told |= {s["kind"] for s in new}
                alerts += 1
            self.s.put("risks", r["deal"], dict(r, alerted=sorted(told), trend=(prev.get("score") is not None) and r["score"] - prev["score"] or 0),
                       status=r["level"])
        self.audit.record("system", "risk.watched", f"day:{day}", {"alerts": alerts}, role="system")
        return {"deals": len(self.assess(day)), "alerts": alerts}

    def _digest(self, week):
        sent = 0
        risks = {r["deal"]: r for r in self.s.list("risks")}
        for u, x in USERS.items():
            if x["role"] != "Rep":
                continue
            mine = [e for e in self.desk.calls.values() if DEALS[e["call"]["deal"]]["owner"] == u]
            if not mine:
                continue
            review = [e["call"]["title"] for e in mine if e["status"] == "review"]
            waiting = sum(i["state"] == "awaiting_manager" for e in mine for i in e["items"])
            ready = [e["call"]["title"] for e in mine if e["status"] == "ready"]
            late = sum(p["ours"] and p["state"] in ("broken", "overdue") for d in DEALS if DEALS[d]["owner"] == u for p in self._view(d, self._state(d)[0])["promises"])
            hot = [f"{r['company']} ({r['score']})" for r in risks.values() if r["owner"] == u and r["level"] == "high"]
            text = (f"Your week, {x['name'].split()[0]}: {len(review)} call{'s' if len(review) != 1 else ''} to review"
                    + (f" ({', '.join(review)})" if review else "") + f", {len(ready)} ready to sync, {waiting} change{'s' if waiting != 1 else ''} waiting for the manager"
                    + (f", {late} promise{'s' if late != 1 else ''} to customers past due" if late else "")
                    + (f". Deals at high risk: {', '.join(hot)}." if hot else "."))
            self.jobs.enqueue("slack.alert", {"key": f"digest:{week}:{u}", "channel": f"@{u}", "text": text}, key=f"slack:digest:{week}:{u}")
            sent += 1
        return {"digests": sent}

    @atomic
    def schedule(self):
        """The worker's tick: a heartbeat for /api/ready, the risk watch once a day, the digest on Mondays (each idempotent per day or week)."""
        now = datetime.fromtimestamp(self.s.clock(), timezone.utc)
        day = now.strftime("%Y-%m-%d")
        self.s.set_setting("worker_seen_at", self.s.clock())
        self.jobs.enqueue("risk.watch", {"day": day}, key=f"risk:{day}")
        if now.weekday() == 0:
            week = now.strftime("%G-W%V")
            self.jobs.enqueue("digest.weekly", {"week": week}, key=f"digest:{week}", delay=60)

    # ---------- outgoing webhooks, keys, exports ----------
    @atomic
    def subscribe(self, who, url, events):
        self._need(who, "webhooks.manage", "webhooks")
        egress.check_url(url)
        if not isinstance(events, list):
            raise ValueError("events is a list")
        bad = [e for e in events if e not in EVENTS]
        if bad or not events:
            raise ValueError(f"unknown events {bad}; choose from {list(EVENTS)}")
        secret = "whsec_" + self.keys.token(18)
        cur = self.s.x("INSERT INTO subscriptions (url, events, secret, created_by, created_at) VALUES (?,?,?,?,?)",
                       (url, json.dumps(sorted(events)), secret, who, self.s.clock()))
        self.audit.record(who, "webhook.subscribed", f"subscription:{cur.lastrowid}", {"url": url, "events": sorted(events)}, role=self._role(who))
        return {"id": cur.lastrowid, "url": url, "events": sorted(events), "secret": secret}

    @atomic
    def unsubscribe(self, who, sub_id):
        self._need(who, "webhooks.manage", "webhooks")
        if self.s.x("UPDATE subscriptions SET disabled_at=? WHERE id=? AND disabled_at IS NULL", (self.s.clock(), sub_id)).rowcount != 1:
            raise KeyError(sub_id)
        self.audit.record(who, "webhook.unsubscribed", f"subscription:{sub_id}", {}, role=self._role(who))

    def subscriptions(self):
        return [dict(r, events=json.loads(r["events"]), secret=r["secret"][:9] + "…") for r in self.s.x("SELECT * FROM subscriptions ORDER BY id")]

    def emit(self, event, data, key):
        for sub in self.s.x("SELECT id, events FROM subscriptions WHERE disabled_at IS NULL").fetchall():
            if event in json.loads(sub["events"]):
                eid = f"{event}:{key}"
                self.jobs.enqueue("webhook.deliver", {"sub": sub["id"], "event": event, "id": eid, "data": data},
                                  key=f"wh:{sub['id']}:{eid}", max_attempts=5)

    @atomic
    def create_key(self, who, user, label):
        self._need(who, "keys.manage", "keys")
        if user not in USERS or not isinstance(label, str) or len(label) > 80:
            raise ValueError("a key needs a known user and a label of up to 80 characters")
        k = self.keys.create(user, label, who)
        self.audit.record(who, "key.created", f"key:{k['id']}", {"user": user, "label": label}, role=self._role(who))
        return k

    @atomic
    def revoke_key(self, who, key_id):
        self._need(who, "keys.manage", "keys")
        if not self.keys.revoke(key_id):
            raise KeyError(key_id)
        self.audit.record(who, "key.revoked", f"key:{key_id}", {}, role=self._role(who))

    @atomic
    def export_csv(self, who, what):
        self._need(who, "export", f"export:{what}")
        if what == "calls":
            rows = [{"call": r["id"], "title": r["title"], "deal": r["deal"], "company": DEALS[r["deal"]]["company"], "source": r["source"], "at": r["at"],
                     "status": r["_status"], "unknown_speakers": "; ".join(r.get("unknown") or []), "gate": r.get("gate") or ""} for r in self.s.list("calls", limit=100000)]
        elif what == "proposals":
            rows = [{"item": i["id"], "call": cid, "kind": i["kind"], "field": i.get("field") or "", "to": "" if i["kind"] == "email" else i.get("to") if i["kind"] == "crm" else i.get("text", ""),
                     "state": i["state"], "decided_by": i.get("decided_by") or "", "needs": i["needs"],
                     "problems": "; ".join(p["text"] for p in i["problems"])} for cid, e in sorted(self.desk.calls.items()) for i in e["items"]]
        elif what == "risks":
            rows = [{"deal": r["deal"], "company": r["company"], "owner": r["owner"], "stage": r["stage"], "amount": r.get("amount") or "", "score": r["score"],
                     "level": r["level"], "signals": "; ".join(s["text"] for s in r["signals"])} for r in self.risks(who)]
        elif what == "audit":
            rows = [{k: e[k] for k in ("seq", "actor", "role", "action", "target")} for e in self.audit.entries(limit=100000)]
        else:
            raise KeyError(what)
        self.audit.record(who, "export", f"export:{what}", {"rows": len(rows)}, role=self._role(who))
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows([{k: csv_cell(v) for k, v in r.items()} for r in rows])
        return buf.getvalue()

    def integrations(self):
        return [dict(a.status(), key=k, needs=ENV[k]) for k, a in self.adapters.items()]

    def snapshot(self):
        clean = lambda r: {k: v for k, v in r.items() if k != "_version"}  # noqa: E731
        return {"calls": [clean(r) for r in self.s.list("calls")], "syncs": [clean(r) for r in self.s.list("syncs")],
                "jobs": self.jobs.list(limit=300), "job_counts": self.jobs.counts(), "audit": self.audit.entries(limit=300),
                "audit_ok": self.audit.verify(), "integrations": self.integrations(), "roles": self.roles.matrix(), "users": self.roles.users,
                "settings": {k: "(set)" if k in SECRETS else self.s.setting(k) for k in DEFAULT_SETTINGS},
                "limits": {k: list(v) for k, v in LIMITS.items()}, "event_types": list(EVENTS), "schema_version": self.s.schema_version(),
                "keys": self.keys.list(), "subscriptions": self.subscriptions(), "webhook_log": self.hooks.recent(40),
                "risks": sorted([_clean(r) | {"level": r["_status"]} for r in self.s.list("risks")], key=lambda r: -r["score"]),
                "slack": list(self.adapters["slack"].sent), "deliveries": self.adapters["webhooks"].calls}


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
    import random

    clock = [1795161600.0]  # 2026-11-20 08:00 UTC
    rnd = random.Random(7)
    svc = Service(Store(path, clock=lambda: clock[0]), token=lambda n: "".join(rnd.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(n)))
    hook = svc.subscribe("lin", "https://ops.ledgerline.example/hooks/debrief", ["item.awaiting_manager", "sync.done", "deal.at_risk"])
    svc.create_key("lin", "tom", "Pipeline review sheet")
    svc.adapters["webhooks"].failing[hook["url"]] = 1      # the team's endpoint is down once: the delivery retries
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
    svc.webhook("Google Meet", {"Authorization": "Bearer " + oidc.demo_issuer().token(DEMO_AUDIENCE, DEMO_PUSHER, clock[0])}, json.dumps({"call": "C-106"}).encode())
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
    stale = zoom_body("C-104")
    try:                                                   # a captured request replayed later is refused by its timestamp
        svc.webhook("Zoom", {"x-zm-request-timestamp": ts, "x-zm-signature": SRC.zoom_signature(zs, ts, stale)}, stale)
    except PermissionError as e:
        log.info("webhook refused", extra={"ctx": {"source": "Zoom", "why": str(e)}})

    clock[0] = 1796025600.0                                # Monday 2026-11-30 08:00 UTC: the worker's daily tick
    for _ in range(3):
        svc.schedule()
        svc.jobs.run_due()
        tick(300)
    return svc
