"""What to bring to the next call on a deal, in the order to raise it.

Everything here was already said or promised: a question we put off, a promise of ours that is late, one of
theirs, a price or date the CRM has wrong, a rival, someone who should be in the room. Each point carries
the line it came from. web/brief.js is the browser's copy; tests/test_parity.py holds the two together."""
from __future__ import annotations

import re

from . import deals
from .data import CONTACTS, TEAM
from .risk import COMPETITOR_SAID
from .rules import HEDGE, says_yes

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
SECTIONS = (("answer", "Answer first"), ("owe", "Deliver"), ("chase", "Ask them for"), ("confirm", "Confirm"), ("rival", "Be ready for"), ("meet", "Get in the room"), ("close", "Ask for the decision"))


def day(iso, today):
    y, m, d = iso[:10].split("-")
    return f"{MONTHS[int(m) - 1]} {int(d)}" + ("" if y == today[:4] else f", {y}")


def _first(who):
    return (TEAM.get(who) or CONTACTS.get(who) or {"name": who})["name"].split()[0]


def put_off(entry):
    """Questions from the customer that our next words didn't answer: "I'll need to check that"."""
    lines, out = entry["lines"], []
    for i, ln in enumerate(lines):
        asked = [s.strip() for s in re.findall(r"[^.!?]+[.!?]?", ln["text"]) if s.endswith("?")]
        if ln["who"] in TEAM or not asked:
            continue
        reply = next((x["text"] for x in lines[i + 1:] if x["who"] in TEAM), None)
        if reply is None or HEDGE.search(reply.replace("’", "'")):
            out.append({"line": i, "who": ln["who"], "text": asked[-1]})
    return out


def brief(deal_id, deal, entries, state, today):
    v, used = deals.view(deal_id, deal, entries, state, today), deals.usable(entries)
    points = []
    out = {"deal": deal_id, "company": deal["company"], "last": None, "with": [], "points": points}
    if used:
        c = used[-1]["call"]
        out["last"] = {"call": c["id"], "title": c["title"], "at": c["at"], "days": deals._days(c["at"], today)}
        out["with"] = [n for w, n in c["speakers"].items() if w not in TEAM]
    if deal["stage"] in deals.CLOSED or not used:
        return out

    def add(kind, text, note="", evidence=None):
        points.append({"kind": kind, "text": text, "note": note, "evidence": evidence})

    last = used[-1]
    for q in put_off(last):
        add("answer", q["text"], f"{_first(q['who'])} asked, and we said we'd check.", {"call": last["call"]["id"], "line": q["line"]})
    due = [p for p in v["promises"] if p["state"] in ("broken", "overdue", "open")]
    due.sort(key=lambda p: ({"broken": 0, "overdue": 1, "open": 2}[p["state"]], p["due"] or "9", p["id"]))
    seen = set()
    for p in due:
        if (p["ours"], p["text"]) in seen:                           # promised again: once is enough
            continue
        seen.add((p["ours"], p["text"]))
        note = {"broken": "They asked again." if p["ours"] and p["evidence"] else "Not kept.", "overdue": f"{p['late']} day{'s' if p['late'] != 1 else ''} late.",
                "open": f"Due {day(p['due'], today)}." if p["due"] else "No date given."}[p["state"]]
        add("owe" if p["ours"] else "chase", p["text"], ("" if p["ours"] else f"{_first(p['by'])} promised. ") + note, p["evidence"] or {"call": p["call"], "line": p["line"]})
    now = {f["key"]: f["values"][-1] for f in v["facts"]}
    price, sign = now.get("price"), now.get("sign_by")
    if price and price["value"] != deal.get("amount"):
        add("confirm", f"The price, ${price['value']:,}", f"The CRM says ${deal['amount']:,}." if deal.get("amount") else "The CRM has no amount.", {"call": price["call"], "line": price["line"]})
    if sign and sign["value"] != deal.get("close_date"):
        add("confirm", f"Signing by {day(sign['value'], today)}", f"The CRM says {day(deal['close_date'], today)}." if deal.get("close_date") else "The CRM has no close date.",
            {"call": sign["call"], "line": sign["line"]})
    names = {deal.get("competitor")} | {i["to"] for e in used for i in e["items"] if i["kind"] == "crm" and i["field"] == "competitor" and i["state"] != "rejected" and not i["problems"]}
    names, rival, yes = sorted(n for n in names if n), None, None
    for e in used:
        yes = None
        for i, ln in enumerate(e["lines"]):
            if ln["who"] in TEAM:
                continue
            yes = yes or says_yes(ln["text"])
            named = next((n for n in names if n.lower() in ln["text"].lower()), None)
            if named or COMPETITOR_SAID.search(ln["text"]):
                rival = {"call": e["call"]["id"], "line": i, "text": ln["text"], "name": named or "Another vendor"}
    if rival:
        add("rival", rival["name"], f"“{rival['text']}”", {"call": rival["call"], "line": rival["line"]})
    for g in v["gaps"]:
        add("meet", deals.gap_task(g, deal["company"]), "", g["evidence"])
    if deal["stage"] in ("Proposal", "Negotiation") and not yes:
        add("close", "Ask whether they are ready to sign", "Nobody on their side said yes on the last call.")
    order = [k for k, _ in SECTIONS]
    points.sort(key=lambda p: order.index(p["kind"]))
    return out


def text(b, today):
    """The brief as plain text, for a calendar invite or a message."""
    out = [f"{b['company']}: next call"] + ([f"Last call {day(b['last']['at'], today)}: {b['last']['title']}"] if b["last"] else [])
    for kind, title in SECTIONS:
        ps = [p for p in b["points"] if p["kind"] == kind]
        if ps:
            out += ["", title] + ["- " + p["text"] + (f" ({p['note'].rstrip('.')})" if p["note"] else "") for p in ps]
    return "\n".join(out) + "\n"
