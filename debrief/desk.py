"""The review desk: every call's proposals, who decided what, and the sync to the CRM,
task tool and mailbox. State changes only through these methods, so the rules hold no
matter which screen calls them."""
import json
import os
from pathlib import Path

from . import rules
from . import transcript as T
from .connectors import MockCRM, MockMail, MockTasks, RateLimited
from .data import CALLS, CONTACTS, DEALS, TEAM

RECORDED = json.loads((Path(__file__).parent / "recorded.json").read_text())
MODEL = "claude-opus-5-5"


class DeskError(Exception):
    pass


def extract(call, lines):
    """What the model proposes for a call. Offline: the recorded output. Live: Claude, on the redacted transcript."""
    if os.environ.get("DEBRIEF_LIVE") != "1":
        return RECORDED[call["id"]]
    import anthropic  # pragma: no cover - needs an API key
    text = "\n".join(f"[{ln['t']}s] {call['speakers'].get(ln['who'], ln['who'])}: {ln['text']}" for ln in lines)
    schema = json.loads((Path(__file__).parent / "schema.json").read_text())
    msg = anthropic.Anthropic().beta.messages.create(
        model=MODEL, max_tokens=4000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        system="You turn a sales call transcript into CRM updates, tasks and a follow-up email. Quote the exact words that back every item. "
               "Use speaker keys for owners. Never invent prices, dates or promises that aren't in the call.",
        messages=[{"role": "user", "content": f"Deal: {json.dumps(DEALS[call['deal']])}\nTeam: {json.dumps(TEAM)}\n\nTranscript:\n{text}"}])
    return json.loads("".join(b.text for b in msg.content if b.type == "text"))


