"""Debrief's API (FastAPI). Start it with DEBRIEF_SERVICE=1 uvicorn debrief.api:app

Callers send X-API-Key (a key made by the RevOps admin, acting as one user); with AUTH=keys unset, the
demo also accepts X-User. Every caller has a rate limit (429 with Retry-After). Changes to a call's
review take If-Match with the version from GET /api/calls/{id}; a stale version answers 409.

    POST /api/sources/{zoom|meet|fireflies}/events   signed webhooks (Zoom URL validation included)
    POST /api/sources/gong/poll/{call}               Gong is polled, not pushed
    GET  /api/calls?status=&deal=&q=&limit=&offset=  calls, filtered and paged
    GET  /api/calls/{id}                             the call, its transcript, proposals and version
    POST /api/calls/{id}/consent | accept-clean | sync
    POST /api/items/{id}/accept|reject, PATCH /api/items/{id}, POST /api/items/{id}/conflict
    GET  /api/search?q=&speaker=&deal=               what was said, across every call
    GET  /api/risks, POST /api/risks/run             the deal risk watch
    GET  /api/settings/preview/manager-threshold?pct= what-if before changing the threshold
    PUT  /api/settings/{key}, GET /api/errors, POST /api/errors/{job}/retry|drop
    GET|POST /api/webhooks, DELETE /api/webhooks/{id}, POST /api/keys, DELETE /api/keys/{id}
    GET  /api/export/{calls|proposals|risks|audit}.csv, GET /api/audit, GET /api/logs, GET /api/health
"""
import os

try:
    from fastapi import Body, Depends, FastAPI, Header, HTTPException, Request
    from fastapi.responses import PlainTextResponse
except ImportError:
    FastAPI = None

from .desk import DeskError
from .platform.auth import Forbidden
from .platform.store import Conflict
from .service import Service

SRC = {"zoom": "Zoom", "meet": "Google Meet", "fireflies": "Fireflies", "gong": "Gong"}


def make_app(svc=None):
    from .platform.logs import RECENT

    svc = svc or Service(allow_user_header=os.environ.get("AUTH") != "keys")
    app = FastAPI(title="Debrief API", version="3.0")

    def identity(x_api_key: str = Header(None), x_user: str = Header(None)):
        who = svc.keys.verify(x_api_key) if x_api_key else (x_user if svc.allow_user_header else None)
        if not who or who not in svc.roles.users:
            raise HTTPException(401, "Send X-API-Key (or X-User in demo mode).")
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
        return int(if_match.strip('"W/')) if if_match else None

    def read(who):
        guard(svc.roles.require, who, "read")

    @app.get("/api/health")
    def health():
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "crm": svc.s.setting("crm"), "schema": svc.s.schema_version()}

    @app.post("/api/sources/{source}/events")
    async def events(source: str, request: Request):
        if source not in SRC or source == "gong":
            raise HTTPException(404, "Unknown source.")
        try:
            r = svc.webhook(SRC[source], dict(request.headers), await request.body())
        except PermissionError as e:
            raise HTTPException(401, f"Rejected: {e}.")
        svc.jobs.run_due()
        return r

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
    def sync(call_id: str, who: str = Depends(identity)):
        r = guard(svc.request_sync, who, call_id)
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
        return guard(svc.threshold_preview, pct)

    @app.put("/api/settings/{key}")
    def setting(key: str, body: dict = Body(...), who: str = Depends(identity)):
        return {"ok": True, **guard(svc.update_setting, who, key, body.get("value"))}

    @app.get("/api/errors")
    def errors(who: str = Depends(identity)):
        read(who)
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
        read(who)
        return {"verify": svc.audit.verify(), "entries": svc.audit.entries()}

    @app.get("/api/logs")
    def logs(who: str = Depends(identity)):
        guard(svc.roles.require, who, "errors.manage")
        return list(RECENT)[-200:]

    app.state.service = svc
    return app


def _service():
    import sys

    from .platform import logs
    from .platform.store import Store

    logs.setup(stream=sys.stdout)
    return make_app(Service(Store(os.environ.get("DEBRIEF_DB", "var/debrief.db")), allow_user_header=os.environ.get("AUTH") != "keys"))


app = _service() if FastAPI and os.environ.get("DEBRIEF_SERVICE") == "1" else None
