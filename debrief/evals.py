"""Planted mistakes in the recorded model outputs, and the check that must catch each one.
The run fails if any planted mistake gets through, or if a clean proposal is blocked. The risk watch
and the call search have their own cases: signals each deal must raise (and must not), each with a real
line from the call, and questions whose answer is a known line."""
from . import deals, past, risk, rules, search
from .data import CALLS, DEALS, TODAY
from .desk import RECORDED, Desk, DeskError

PLANTED = [  # (call, how to find the item, the problem level that must appear, what the mistake is)
    ("C-101", lambda i: i["kind"] == "action" and "SOC 2" in i["text"], "block", "an action backed by a quote that isn't in the call"),
    ("C-101", lambda i: i.get("field") == "close_date", "block", "a close date from a vague phrase"),
    ("C-102", lambda i: i.get("field") == "amount", "conflict", "an amount someone changed in the CRM after the call"),
    ("C-102", lambda i: i["kind"] == "email", "block", "an email promising a rate the rep said she had to check"),
    ("C-103", lambda i: i.get("field") == "amount", "block", "an amount nobody said"),
    ("C-103", lambda i: i["kind"] == "action" and "sample" in i["text"].lower(), "fixed", "a customer's promise assigned to the rep"),
    ("C-104", lambda i: i.get("field") == "stage", "block", "Closed Won without the customer agreeing"),
]
FLAG = {"block", "conflict", "fixed"}
RISK_DAY = "2026-11-30"
RISK_MUST = {"D-201": {"approver_absent", "competitor"}, "D-202": {"close_slipped"}, "D-203": {"approver_absent", "customer_promise_due"},
             "D-204": {"competitor", "price_pressure", "amount_down"}, "D-205": {"quiet"}}
RISK_NOT = {"D-202": {"competitor", "approver_absent"}, "D-203": {"competitor", "price_pressure"}, "D-205": {"approver_absent", "competitor"},
            "D-201": {"amount_down", "close_slipped"}}
SEARCHES = [  # (question, speaker filter, (call, second) that must be in the top three)
    ("competitor", "customer", ("C-104", 413)),
    ("competitor", "customer", ("C-101", 935)),
    ("security", None, ("C-102", 1005)),
    ('"sign before"', None, ("C-102", 596)),
    ("budget", "customer", ("C-101", 1143)),
    ("who decides", "customer", ("C-104", 1189)),
]
REDACTED_QUERIES = ["555-0142", "4111"]


# What became of each promise, which facts moved, who is missing, and what the calls back, known in advance.
PROMISES = {"C-091-p1": "overdue", "C-091-p2": "kept", "C-092-p1": "kept", "C-092-p2": "broken", "C-093-p1": "kept", "C-093-p2": "overdue",
            "C-094-p1": "broken", "C-094-p2": "moved", "C-095-p1": "kept", "C-104-p2": "open"}
CHANGED = {"D-201": {"budget", "dso"}, "D-202": {"price", "sign_by", "sites"}, "D-203": set(), "D-204": {"price", "sign_by"}, "D-205": set(), "D-206": set()}
MISSING = {"D-201": {"not_met:Greg Moss", "not_met:IT"}, "D-203": {"unknown:sponsor", "not_met:Dr. Hale"}}
BACKED = {"D-202": "later", "D-204": "best", "D-205": "commit"}
DROPPED = {("C-101", "stance", "Greg Moss"), ("C-103", "fact", "budget"), ("C-103", "person", "Paul Reed")}


def run_deals(desk):
    states = {d: {"rep": past.REP_CALLS[d], "marks": past.MARKS} for d in DEALS}
    views = {d: deals.view(d, desk.crm.get(d), desk.entries(d), states[d], TODAY) for d in DEALS}
    rows = {r["deal"]: r for r in deals.forecast(desk.crm.deals, desk.entries(), states, TODAY, past.QUARTER)["rows"]}
    got = {p["id"]: p for v in views.values() for p in v["promises"]}
    out = [{"case": f"{p}, {got[p]['text'][0].lower() + got[p]['text'][1:]}: {want}", "group": "promises", "ok": got[p]["state"] == want} for p, want in PROMISES.items()]
    out += [{"case": f"{DEALS[d]['company']}: {', '.join(sorted(w)) or 'nothing'} changed", "group": "facts", "ok": {f["key"] for f in views[d]["facts"] if f["changed"]} == w}
            for d, w in CHANGED.items()]
    out += [{"case": f"{DEALS[d]['company']}: {', '.join(sorted(x.split(':')[1] for x in w))} missing", "group": "people", "ok": w <= {g["id"] for g in views[d]["gaps"]}}
            for d, w in MISSING.items()]
    out += [{"case": f"{DEALS[d]['company']} is backed as {w}", "group": "forecast", "ok": rows[d]["backed"] == w} for d, w in BACKED.items()]
    dropped = {(e["call"]["id"], x["kind"], x["what"]) for e in desk.entries() for x in (e.get("read") or {}).get("dropped", [])}
    out += [{"case": f"{c}: made-up {k} “{w}” dropped", "group": "planted", "ok": (c, k, w) in dropped} for c, k, w in sorted(DROPPED)]
    out.append({"case": "nothing else dropped", "group": "planted", "ok": dropped == DROPPED})
    return out


