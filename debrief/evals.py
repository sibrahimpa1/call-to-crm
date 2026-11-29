"""Planted mistakes in the recorded model outputs, and the check that must catch each one.
The run fails if any planted mistake gets through, or if a clean proposal is blocked."""
from . import rules
from .data import CALLS, DEALS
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


def run():
    desk = Desk()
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
    return {"planted": caught, "false_alarms": false_alarms, "guards": guards, "ok": ok}
