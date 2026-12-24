"""Every proposal the model makes from a call is checked here before anyone can approve it.
The model reads the call; code decides whether a change is backed by the call, who owns
a task, what date a phrase means, and who has to sign off."""
import calendar
import datetime as dt
import re

from . import transcript as T
from .data import CONTACTS, RULES, STAGES, TEAM

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = [m.lower() for m in calendar.month_name if m]
NUMS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1}
GATED = ["discount", "hold the 2026 rate", "hold the rate", "price lock", "free month", "waive", "guarantee"]
HEDGE = re.compile(r"\b(check|confirm|before i promise|can't promise|not sure)\b", re.I)
LINK = re.compile(r"(?:https?://|www\.)[^\s<>]+", re.I)
SIGNED = re.compile(r"\b(signed|sign it|go ahead|we agree|let's do it|ready to move forward)\b", re.I)
NOT_YET = re.compile(r"(\b(not|never|before|until|once|if|unless|when|whether|without|cannot)|n't)\b", re.I)


def _d(s):
    return dt.date.fromisoformat(s[:10])


def _date(y, m, d):
    """None for a day that doesn't exist (February 30), so the phrase counts as too vague instead of failing the call."""
    try:
        return dt.date(y, m, d).isoformat()
    except ValueError:
        return None


def says_yes(text):
    """The words agree to buy: not a question, and nothing in front of them takes it back ("we haven't signed", "if … we agree")."""
    for part in re.findall(r"[^.!?]+[.!?]?", text.replace("’", "'")):
        m = SIGNED.search(part)
        if m and not part.endswith("?") and not NOT_YET.search(part[:m.start()]):
            return True
    return False


def _eom(y, m):
    return dt.date(y, m, calendar.monthrange(y, m)[1])


def resolve_date(phrase, ref):
    """A spoken date phrase, relative to the call date, as an ISO date. None if it's too vague."""
    if not phrase:
        return None
    p = " " + re.sub(r"[^a-z0-9 ]", " ", phrase.lower()) + " "
    p = re.sub(r"\s+", " ", p)
    ref = _d(ref)
    friday = ref + dt.timedelta(days=(4 - ref.weekday()) % 7)
    if " today " in p or " this afternoon " in p:
        return ref.isoformat()
    if " day after tomorrow " in p:
        return (ref + dt.timedelta(days=2)).isoformat()
    if " tomorrow " in p:
        return (ref + dt.timedelta(days=1)).isoformat()
    if "end of next week" in p:
        return (friday + dt.timedelta(days=7)).isoformat()
    if "end of the week" in p or "end of this week" in p:
        return friday.isoformat()
    m = re.search(r" in (\w+) (day|days|week|weeks) ", p)
    if m and (m.group(1) in NUMS or m.group(1).isdigit()):
        n = NUMS.get(m.group(1)) or int(m.group(1))
        return (ref + dt.timedelta(days=n * (7 if m.group(2).startswith("week") else 1))).isoformat()
    if "end of next month" in p:
        y, mo = (ref.year + (ref.month == 12), ref.month % 12 + 1)
        return _eom(y, mo).isoformat()
    if "end of the month" in p or "end of this month" in p:
        return _eom(ref.year, ref.month).isoformat()
    for i, name in enumerate(MONTHS, 1):
        if f" {name} " in p and (name != "may" or re.search(r"\b(?:in|of|by|before|end of|until|mid) may\b|\bmay \d", p)):   # not "we may decide"
            said = re.search(r" (20\d\d) ", p)
            y = int(said.group(1)) if said else ref.year + (1 if " next year " in p else i < ref.month)
            day = re.search(rf"\b(?:{name} (\d{{1,2}})(?:st|nd|rd|th)?|(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?{name})\b", p)
            if day:
                return _date(y, i, int(day.group(1) or day.group(2)))
            if re.search(rf" (?:mid|middle of|early|start of|beginning of) {name} ", p):
                return None
            if f" before {name} " in p:
                return (dt.date(y, i, 1) - dt.timedelta(days=1)).isoformat()
            if " end of " in p or " before " in p or " by " in p:
                return _eom(y, i).isoformat()
            return None
    m = re.search(r" the (\d{1,2})(?:st|nd|rd|th) ", p)
    if m:
        d = int(m.group(1))
        y, mo = ref.year, ref.month if d > ref.day else ref.month % 12 + 1
        y += mo < ref.month
        return _date(y, mo, d)
    for i, name in enumerate(DAYS):
        if f" {name} " in p:
            if " next week " in p or f" next {name} " in p:   # "Tuesday next week", "next Tuesday": the week after this one
                monday = ref - dt.timedelta(days=ref.weekday()) + dt.timedelta(days=7)
                return (monday + dt.timedelta(days=i)).isoformat()
            ahead = (i - ref.weekday()) % 7 or 7
            return (ref + dt.timedelta(days=ahead)).isoformat()
    if " next week " in p:
        return (friday + dt.timedelta(days=7)).isoformat()
    return None