class Desk:
    def __init__(self, fail_first_patch=True, load_all=True, cfg=None):
        self.rules = dict(cfg or rules.RULES)
        self.crm = MockCRM(DEALS, fail_first_patch=fail_first_patch)
        self.tasks, self.mail = MockTasks(), MockMail()
        self.log = []
        self.calls = {}
        for c in CALLS if load_all else []:
            self.load(c)

    # ------------------------------------------------------------ loading
    def load(self, call):
        entry = {"call": call, "status": "failed" if call.get("failed") else "review", "items": [], "redacted": [], "rev": 1, "synced": None}
        if not call.get("failed"):
            lines, removed = T.redact_call(call)
            entry["lines"] = lines
            entry["redacted"] = removed
            seen = dict(call, lines=lines)
            for it in rules.check_all(seen, extract(call, lines), self.crm.get(call["deal"]), self.rules):
                it["state"] = "proposed"
                it["decided_by"] = None
                entry["items"].append(it)
            entry["stats"] = T.stats(call, set(TEAM))
        self.calls[call["id"]] = entry

    def item(self, item_id):
        for e in self.calls.values():
            for it in e["items"]:
                if it["id"] == item_id:
                    return e, it
        raise DeskError(f"No item {item_id}")

    def _note(self, who, what, call_id):
        self.log.append({"who": who, "what": what, "call": call_id})

    # ------------------------------------------------------------ decisions
    def recheck(self, entry, it):
        call = dict(entry["call"], lines=entry["lines"])
        deal = self.crm.get(call["deal"])
        if it["kind"] == "crm":
            fresh = rules.check_crm({"field": it["field"], "value": it["to"], "evidence": entry["lines"][it["line"]]["text"] if it["line"] is not None else ""}, call, entry["lines"], deal, self.rules)
            if it.get("conflict_resolved"):
                fresh["problems"] = [p for p in fresh["problems"] if p["level"] != "conflict"]
            it.update(problems=fresh["problems"], needs=fresh["needs"])
        elif it["kind"] == "email":
            it["problems"] = rules.check_email({"to": it["to"], "subject": it["subject"], "body": it["body"]}, call, entry["lines"], deal)["problems"]
        elif it["kind"] == "action":
            it["problems"] = [p for p in it["problems"] if not p["text"].endswith("before syncing.")]
            if not it["due"] and it.get("due_phrase"):
                it["problems"].append({"level": "warn", "text": f"“{it['due_phrase']}” isn't a date. Pick one before syncing."})

    def edit(self, item_id, user, **changes):
        entry, it = self.item(item_id)
        if entry["status"] == "synced":
            raise DeskError("This call is already synced.")
        allowed = {"crm": {"to"}, "email": {"body", "subject"}, "action": {"due", "owner", "text"}}.get(it["kind"], set())
        bad = set(changes) - allowed
        if bad:
            raise DeskError(f"Can't edit {', '.join(sorted(bad))} on a {it['kind']} item.")
        if "owner" in changes and changes["owner"] not in TEAM:
            raise DeskError("Tasks can only be owned by someone on the team.")
        it.update(changes)
        it["edited_by"] = user
        if it["state"] != "proposed":
            it["state"], it["decided_by"] = "proposed", None
        self.recheck(entry, it)
        self._note(user, f"edited {it['id']}", entry["call"]["id"])
        return it

    def resolve_conflict(self, item_id, user, keep):
        """keep='call' uses what was said on the call; keep='crm' keeps the CRM value and drops the proposal."""
        entry, it = self.item(item_id)
        if not it.get("conflict"):
            raise DeskError("No conflict on this item.")
        if keep == "crm":
            it["state"], it["decided_by"] = "rejected", user
        it["conflict_resolved"] = keep
        it["problems"] = [p for p in it["problems"] if p["level"] != "conflict"]
        self._note(user, f"kept the {'call' if keep == 'call' else 'CRM'} value on {it['id']}", entry["call"]["id"])
        self._status(entry)
        return it

    def decide(self, item_id, user, accept):
        entry, it = self.item(item_id)
        role = TEAM[user]["role"]
        if entry["status"] == "synced":
            raise DeskError("This call is already synced.")
        if accept and rules.blocked(it):
            raise DeskError("Fix the blocking problem first.")
        if not accept:
            it["state"], it["decided_by"] = "rejected", user
        elif it["needs"] == "manager" and role != "manager":
            it["state"], it["decided_by"] = "awaiting_manager", user
        elif it["needs"] == "manager" or role in ("ae", "manager"):
            it["state"], it["decided_by"] = "accepted", user
        else:
            raise DeskError(f"{TEAM[user]['name']} can't approve changes to this deal.")
        self._note(user, f"{'accepted' if accept else 'rejected'} {it['id']}", entry["call"]["id"])
        self._status(entry)
        return it

    def accept_clean(self, call_id, user):
        """Accept every proposal with no problems at all, in one go."""
        e = self.calls[call_id]
        n = 0
        for it in e["items"]:
            if it["state"] == "proposed" and not it["problems"]:
                self.decide(it["id"], user, True)
                n += 1
        return n

    def _status(self, entry):
        if entry["status"] in ("failed", "synced"):
            return
        states = [i["state"] for i in entry["items"]]
        if "proposed" in states:
            entry["status"] = "review"
        elif "awaiting_manager" in states:
            entry["status"] = "manager"
        else:
            entry["status"] = "ready"

    # ------------------------------------------------------------ sync
    def sync(self, call_id, user, at="2026-11-27T12:00"):
        e = self.calls[call_id]
        call = e["call"]
        if e["status"] != "ready":
            raise DeskError({"review": "Decide every proposal first.", "manager": "Waiting for the manager.", "synced": "Already synced.",
                             "failed": "There is no transcript to sync."}[e["status"]])
        acc = [i for i in e["items"] if i["state"] == "accepted"]
        key = f"{call_id}-r{e['rev']}"
        steps = []
        fields = {i["field"]: i["to"] for i in acc if i["kind"] == "crm"}
        for attempt in (1, 2, 3):
            try:
                self.crm.patch(call["deal"], fields, key + "-deal", by=user, at=at) if fields else None
                steps.append({"step": "CRM deal", "ok": True, "detail": f"{len(fields)} field{'s' if len(fields) != 1 else ''} updated" if fields else "no field changes"})
                break
            except RateLimited as err:
                steps.append({"step": "CRM deal", "ok": False, "detail": f"{err}; retrying with the same idempotency key"})
        back = self.crm.get(call["deal"])
        wrong = [f for f, v in fields.items() if back.get(f) != v]
        steps.append({"step": "Read back", "ok": not wrong, "detail": "every field matches" if not wrong else f"mismatch on {', '.join(wrong)}"})
        if wrong:
            raise DeskError(f"Read-back failed on {', '.join(wrong)}")
        made = []
        for i in acc:
            if i["kind"] == "action" and i["owner"]:
                made.append(self.tasks.create(i["text"], i["owner"], i["due"], key=f"{i['id']}-r{e['rev']}"))
        steps.append({"step": "Tasks", "ok": True, "detail": f"{len(made)} task{'s' if len(made) != 1 else ''} created"})
        waiting = [i for i in acc if i["kind"] == "action" and i.get("waiting_on")]
        summary = RECORDED.get(call_id, {}).get("summary", "")
        note = summary + ("\n\nWaiting on the customer:\n" + "\n".join(f"- {rules.name_of(i['waiting_on'])}: {i['text']} (by {i['due']})" for i in waiting) if waiting else "")
        self.crm.add_note(call["deal"], note, key=key + "-note")
        steps.append({"step": "Call note", "ok": True, "detail": "summary" + (f" and {len(waiting)} item{'s' if len(waiting) != 1 else ''} waiting on the customer" if waiting else "")})
        em = next((i for i in acc if i["kind"] == "email"), None)
        if em:
            d = self.mail.save_draft([CONTACTS[c]["email"] for c in em["to"]], em["subject"], em["body"], key=key + "-mail")
            steps.append({"step": "Email", "ok": True, "detail": f"saved as draft {d['id']} in {TEAM[user]['name'].split()[0]}'s mailbox, not sent"})
        e["status"] = "synced"
        e["synced"] = {"by": user, "at": at, "steps": steps}
        self._note(user, "synced to CRM", call_id)
        return e["synced"]
