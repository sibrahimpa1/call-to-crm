"""Debrief's API (FastAPI). Start it with DEBRIEF_SERVICE=1 uvicorn debrief.api:app

    POST /api/sources/{zoom|meet|fireflies}/events   signed webhooks (Zoom URL validation included)
    POST /api/sources/gong/poll/{call}               Gong is polled, not pushed
    GET  /api/calls, POST /api/calls/{id}/consent    calls, and releasing a call held for consent
    POST /api/items/{id}/accept|reject, POST /api/calls/{id}/sync
    GET  /api/errors, POST /api/errors/{job}/retry|drop, PUT /api/settings/{key}, GET /api/audit
"""
import os

try:
    from fastapi import Body, FastAPI, Header, HTTPException, Request
except ImportError:
    FastAPI = None

from .desk import DeskError
from .platform.auth import Forbidden
from .service import Service

SRC = {"zoom": "Zoom", "meet": "Google Meet", "fireflies": "Fireflies", "gong": "Gong"}


def make_app(svc=None):
    from .platform.logs import RECENT

    svc = svc or Service()
    app = FastAPI(title="Debrief API", version="2.0")

    def guard(fn, *a):
        try:
            return fn(*a)
        except Forbidden as e:
            raise HTTPException(403, str(e))
        except KeyError:
            raise HTTPException(404, "Not found.")
        except (ValueError, DeskError) as e:
            raise HTTPException(409, str(e))

    def read(who):
        guard(svc.roles.require, who, "read")

    @app.get("/api/health")
    def health():
        return {"ok": True, "jobs": svc.jobs.counts(), "audit": svc.audit.verify(), "crm": svc.s.setting("crm")}

    @app.post("/api/sources/{source}/events")
    async def events(source: str, request: Request):
        if source not in SRC or source == "gong":
            raise HTTPException(404, "Unknown source.")
        try:
            r = svc.webhook(SRC[source], dict(request.headers), await request.body())
        except PermissionError:
            raise HTTPException(401, "Bad signature.")
        svc.jobs.run_due()
        return r

    @app.post("/api/sources/gong/poll/{call_id}")
    def gong(call_id: str, x_user: str = Header(...)):
        guard(svc.roles.require, x_user, "errors.manage")
        r = svc.poll("Gong", call_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/calls")
    def calls(x_user: str = Header(...)):
        read(x_user)
        return svc.snapshot()["calls"]

    @app.post("/api/calls/{call_id}/consent")
    def consent(call_id: str, x_user: str = Header(...)):
        r = guard(svc.confirm_consent, x_user, call_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/calls/{call_id}/items")
    def items(call_id: str, x_user: str = Header(...)):
        read(x_user)
        return guard(lambda: svc.desk.calls[call_id]["items"])

    @app.post("/api/items/{item_id}/{what}")
    def decide(item_id: str, what: str, x_user: str = Header(...)):
        if what not in ("accept", "reject"):
            raise HTTPException(404, "accept or reject")
        return guard(svc.decide, x_user, item_id, what == "accept")

    @app.post("/api/calls/{call_id}/sync")
    def sync(call_id: str, x_user: str = Header(...)):
        r = guard(svc.request_sync, x_user, call_id)
        svc.jobs.run_due()
        return r

    @app.get("/api/errors")
    def errors(x_user: str = Header(...)):
        read(x_user)
        return svc.jobs.list("dead")

    @app.post("/api/errors/{job_id}/{what}")
    def error_action(job_id: int, what: str, x_user: str = Header(...)):
        if what not in ("retry", "drop"):
            raise HTTPException(404, "retry or drop")
        return guard(svc.error_action, x_user, job_id, what)

    @app.put("/api/settings/{key}")
    def setting(key: str, body: dict = Body(...), x_user: str = Header(...)):
        guard(svc.update_setting, x_user, key, body["value"])
        return {"ok": True}

    @app.get("/api/audit")
    def audit(x_user: str = Header(...)):
        read(x_user)
        return {"verify": svc.audit.verify(), "entries": svc.audit.entries()}

    @app.get("/api/logs")
    def logs(x_user: str = Header(...)):
        guard(svc.roles.require, x_user, "errors.manage")
        return list(RECENT)[-200:]

    app.state.service = svc
    return app


def _service():
    import sys

    from .platform import logs
    from .platform.store import Store

    logs.setup(stream=sys.stdout)
    return make_app(Service(Store(os.environ.get("DEBRIEF_DB", "var/debrief.db"))))


app = _service() if FastAPI and os.environ.get("DEBRIEF_SERVICE") == "1" else None
