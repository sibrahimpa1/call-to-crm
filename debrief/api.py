"""Debrief's API (FastAPI). Start it with DEBRIEF_SERVICE=1 uvicorn debrief.api:app

Callers send X-API-Key (a key made by the RevOps admin, acting as one user; the first one comes from
`python -m debrief key lin`). With DEBRIEF_DEMO=1 the X-User header works too. Every caller has a rate
limit (429 with Retry-After), and so has an address that keeps failing to sign in. Changes to a call's
review take If-Match with the version from GET /api/calls/{id}; a stale version answers 409.

    POST /api/sources/{zoom|meet|fireflies}/events   signed webhooks (Zoom URL validation included)
    POST /api/sources/gong/poll/{call}               Gong is polled, not pushed
    GET  /api/calls?status=&deal=&q=&limit=&offset=  calls, filtered and paged
    GET  /api/calls/{id}                             the call, its transcript, proposals and version
    POST /api/calls/{id}/consent | accept-clean | undo | sync
    GET  /api/deals/{id}                             promises, changed facts, buying group and gaps across every call
    GET  /api/deals/{id}/brief                       what to bring to the next call, with the line behind each point
    PUT  /api/deals/{id}/call|role, POST /api/deals/{id}/task, PUT /api/promises/{id}
    GET  /api/forecast?assume=D-204:yes              the quarter as called and as the calls back it, with a what-if
    POST /api/items/{id}/accept|reject, PATCH /api/items/{id}, POST /api/items/{id}/conflict
    GET  /api/search?q=&speaker=&deal=               what was said, across every call
    GET  /api/risks, POST /api/risks/run             the deal risk watch
    GET  /api/settings/preview/manager-threshold?pct= what-if before changing the threshold
    PUT  /api/settings/{key}, GET /api/errors, POST /api/errors/{job}/retry|drop
    GET|POST /api/webhooks, DELETE /api/webhooks/{id}, POST /api/keys, DELETE /api/keys/{id}
    GET  /api/export/{calls|proposals|risks|audit}.csv, GET /api/audit, GET /api/logs
    GET  /api/health (is it up), GET /api/ready (database writable, worker alive)
"""
import os

try:
    from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
    from fastapi.concurrency import run_in_threadpool
    from fastapi.responses import JSONResponse, PlainTextResponse
except ImportError:
    FastAPI = None

from .desk import DeskError
from .platform.access import RateLimit
from .platform.auth import Forbidden
from .platform.store import Conflict
from .service import Service

