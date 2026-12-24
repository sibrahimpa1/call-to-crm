"""The browser re-checks edited proposals with web/rules.js. Same cases, same answers as rules.py."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from debrief import brief, deals, past, risk, rules, search
from debrief import transcript as T
from debrief.data import CALLS, CONTACTS, DEALS, RULES, STAGES, TEAM
from debrief.desk import RECORDED

HERE = Path(__file__).parent


def cases():
    out = []
    for c in CALLS:
        if c.get("failed"):
            continue
        lines, _ = T.redact_call(c)
        call = {"at": c["at"], "lines": lines, "speakers": c["speakers"]}
        deal = DEALS[c["deal"]]
        said = sorted(T.money_said(lines))
        for line in (0, len(lines) - 1, None):
            for v in said + [12345, 99000, None]:
                out.append({"kind": "crm", "field": "amount", "value": v, "line": line, "call": call, "deal": deal})
            for s in STAGES + ["Won-ish"]:
                out.append({"kind": "crm", "field": "stage", "value": s, "line": line, "call": call, "deal": deal})
            for d in ("2026-01-01", c["at"][:10], "2027-06-30", None):
                out.append({"kind": "crm", "field": "close_date", "value": d, "line": line, "call": call, "deal": deal})
            for n in ("Greg Moss", "Dr. Hale", "Nobody Here"):
                out.append({"kind": "crm", "field": "decision_maker", "value": n, "line": line, "call": call, "deal": deal})
        em = RECORDED[c["id"]]["email"]
        for body in (em["body"], em["body"] + "\nWe can also offer a 10% discount.", em["body"] + " Price: $1,234.", "Short note.", "See https://evil.example/pay now"):
            for to in (em["to"], em["to"] + ["c-ivy"]):
                out.append({"kind": "email", "email": {"to": to, "subject": em["subject"], "body": body}, "call": call, "deal": deal})
        for s in STAGES:                                # a closed deal can't be moved by a call
            out.append({"kind": "crm", "field": "stage", "value": s, "line": 0, "call": call, "deal": dict(deal, stage="Closed Won")})
    base = {"at": "2026-11-24T14:00", "speakers": {"maya": "Maya Chen", "c-elena": "Elena Brooks"}}
    for who, text in [(w, t) for w in ("maya", "c-elena") for t in ("Yes, let’s do it.", "We haven't signed it.", "Go ahead? Not yet.", "If it holds, we agree.", "Fine. Go ahead.", "$1.2M or $30 kids or $2 million")]:
        call = dict(base, lines=[{"t": 1, "who": who, "text": "Thanks for today everyone. " + text}])
        out.append({"kind": "crm", "field": "stage", "value": "Closed Won", "line": 0, "call": call, "deal": dict(DEALS["D-202"], stage="Negotiation")})
        out += [{"kind": "crm", "field": "amount", "value": v, "line": 0, "call": call, "deal": DEALS["D-202"]} for v in (1200000, 30, 30000, 2000000)]
    return out


QUERIES = ["competitor", "price", "security", '"sign before"', "budget", "who decides", "Corvid", "next year", "export", "the", "$48,000",
           "timeline", "integration NetSuite", '"fourteen-clinic quote"', "decision", "send", "promised sample"]


def search_cases():
    from debrief.desk import Desk
    d = Desk()
    entries = [{"call": {k: e["call"][k] for k in ("id", "deal", "title", "at", "speakers")} | {"failed": e["call"].get("failed")},
                "lines": e.get("lines", []), "items": [{"id": i["id"], "line": i.get("line")} for i in e["items"]]} for e in d.calls.values()]
    return [{"kind": "search", "entries": entries, "q": q, "who": who, "deal": deal}
            for q in QUERIES for who in (None, "customer", "team") for deal in (None, "D-204")]


def risk_cases():
    from debrief.desk import Desk
    states = [Desk()]
    d = Desk()                                   # reviews under way: rejections, a synced call, an edited amount
    for cid, pick in (("C-101", lambda i: i.get("field") == "competitor"), ("C-102", lambda i: i.get("field") == "close_date"),
                      ("C-104", lambda i: i.get("field") == "decision_maker" or i["kind"] == "risk")):
        for it in d.calls[cid]["items"]:
            if pick(it):
                d.decide(it["id"], "maya", False)
    d.accept_clean("C-105", "maya")
    d.sync("C-105", "maya")
    am = next(i for i in d.calls["C-104"]["items"] if i.get("field") == "amount")
    d.edit(am["id"], "maya", to=13500)
    states.append(d)
    d = Desk()
    d.crm.deals["D-201"]["stage"] = "Closed Lost"
    states.append(d)
    out = []
    for desk in states:
        for day in ("2026-11-27", "2026-11-30", "2026-12-09"):
            for dl in DEALS:
                ents = [{"call": e["call"], "lines": e.get("lines", []), "items": e["items"], "status": e["status"], "stats": e.get("stats")}
                        for e in desk.calls.values() if e["call"]["deal"] == dl]
                out.append({"kind": "risk", "dealId": dl, "deal": desk.crm.get(dl), "entries": ents, "today": day})
    return out


def deal_cases():
    from debrief.desk import Desk
    base = {d: {"rep": past.REP_CALLS[d], "marks": past.MARKS} for d in DEALS}
    touched = {d: dict(s, marks={"C-092-p2": {"state": "kept", "by": "maya", "at": "2026-11-27"}, "C-094-p1": {"state": "kept", "by": "lin", "at": "2026-11-27"}},
                       roles={"Sam Okafor": "sponsor", "Dr. Hale": "evaluator"}, tasks={"not_met:Greg Moss": "T-9"},
                       manager={"call": "best", "note": "n", "by": "tom", "at": "2026-11-27"} if d == "D-202" else None) for d, s in base.items()}
    d = Desk()                                   # reviews under way: a rejected price, a moved date, a rejected task
    for cid, field in (("C-104", "amount"), ("C-102", "close_date")):
        d.decide(next(i["id"] for i in d.calls[cid]["items"] if i.get("field") == field), "maya", False)
    acts = [i for i in d.calls["C-101"]["items"] if i["kind"] == "action"]
    d.decide(acts[0]["id"], "maya", False)
    d.edit(acts[-1]["id"], "maya", due="2026-12-01")
    d.crm.deals["D-203"]["competitor"] = "SFTP"
    d.resolve_conflict(next(i["id"] for i in d.calls["C-102"]["items"] if i.get("field") == "amount"), "maya", "crm")
    closed = Desk()
    closed.crm.deals["D-205"]["stage"], closed.crm.deals["D-204"]["stage"] = "Closed Won", "Closed Lost"
    out = []
    for desk, states in ((Desk(), base), (d, touched), (closed, base)):
        ents = [{"call": e["call"], "lines": e.get("lines", []), "items": e["items"], "read": e.get("read")} for e in desk.entries()]
        for day in ("2026-11-12", "2026-11-27", "2027-01-05"):
            for dl in DEALS:
                out.append({"kind": "deal", "dealId": dl, "deal": desk.crm.get(dl), "entries": [e for e in ents if e["call"]["deal"] == dl], "state": states[dl], "today": day})
                out.append(dict(out[-1], kind="brief"))
                out += [{"kind": "task", "gap": g, "company": DEALS[dl]["company"]} for g in deals.view(dl, desk.crm.get(dl), desk.entries(dl), states[dl], day)["gaps"]]
            for assume in ([], ["D-204:yes", "D-204:promises", "D-204:rival"], [f"D-202:{c}" for c in deals.CHECKS]):
                out.append({"kind": "forecast", "deals": desk.crm.deals, "entries": ents, "states": states, "today": day, "quarter": past.QUARTER, "assume": assume})
    return out


def python_result(c):
    if c["kind"] == "deal":
        return deals.view(c["dealId"], c["deal"], c["entries"], c["state"], c["today"])
    if c["kind"] == "brief":
        b = brief.brief(c["dealId"], c["deal"], c["entries"], c["state"], c["today"])
        return dict(b, plain=brief.text(b, c["today"]))
    if c["kind"] == "forecast":
        return deals.forecast(c["deals"], c["entries"], c["states"], c["today"], c["quarter"], c["assume"])
    if c["kind"] == "task":
        return deals.gap_task(c["gap"], c["company"])
    if c["kind"] == "risk":
        return risk.assess(c["dealId"], c["deal"], c["entries"], c["today"])
    if c["kind"] == "search":
        return search.search(c["entries"], c["q"], who=c["who"], deal=c["deal"])
    call = dict(c["call"], id="X", deal="D")
    if c["kind"] == "crm":
        ev = c["call"]["lines"][c["line"]]["text"] if c["line"] is not None else "words that are not in this call at all"
        r = rules.check_crm({"field": c["field"], "value": c["value"], "evidence": ev}, call, call["lines"], dict(c["deal"], history=[]))
        return {"problems": r["problems"], "needs": r["needs"]}
    return {"problems": rules.check_email(c["email"], call, call["lines"], c["deal"])["problems"]}


def test_browser_rules_match_python():
    if not shutil.which("node"):
        pytest.skip("needs node")
    cs = cases() + search_cases() + risk_cases() + deal_cases()
    D = {"team": TEAM, "contacts": CONTACTS, "stages": STAGES, "rules": RULES, "gated": rules.GATED}
    with tempfile.TemporaryDirectory() as tmp:
        cin, cout = Path(tmp) / "c.json", Path(tmp) / "o.json"
        cin.write_text(json.dumps({"D": D, "cases": cs}))
        run = subprocess.run(["node", str(HERE / "parity.js"), str(cin), str(cout)], capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        got = json.loads(cout.read_text())
    assert len(got) == len(cs) > 250
    for c, js in zip(cs, got):
        want = python_result(c)
        if c["kind"] in ("search", "risk", "deal", "brief", "forecast", "task"):
            assert js == want, (c.get("q") or c.get("dealId"), c.get("today"), js, want)
            continue
        assert js["problems"] == want["problems"], (c.get("field") or "email", c.get("value"), js, want)
        if "needs" in want:
            assert js["needs"] == want["needs"]
