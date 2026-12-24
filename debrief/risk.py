"""Deal risk watch, decided by code across every call on a deal and the CRM.

A single call review can't see that a close date keeps moving or that the person who signs has never
been on a call. This module reads all of a deal's reviewed calls, the CRM record and today's date and
lists the signals that predict a slipping deal. Each signal carries the line from the call behind it
(or the CRM fact), a weight, and a plain sentence; the score is the sum, capped at 100. The model's own
risk notes count only a little, and only when their quote was found in the call.
"""
from __future__ import annotations

import re
from datetime import date

from .data import CONTACTS, TEAM

COMPETITOR_SAID = re.compile(r"\b(demo from|offered us|also (looking at|talking to)|another vendor|switch(ing)? to)\b", re.I)
PRICE_PRESSURE = re.compile(r"\b(lower price|cheaper|discount|match (their|that) price)\b", re.I)
WEIGHTS = {"competitor": 15, "price_pressure": 10, "close_slipped": 20, "amount_down": 15, "approver_absent": 20,
           "single_threaded": 10, "customer_promise_due": 10, "followups_overdue": 10, "quiet": 15, "rep_talked": 5, "flagged": 5}
LEVELS = ((45, "high"), (25, "medium"), (0, "low"))
NEXT = {  # what usually moves each signal, shown next to it; code picks it, nobody has to remember
    "competitor": "Ask what they liked in the other demo and send a side-by-side on the points they named.",
    "price_pressure": "Hold price; trade on term or scope, and bring the manager in before offering anything.",
    "close_slipped": "Agree a dated plan back to signature with the customer, in writing.",
    "amount_down": "Check whether scope shrank or the price moved, and note which in the CRM.",
    "approver_absent": "Get the person who signs onto the next call, even for ten minutes.",
    "single_threaded": "Meet a second person on their side: finance, IT or the user team.",
    "customer_promise_due": "Nudge the customer today; their promise gates the next step.",
    "followups_overdue": "Review and sync the call so the tasks reach the task tool.",
    "quiet": "Book the next meeting; a deal with no date set tends to slide.",
    "rep_talked": "Next call, ask more and talk less: aim for under half.",
    "flagged": "Plan an answer for this before the next call.",
}
QUIET_DAYS = 7
REP_SHARE = 60


def _ev(entry, idx):
    if idx is None or not entry.get("lines") or idx >= len(entry["lines"]):
        return None
    ln = entry["lines"][idx]
    c = entry["call"]
    return {"call": c["id"], "line": idx, "t": ln["t"], "who": c["speakers"].get(ln["who"], ln["who"]), "text": ln["text"]}