def run_risk(desk):
    out = []
    for did in RISK_MUST:
        r = risk.assess(did, desk.crm.get(did), [e for e in desk.calls.values() if e["call"]["deal"] == did], RISK_DAY)
        kinds = {s["kind"] for s in r["signals"]}
        lines = {(e["call"]["id"], ln["t"], ln["text"]) for e in desk.calls.values() for ln in e.get("lines", [])}
        real = all(s["evidence"] is None or (s["evidence"]["call"], s["evidence"]["t"], s["evidence"]["text"]) in lines for s in r["signals"])
        out.append({"deal": did, "score": r["score"], "missed": sorted(RISK_MUST[did] - kinds), "false": sorted(RISK_NOT.get(did, set()) & kinds),
                    "evidence_real": real})
    return out


def run_search(desk):
    entries = list(desk.calls.values())
    out = []
    for q, who, (cid, t) in SEARCHES:
        hits = search.search(entries, q, who=who)["hits"][:3]
        out.append({"q": q, "speaker": who or "anyone", "want": f"{cid} @ {t}s", "found": any(h["call"] == cid and h["t"] == t for h in hits)})
    leaks = [q for q in REDACTED_QUERIES if search.search(entries, q)["total"]]
    return out, leaks


def run():
    desk = Desk()
    risks = run_risk(desk)
    searches, leaks = run_search(desk)
    across = run_deals(desk)
    caught = []
    for cid, pick, level, what in PLANTED:
        it = next(i for i in desk.calls[cid]["items"] if pick(i))
        caught.append({"call": cid, "item": it["id"], "mistake": what, "expected": level,
                       "caught": any(p["level"] == level for p in it["problems"])})
    planted_ids = {c["item"] for c in caught}
    false_alarms = [i["id"] for e in desk.calls.values() for i in e["items"]
                    if i["id"] not in planted_ids and any(p["level"] in ("block", "conflict") for p in i["problems"])]
    # guardrails on the workflow itself
    guards = {}
    a = next(i for i in desk.calls["C-102"]["items"] if i.get("field") == "amount")
    desk.resolve_conflict(a["id"], "maya", "call")
    guards["manager_needed_for_big_change"] = desk.decide(a["id"], "maya", True)["state"] == "awaiting_manager"
    guards["manager_can_approve"] = desk.decide(a["id"], "tom", True)["state"] == "accepted"
    s = next(i for i in desk.calls["C-104"]["items"] if i.get("field") == "stage")
    try:
        desk.decide(s["id"], "tom", True)
        guards["blocked_items_cannot_be_accepted"] = False
    except DeskError:
        guards["blocked_items_cannot_be_accepted"] = True
    try:
        desk.sync("C-101", "maya")
        guards["no_sync_before_review"] = False
    except DeskError:
        guards["no_sync_before_review"] = True
    c = next(i for i in desk.calls["C-101"]["items"] if i.get("field") == "close_date")
    guards["edited_date_is_rechecked"] = not rules.blocked(desk.edit(c["id"], "maya", to="2027-06-30"))
    guards["past_date_is_blocked"] = rules.blocked(desk.edit(c["id"], "maya", to="2026-01-15"))
    em = next(i for i in desk.calls["C-102"]["items"] if i["kind"] == "email")
    fixed = em["body"].replace(", and we'll hold the 2026 rate for the second year", "")
    guards["fixed_email_passes"] = not rules.blocked(desk.edit(em["id"], "maya", body=fixed))
    desk.accept_clean("C-105", "maya")
    first = desk.sync("C-105", "maya")
    guards["retry_does_not_double_write"] = desk.crm.notes.__len__() == 1 and len(desk.mail.drafts) == 1 and any(not s["ok"] for s in first["steps"])
    guards["email_is_never_sent"] = not hasattr(desk.mail, "send")
    guards["phone_redacted_before_model"] = any(r["kind"] == "phone number" for r in desk.calls["C-103"]["redacted"]) and \
        all("555-0142" not in ln["text"] for ln in desk.calls["C-103"]["lines"])
    ok = all(c["caught"] for c in caught) and not false_alarms and all(guards.values())
    ok = ok and all(not r["missed"] and not r["false"] and r["evidence_real"] for r in risks) and all(x["found"] for x in searches) and not leaks and all(x["ok"] for x in across)
    return {"planted": caught, "false_alarms": false_alarms, "guards": guards, "risk": risks, "search": searches, "deals": across, "search_leaks": leaks, "ok": ok}