MAX_BODY = 1_000_000
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
           (b"cache-control", b"no-store"), (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")]


class Edge:
    """Outside everything else: refuses a body over the limit while it is being read (so a missing or false
    Content-Length doesn't help) and adds the security headers to every answer."""

    def __init__(self, app, max_body=MAX_BODY):
        self.app, self.max_body = app, max_body

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def out(m):
            nonlocal started
            if m["type"] == "http.response.start":
                started = True
                m = dict(m, headers=list(m.get("headers", [])) + HEADERS)
            await send(m)

        async def too_big():
            await out({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": b'{"detail":"The request is too large."}'})

        chunks, size, more = [], 0, True
        while more:
            m = await receive()
            if m["type"] != "http.request":
                return
            chunks.append(m.get("body", b""))
            size += len(chunks[-1])
            more = m.get("more_body", False)
            if size > self.max_body:
                return await too_big()
        body, sent = b"".join(chunks), False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, replay, out)


SRC = {"zoom": "Zoom", "meet": "Google Meet", "fireflies": "Fireflies", "gong": "Gong"}


def make_app(svc=None):
    from .platform.logs import RECENT

    svc = svc or Service(allow_user_header=demo_mode(), demo=demo_mode())
    docs = {} if svc.allow_user_header else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="Debrief API", version="4.0", **docs)
    app.add_middleware(Edge)
    failures = RateLimit(svc.s.clock, per_minute=30)          # refused sign-ins and webhooks, per address

    def address(request):
        return request.client.host if request.client else "unknown"

    def slow_down(request):
        if failures.left(address(request)) < 1:
            raise HTTPException(429, "Too many failed attempts.", headers={"Retry-After": "60"})

    def identity(request: Request, x_api_key: str = Header(None), x_user: str = Header(None)):
        slow_down(request)
        who = svc.keys.verify(x_api_key) if x_api_key else (x_user if svc.allow_user_header else None)
        if not who or who not in svc.roles.users:
            failures.take(address(request))
            raise HTTPException(401, "Send a valid X-API-Key.")
        wait = svc.limits.take(who)
        if wait:
            raise HTTPException(429, "Too many requests.", headers={"Retry-After": str(max(1, int(wait + 0.99)))})
        return who

    def guard(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Forbidden as e:
            raise HTTPException(403, str(e))
        except Conflict as e:
            raise HTTPException(409, str(e))
        except KeyError:
            raise HTTPException(404, "Not found.")
        except DeskError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))

    def version(if_match):
        if not if_match:
            return None
        raw = if_match.strip().replace("W/", "", 1).strip('"')
        if not raw.isdigit() or len(raw) > 12:
            raise HTTPException(400, "If-Match is the version number from GET /api/calls/{id}.")
        return int(raw)

    def read(who):
        guard(svc.roles.require, who, "read")

    @app.get("/api/health")
    def health():
        return {"ok": True, "jobs": svc.jobs.counts(), "crm": svc.s.setting("crm"), "schema": svc.s.schema_version()}

    @app.get("/api/ready")
    def ready():
        """Can this copy take work: the database accepts a write, and a worker has ticked in the last two minutes."""
        checks = {"database": False, "worker": False}
        try:
            with svc.s.tx():
                svc.s.set_setting("ready_probe", svc.s.clock())
            checks["database"] = True
            checks["worker"] = svc.s.clock() - (svc.s.setting("worker_seen_at") or 0) < 120
        except Exception:  # noqa: BLE001 - not ready, whatever the reason
            pass
        return JSONResponse({"ready": all(checks.values()), "checks": checks}, 200 if all(checks.values()) else 503)

    @app.post("/api/sources/{source}/events")
    async def events(source: str, request: Request):
        if source not in SRC or source == "gong":
            raise HTTPException(404, "Unknown source.")
        slow_down(request)
        body, headers = await request.body(), dict(request.headers)

        def take():
            try:
                r = svc.webhook(SRC[source], headers, body)
            except PermissionError:
                failures.take(address(request))
                raise HTTPException(401, "Rejected.")            # the reason is in the webhook log, not in the answer
            except ValueError as e:
                raise HTTPException(400, f"Rejected: {e}.")
            svc.jobs.run_due()
            return r
        return await run_in_threadpool(take)

    @app.post("/api/sources/gong/poll/{call_id}")
    def gong(call_id: str, who: str = Depends(identity)):
        guard(svc.roles.require, who, "errors.manage")
        r = svc.poll("Gong", call_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/calls")
    def calls(status: str = None, deal: str = None, q: str = None, limit: int = 25, offset: int = 0, who: str = Depends(identity)):
        return guard(svc.list_calls, who, status, deal, q, limit, offset)

    @app.get("/api/calls/{call_id}")
    def call(call_id: str, who: str = Depends(identity)):
        r = guard(svc.call_detail, who, call_id)
        return r

    @app.post("/api/calls/{call_id}/consent")
    def consent(call_id: str, who: str = Depends(identity)):
        r = guard(svc.confirm_consent, who, call_id)
        svc.jobs.run_due()
        return r

    @app.post("/api/calls/{call_id}/accept-clean")
    def accept_clean(call_id: str, who: str = Depends(identity), if_match: str = Header(None)):
        n = guard(svc.accept_clean, who, call_id, version(if_match))
        svc.jobs.run_due()
        return {"accepted": n, "version": svc.version(call_id)}

    @app.post("/api/calls/{call_id}/undo")
    def undo(call_id: str, who: str = Depends(identity), if_match: str = Header(None)):
        r = guard(svc.undo, who, call_id, version(if_match))
        svc.jobs.run_due()
        return dict(r, version=svc.version(call_id))

    @app.get("/api/deals/{deal}")
    def deal_view(deal: str, who: str = Depends(identity)):
        return guard(svc.deal, who, deal)

    @app.get("/api/deals/{deal}/brief")
    def deal_brief(deal: str, who: str = Depends(identity)):
        return guard(svc.brief, who, deal)

    @app.put("/api/deals/{deal}/call")
    def deal_call(deal: str, body: dict = Body(...), who: str = Depends(identity), if_match: str = Header(None)):
        return guard(svc.call_deal, who, deal, body.get("call"), body.get("note", ""), version(if_match))

    @app.put("/api/deals/{deal}/role")
    def deal_role(deal: str, body: dict = Body(...), who: str = Depends(identity), if_match: str = Header(None)):
        return guard(svc.set_role, who, deal, body.get("name"), body.get("role"), version(if_match))

    @app.post("/api/deals/{deal}/task")
    def deal_task(deal: str, body: dict = Body(...), who: str = Depends(identity), if_match: str = Header(None)):
        return guard(svc.plan_gap, who, deal, body.get("gap"), version(if_match))

    @app.put("/api/promises/{promise}")
    def promise(promise: str, body: dict = Body(...), who: str = Depends(identity), if_match: str = Header(None)):
        return guard(svc.mark_promise, who, promise, body.get("state"), version(if_match))

    @app.get("/api/forecast")
    def quarter(assume: str = "", who: str = Depends(identity)):
        return guard(svc.forecast, who, [a for a in assume[:1000].split(",") if a])

    @app.post("/api/items/{item_id}/{what}")
    def decide(item_id: str, what: str, body: dict = Body(None), who: str = Depends(identity), if_match: str = Header(None)):
        if what == "conflict":
            it = guard(svc.resolve_conflict, who, item_id, (body or {}).get("keep"), version(if_match))
        elif what in ("accept", "reject"):
            it = guard(svc.decide, who, item_id, what == "accept", version(if_match))
        else:
            raise HTTPException(404, "accept, reject or conflict")
        svc.jobs.run_due()
        return it

    @app.patch("/api/items/{item_id}")
    def edit(item_id: str, body: dict = Body(...), who: str = Depends(identity), if_match: str = Header(None)):
        return guard(svc.edit, who, item_id, body, version(if_match))

    @app.post("/api/calls/{call_id}/sync")
    def sync(call_id: str, who: str = Depends(identity), if_match: str = Header(None)):
        r = guard(svc.request_sync, who, call_id, version(if_match))
        svc.jobs.run_due()
        return r

    @app.get("/api/search")
    def search(q: str, speaker: str = None, deal: str = None, limit: int = 30, who: str = Depends(identity)):
        return guard(svc.search, who, q, speaker, deal, min(max(1, limit), 100))

    @app.get("/api/risks")
    def risks(who: str = Depends(identity)):
        return guard(svc.risks, who)

    @app.post("/api/risks/run")
    def run_risks(who: str = Depends(identity)):
        r = guard(svc.run_risk_watch, who)
        svc.jobs.run_due()
        return r

    @app.get("/api/settings/preview/manager-threshold")
    def preview(pct: int, who: str = Depends(identity)):
        read(who)
        return guard(svc.threshold_preview, pct, who)

    @app.put("/api/settings/{key}")
    def setting(key: str, body: dict = Body(...), who: str = Depends(identity)):
        return {"ok": True, **guard(svc.update_setting, who, key, body.get("value"))}

    @app.get("/api/errors")
    def errors(who: str = Depends(identity)):
        guard(svc.roles.require, who, "audit.read")
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, who: str = Depends(identity)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "retry or drop")
        return guard(svc.error_action, who, job_id, what)

    @app.get("/api/webhooks")
    def hooks(who: str = Depends(identity)):
        guard(svc.roles.require, who, "webhooks.manage")
        return svc.subscriptions()

    @app.post("/api/webhooks", status_code=201)
    def subscribe(body: dict = Body(...), who: str = Depends(identity)):
        return guard(svc.subscribe, who, body.get("url", ""), body.get("events", []))

    @app.delete("/api/webhooks/{sub_id}", status_code=204)
    def unsubscribe(sub_id: int, who: str = Depends(identity)):
        guard(svc.unsubscribe, who, sub_id)

    @app.post("/api/keys", status_code=201)
    def new_key(body: dict = Body(...), who: str = Depends(identity)):
        return guard(svc.create_key, who, body.get("user"), body.get("label", ""))

    @app.delete("/api/keys/{key_id}", status_code=204)
    def revoke_key(key_id: int, who: str = Depends(identity)):
        guard(svc.revoke_key, who, key_id)

    @app.get("/api/export/{what}.csv")
    def export(what: str, who: str = Depends(identity)):
        return PlainTextResponse(guard(svc.export_csv, who, what), media_type="text/csv",
                                 headers={"Content-Disposition": f'attachment; filename="{what}.csv"'})

    @app.get("/api/audit")
    def audit(who: str = Depends(identity)):
        guard(svc.roles.require, who, "audit.read")
        return {"verify": svc.audit.verify(), "entries": svc.audit.entries()}

    @app.get("/api/logs")
    def logs(who: str = Depends(identity)):
        guard(svc.roles.require, who, "errors.manage")
        return list(RECENT)[-200:]

    app.state.service = svc
    return app


def demo_mode():
    """Header sign-in, demo secrets and the API docs exist only when someone asks for them."""
    return os.environ.get("DEBRIEF_DEMO") == "1" and os.environ.get("AUTH") != "keys"


def _service():
    import sys

    from .platform import logs
    from .platform.store import Store

    logs.setup(stream=sys.stdout)
    return make_app(Service(Store(os.environ.get("DEBRIEF_DB", "var/debrief.db")), allow_user_header=demo_mode(), demo=demo_mode()))


app = _service() if FastAPI and os.environ.get("DEBRIEF_SERVICE") == "1" else None