def internal(who):
    return who in TEAM


def name_of(who):
    return TEAM[who]["name"] if who in TEAM else CONTACTS.get(who, {}).get("name", who)


def _ev(lines, quote):
    i = T.find_quote(lines, quote or "")
    return i, ([] if i is not None else [{"level": "block", "text": "Quote not found in the call. The model may have made it up."}])


def check_action(a, call, lines):
    i, problems = _ev(lines, a.get("evidence"))
    owner, waiting = a.get("owner"), None
    if i is not None:
        said_by = lines[i]["who"]
        delegated = owner in TEAM and owner != said_by and TEAM[owner]["name"].split()[0].lower() in lines[i]["text"].lower()
        if internal(said_by) and owner != said_by and not delegated:   # "I'll ask Priya to…" keeps Priya
            problems.append({"level": "fixed", "text": f"Owner changed from {name_of(owner)} to {name_of(said_by)}, who said it."})
            owner = said_by
        if not internal(said_by):
            waiting = said_by
            if owner in TEAM:
                problems.append({"level": "fixed", "text": f"{name_of(said_by)} made this promise, so it's tracked as waiting on the customer, not as {name_of(owner)}'s task."})
            owner = None
    due = resolve_date(a.get("due_phrase"), call["at"])
    if a.get("due_phrase") and not due:
        problems.append({"level": "warn", "text": f"“{a['due_phrase']}” isn't a date. Pick one before syncing."})
    return {"kind": "action", "text": a["text"], "owner": owner, "waiting_on": waiting, "due": due, "due_phrase": a.get("due_phrase"),
            "line": i, "problems": problems, "needs": "ae"}


