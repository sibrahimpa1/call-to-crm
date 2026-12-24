"""Builds site/index.html. Every proposal, check and the synced call in the page come from
the same Python desk the tests run; web/rules.js re-checks edits in the browser and is
kept identical to rules.py, and web/deals.js to deals.py, by tests/test_parity.py."""
import base64
import hashlib
import json
import re
from pathlib import Path

from . import evals, past, risk
from .data import CONTACTS, DEALS, RULES, STAGES, TEAM, TODAY
from .desk import RECORDED, Desk
from .rules import GATED

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
SCRIPTS = ("rules.js", "deals.js", "brief.js", "core.js", "icons.js", "home.js", "player.js", "calls.js", "pipeline.js", "prep.js", "settings.js", "app.js")


def seeded():
    d = Desk()
    d.accept_clean("C-105", "maya")
    d.sync("C-105", "maya", at="2026-11-20T15:40")
    return d


def payload():
    d = seeded()
    calls = []
    for cid, e in d.calls.items():
        c = e["call"]
        calls.append({"id": cid, "deal": c["deal"], "title": c["title"], "at": c["at"], "duration": c["duration"], "source": c["source"],
                      "speakers": c["speakers"], "failed": c.get("failed"), "lines": e.get("lines", []), "redacted": e["redacted"],
                      "stats": e.get("stats"), "items": e["items"], "status": e["status"], "synced": e["synced"], "rev": e["rev"], "read": e.get("read"),
                      "summary": RECORDED.get(cid, {}).get("summary")})
    earlier = [{**{k: e["call"][k] for k in ("id", "deal", "title", "at", "duration", "source", "speakers", "summary")}, "past": True, "lines": e["lines"],
                "redacted": e["redacted"], "stats": e["stats"], "items": [], "status": "synced", "read": e["read"]} for e in d.past.values()]
    states = {dl: {"rep": past.REP_CALLS[dl], "manager": None, "roles": {}, "tasks": {},
                   "marks": {k: v for k, v in past.MARKS.items() if d.calls[k.rsplit("-", 1)[0]]["call"]["deal"] == dl}} for dl in DEALS}
    return {"past": earlier, "states": states, "quarter": past.QUARTER, "today": TODAY, "team": TEAM, "contacts": CONTACTS, "deals": DEALS, "crm": d.crm.deals, "stages": STAGES, "rules": RULES,
            "gated": GATED, "calls": calls, "tasks": d.tasks.tasks, "drafts": d.mail.drafts, "notes": d.crm.notes, "log": d.log,
            "evals": evals.run(), "svc": svc_payload(),
            "risk": sorted([risk.assess(dl, d.crm.get(dl), [e for e in d.calls.values() if e["call"]["deal"] == dl], TODAY) for dl in DEALS],
                           key=lambda r: -r["score"]), "risk_weights": risk.WEIGHTS}


def svc_payload():
    """The service after the demo week (fake clock: the same page on every build)."""
    from . import crms
    from . import sources as SRC
    from .data import CALLS
    from .platform.logs import RECENT
    from .service import demo_run

    RECENT.clear()
    svc = demo_run()
    snap = svc.snapshot()
    snap["logs"] = [{k: v for k, v in line.items() if k != "ts"} for line in list(RECENT)[-80:]]
    c = next(x for x in CALLS if x["id"] == "C-105")
    short = dict(c, lines=c["lines"][:3])
    snap["formats"] = {src: SRC.render(short, src) for src in SRC.SOURCES}
    snap["parsed"] = SRC.match_speakers(SRC.parse("Gong", SRC.render(short, "Gong")), DEALS["D-205"]["contacts"])[0]
    sync = svc.s.get("syncs", "C-105")
    e = svc.desk.calls["C-105"]
    acc = [i for i in e["items"] if i["state"] == "accepted"]
    fields = {i["field"]: i["to"] for i in acc if i["kind"] == "crm"}
    tasks = [{"text": i["text"], "owner": i["owner"], "due": i["due"]} for i in acc if i["kind"] == "action" and i.get("owner")]
    snap["crm_requests"] = {k: crms.requests(k, "D-205", fields, "Call note from the Lumen Dental order form walkthrough.", tasks, "C-105-r1") for k in crms.CRMS}
    snap["crm_maps"] = crms.CRMS
    snap["sync_fields"] = fields
    snap["c105_steps"] = sync["steps"]
    return snap


def build(out=ROOT / "site" / "index.html"):
    html = (WEB / "index.html").read_text()
    data = payload()
    data["build"] = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]     # work kept in a tab belongs to one build
    data = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    js = "\n".join((WEB / f).read_text() for f in SCRIPTS)
    assert "</script" not in js.lower()
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    csp = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'sha256-" + digest
           + "'; style-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; form-action 'none'\">")
    font = base64.b64encode((WEB / "fonts" / "plus-jakarta-sans-latin-wght-normal.woff2").read_bytes()).decode()
    css = (WEB / "style.css").read_text().replace("fonts/plus-jakarta-sans-latin-wght-normal.woff2", "data:font/woff2;base64," + font)
    for key, val in (("<!--CSP-->", csp), ("/*CSS*/", css), ("/*JS*/", js), ("/*DATA*/", data)):
        html = html.replace(key, val)
    assert not re.search(r"<script[^>]+src=|<link[^>]+href=\"http", html), "the demo page must be self-contained"
    Path(out).parent.mkdir(exist_ok=True)
    Path(out).write_text(html)
    try:
        return str(Path(out).resolve().relative_to(ROOT))
    except ValueError:
        return str(out)