def _days(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def assess(deal_id, deal, entries, today):
    """deal: the CRM record now; entries: the desk entries of this deal's calls; today: 'YYYY-MM-DD'."""
    closed = deal.get("stage") in ("Closed Won", "Closed Lost")        # nothing left to slip
    calls = [] if closed else sorted([e for e in entries if not e["call"].get("failed") and e.get("lines")], key=lambda e: e["call"]["at"])
    sig = []

    def add(kind, text, ev=None, weight=None):
        sig.append({"kind": kind, "text": text, "evidence": ev, "weight": weight if weight is not None else WEIGHTS[kind], "next": NEXT[kind]})

    named = {deal.get("competitor")} - {None}
    for e in calls:
        for it in e["items"]:
            if it["kind"] == "crm" and it["field"] == "competitor" and it["state"] != "rejected" and not it["problems"]:
                named.add(it["to"])
    seen = set()
    for e in calls:
        for i, ln in enumerate(e["lines"]):
            if ln["who"] in TEAM:
                continue
            hit = next((n for n in sorted(named) if n and n.lower() in ln["text"].lower()), None)
            if (hit or COMPETITOR_SAID.search(ln["text"])) and "competitor" not in seen:
                seen.add("competitor")
                add("competitor", f"{hit or 'Another vendor'} came up on the call.", _ev(e, i))
            if PRICE_PRESSURE.search(ln["text"]) and "price" not in seen:
                seen.add("price")
                add("price_pressure", "The customer is pushing on price.", _ev(e, i))

    for e in calls:
        for it in e["items"]:
            if it["kind"] != "crm" or it["state"] == "rejected" or any(p["level"] == "block" for p in it["problems"]):
                continue
            if it["field"] == "close_date" and deal.get("close_date") and it["to"] and it["to"] > deal["close_date"]:
                d = _days(deal["close_date"], it["to"])
                if d >= 14:
                    add("close_slipped", f"Close date moves {d} days, from {deal['close_date']} to {it['to']}.", _ev(e, it["line"]))
            if it["field"] == "amount" and deal.get("amount") and it["to"] and it["to"] < deal["amount"]:
                pct = int(100 * (deal["amount"] - it["to"]) / deal["amount"] + 0.5)
                add("amount_down", f"Amount drops {pct}%, from ${deal['amount']:,} to ${it['to']:,}.", _ev(e, it["line"]))

    speakers = {w for e in calls for w in e["call"]["speakers"] if w not in TEAM}
    names = {e["call"]["speakers"][w] for e in calls for w in e["call"]["speakers"] if w not in TEAM}
    signer, src = deal.get("decision_maker"), None
    for e in calls:
        for it in e["items"]:
            if it["kind"] == "crm" and it["field"] == "decision_maker" and it["state"] != "rejected" and not it["problems"]:
                signer, src = it["to"], (e, it["line"])
    if signer and calls and signer not in names:
        add("approver_absent", f"{signer} signs, and hasn't been on a call.", _ev(*src) if src else None)
    if calls and len(speakers) == 1 and (deal.get("amount") or 0) >= 20000:
        who = CONTACTS.get(next(iter(speakers)), {}).get("name", next(iter(speakers)))
        add("single_threaded", f"Only {who} has spoken for the customer on a ${deal['amount']:,} deal.")

    due_c = [(e, it) for e in calls for it in e["items"] if it["kind"] == "action" and it.get("waiting_on") and it.get("due") and it["due"] <= today
             and it["state"] != "rejected"]
    for e, it in due_c[:2]:
        add("customer_promise_due", f"{CONTACTS.get(it['waiting_on'], {}).get('name', it['waiting_on'])} promised: {it['text']} (due {it['due']}).", _ev(e, it["line"]))
    late = [(e, it) for e in calls for it in e["items"] if it["kind"] == "action" and it.get("owner") and it.get("due") and it["due"] < today
            and e["status"] != "synced" and it["state"] != "rejected"]
    if late:
        add("followups_overdue", f"{len(late)} follow-up{'s' if len(late) > 1 else ''} from the call {'are' if len(late) > 1 else 'is'} past due and not in the task tool yet.",
            None, min(20, WEIGHTS["followups_overdue"] * len(late)))
    if calls:
        last = calls[-1]
        gap = _days(last["call"]["at"], today)
        if gap > QUIET_DAYS:
            add("quiet", f"No call for {gap} days (last: {last['call']['title']}).")
        share = (last.get("stats") or {}).get("our_share")
        if share and share > REP_SHARE:
            add("rep_talked", f"We talked {share}% of the last call.")
        for e in calls:
            for it in e["items"]:
                if it["kind"] == "risk" and it["line"] is not None and not it["problems"]:
                    add("flagged", f"Flagged on the call: {it['text']}", _ev(e, it["line"]))

    score = min(100, sum(s["weight"] for s in sig))
    level = next(name for floor, name in LEVELS if score >= floor)
    return {"deal": deal_id, "name": deal["name"], "company": deal["company"], "owner": deal["owner"], "stage": deal["stage"],
            "amount": deal.get("amount"), "score": score, "level": level, "calls": [e["call"]["id"] for e in calls],
            "signals": sorted(sig, key=lambda s: -s["weight"]), "as_of": today}