def check_crm(c, call, lines, deal, cfg=None):
    cfg = cfg or RULES
    field, value = c["field"], c.get("value")
    i, problems = _ev(lines, c.get("evidence"))
    current = deal.get(field)
    needs = "ae"
    if field == "stage":
        if value not in STAGES:
            problems.append({"level": "block", "text": f"“{value}” isn't a stage in this pipeline."})
        else:
            if current in ("Closed Won", "Closed Lost") and value != current:
                problems.append({"level": "block", "text": f"This deal is already {current}. Reopen it in the CRM first."})
            step = STAGES.index(value) - STAGES.index(current) if value not in ("Closed Lost",) else 1
            if step > cfg["max_forward_steps"]:
                problems.append({"level": "block", "text": f"Skips {step - 1} stage{'s' if step > 2 else ''}: {current} can only move to {STAGES[STAGES.index(current) + 1]}."})
            if value in cfg["manager_for_stage"]:
                needs = "manager"
                if value == "Closed Won" and not (i is not None and not internal(lines[i]["who"]) and says_yes(lines[i]["text"])):
                    problems.append({"level": "block", "text": "Closed Won needs the customer agreeing on the call. The quoted line doesn't show a decision."})
            for f in cfg["needs_for_stage"].get(value, []):
                if not deal.get(f):
                    problems.append({"level": "warn", "text": f"{value} needs {f.replace('_', ' ')} on the deal."})
    elif field == "amount":
        said = T.money_said(lines)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            problems.append({"level": "block", "text": "No amount yet. Enter one that was said on the call."})
            value = None
        elif value not in said:
            problems.append({"level": "block", "text": f"${value:,} was never said on the call" + (f" (amounts said: {', '.join('$' + format(int(s), ',') for s in sorted(said))})." if said else ".")})
        elif current:
            pct = round(100 * (value - current) / current)
            if abs(pct) >= cfg["manager_amount_change_pct"]:
                needs = "manager"
                problems.append({"level": "info", "text": f"{'+' if pct > 0 else ''}{pct}% against the deal: {TEAM['tom']['name']} approves changes of {cfg['manager_amount_change_pct']}% or more."})
    elif field == "close_date":
        resolved = resolve_date(c.get("phrase"), call["at"])
        if c.get("phrase") and not resolved:
            problems.append({"level": "block", "text": f"“{c['phrase']}” is too vague for a close date. Pick a date."})
            value = None
        elif resolved and resolved != value:
            problems.append({"level": "fixed", "text": f"“{c['phrase']}” on {call['at'][:10]} means {resolved}, not {value}."})
            value = resolved
        elif not value:                                # no phrase left to blame, as when an open call is re-checked
            problems.append({"level": "block", "text": "No close date yet. Pick a date."})
        if value and value < call["at"][:10]:
            problems.append({"level": "block", "text": "Close date is before the call."})
    elif field == "decision_maker":
        if not any(value and value.lower() in ln["text"].lower() for ln in lines):
            problems.append({"level": "block", "text": f"{value} isn't named on the call."})
    later = [h for h in deal.get("history", []) if h["field"] == field and h["at"] > call["at"]]
    conflict = None
    if later:
        h = later[-1]
        conflict = {"by": h["by"], "at": h["at"], "from": h["from"], "to": h["to"]}
        problems.append({"level": "conflict", "text": f"{name_of(h['by'])} changed {field.replace('_', ' ')} to {h['to']:,} in the CRM on {h['at'][:10]}, after this call." if isinstance(h["to"], (int, float)) else
                         f"{name_of(h['by'])} changed {field.replace('_', ' ')} in the CRM after this call."})
    return {"kind": "crm", "field": field, "from": current, "to": value, "phrase": c.get("phrase"), "line": i, "problems": problems,
            "needs": needs, "conflict": conflict}


def check_email(e, call, lines, deal):
    problems = []
    said = T.money_said(lines)
    for v in T.money(e["body"]):
        if v not in said:
            problems.append({"level": "block", "text": f"${v:,} is in the email but was never said on the call."})
    low = e["body"].lower()
    for term in GATED:
        if term in low:
            j = next((k for k, ln in enumerate(lines) if term in ln["text"].lower()), None)
            hedged = j is not None and any(internal(ln["who"]) and HEDGE.search(ln["text"]) for ln in lines[j:j + 3])
            if j is None or hedged:
                problems.append({"level": "block", "text": f"Promises “{term}”, which " + ("was asked for but not agreed on the call." if j is not None else "nobody discussed on the call.")})
    for link in LINK.findall(e["body"]):
        problems.append({"level": "block", "text": f"The email has a link, {link[:60]}. Add links yourself in the mailbox."})
    present = set(call["speakers"])
    for c in e["to"]:
        if c not in deal["contacts"]:
            problems.append({"level": "block", "text": f"{name_of(c)} isn't a contact on this deal."})
        elif c not in present:
            problems.append({"level": "warn", "text": f"{name_of(c)} wasn't on the call."})
    return {"kind": "email", "to": e["to"], "subject": e["subject"], "body": e["body"], "problems": problems, "needs": "ae"}


def check_note(n, kind, lines):
    i, problems = _ev(lines, n.get("evidence"))
    return {"kind": kind, "text": n["text"], "line": i, "problems": problems, "needs": "ae"}


def blocked(item):
    return any(p["level"] in ("block", "conflict") for p in item["problems"])


def check_all(call, extraction, deal, cfg=None):
    lines = call["lines"]
    items = []
    items += [check_note(d, "decision", lines) for d in extraction.get("decisions", [])]
    items += [check_action(a, call, lines) for a in extraction.get("actions", [])]
    items += [check_crm(c, call, lines, deal, cfg) for c in extraction.get("crm", [])]
    items += [check_note(r, "risk", lines) for r in extraction.get("risks", [])]
    if extraction.get("email"):
        items.append(check_email(extraction["email"], call, lines, deal))
    for n, it in enumerate(items, 1):
        it["id"] = f"{call['id']}-{n:02d}"
    return items
