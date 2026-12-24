"""A deal across all of its calls: which promises were kept, which facts changed, who is in the buying
group, and how much of the forecast the calls support.

The model only reads: for each call it returns promises, facts and people, each with a quote (past.READ,
or Claude in live mode). check_read() drops whatever the call doesn't back. Everything after that is a
rule: a promise is kept or broken because of a later line, a deal counts as Commit because named checks
pass, and every answer carries the call and line it came from. web/deals.js is the browser's copy of
view() and forecast(); tests/test_parity.py holds the two together."""
from __future__ import annotations

import re
from datetime import date

from . import transcript as T
from .data import CONTACTS, TEAM
from .risk import COMPETITOR_SAID
from .rules import resolve_date, says_yes

ROLES = ("signer", "sponsor", "evaluator", "user", "legal")
CLOSED = {"Closed Won": "won", "Closed Lost": "lost"}
CATEGORIES = ("commit", "best", "pipeline", "omitted")
STATES = ("kept", "broken")
CHECKS = ("price", "date", "signer", "yes", "promises", "rival")
FOR_BEST = ("price", "date", "signer")
NEEDS = {"Discovery": ["sponsor"], "Evaluation": ["sponsor", "signer"], "Proposal": ["signer", "evaluator"], "Negotiation": ["signer"]}
MONEY_FACTS, OUR_FACTS, THEIR_FACTS = ("price", "budget"), ("price",), ("budget", "sign_by", "dso")
ASKED = re.compile(r"\b(please|could you|can you|still need|still waiting|haven't|never|i'd want|we'd want|where is)\b", re.I)
DONE = re.compile(r"\b(got|received|shows|liked|approved|arrived|came through|as promised|here is|thanks for the|thank you for the)\b", re.I)
NUMBERS = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}


# ---------------------------------------------------------------- what the model read, checked against the call
def _numbers(text):
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text)} | {NUMBERS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in NUMBERS}


def _names(name, text):
    """Is this person or team named in the line? Two-letter names (IT) must match exactly, so 'it' doesn't count."""
    words = [w for w in re.findall(r"[A-Za-z']+", name) if w not in ("Dr", "Mr", "Ms", "Mrs", "team")]
    return any(re.search(rf"\b{re.escape(w)}\b", text, 0 if len(w) < 3 else re.I) for w in words)


def check_read(call, lines, read, contacts):
    """{promises, facts, people, dropped}: each entry points at a line; what the call doesn't back is dropped, with the reason."""
    out = {"promises": [], "facts": [], "people": [], "dropped": []}

    def drop(kind, what, why):
        out["dropped"].append({"kind": kind, "what": what, "why": why})

    for n, p in enumerate(read.get("promises", []), 1):
        i = T.find_quote(lines, p.get("evidence") or "")
        if i is None:
            drop("promise", p.get("text"), "the quote isn't in the call")
            continue
        text, asked = lines[i]["text"], T.find_quote(lines, p.get("asked") or "")
        by, said = p.get("by"), lines[i]["who"]
        if by != said and not (by in TEAM and said in TEAM and _names(TEAM[by]["name"], text)):
            by = said                                                # whoever said it owes it, unless a colleague was named
        phrase = p.get("due_phrase")
        due = resolve_date(phrase, call["at"]) if phrase and T.norm(phrase) in T.norm(text) else None
        near = text.lower() + " " + (lines[asked]["text"].lower() if asked is not None else "")
        about = [a.lower() for a in p.get("about", []) if a and a.lower() in near]
        brings = p.get("brings") if p.get("brings") and _names(p["brings"], text) else None
        out["promises"].append({"id": f"{call['id']}-p{n}", "call": call["id"], "at": call["at"], "text": p["text"], "by": by, "due": due, "about": about, "brings": brings, "line": i})
    for f in read.get("facts", []):
        i, key = T.find_quote(lines, f.get("evidence") or ""), f.get("key")
        if i is None:
            drop("fact", key, "the quote isn't in the call")
            continue
        text, ours = lines[i]["text"], lines[i]["who"] in TEAM
        if key == "sign_by":
            value = resolve_date(f.get("phrase"), call["at"]) if T.norm(f.get("phrase") or "") in T.norm(text) else None
        else:
            value = f.get("value") if f.get("value") in (set(T.money(text)) if key in MONEY_FACTS else _numbers(text)) else None
        if value is None:
            drop("fact", key, "the quoted line doesn't say it")
        elif (key in OUR_FACTS and not ours) or (key in THEIR_FACTS and ours):
            drop("fact", key, "said by the wrong side")
        else:
            out["facts"].append({"key": key, "value": value, "call": call["id"], "at": call["at"], "line": i, "who": lines[i]["who"]})
    for x in read.get("people", []):
        i, name = T.find_quote(lines, x.get("evidence") or ""), x.get("name") or ""
        who = next((c for c in contacts if CONTACTS[c]["name"].lower() == name.lower()), None)
        if x.get("role") not in ROLES or i is None or not (_names(name, lines[i]["text"]) or (who and lines[i]["who"] == who)):
            drop("person", name, "the quoted line isn't about them")
            continue
        j = T.find_quote(lines, x.get("stance_evidence") or "") if x.get("stance") in ("for", "against", "unsure") else None
        if x.get("stance") and (j is None or who is None or lines[j]["who"] != who):
            drop("stance", name, "a stance needs that person's own words")
            j = None
        out["people"].append({"name": name, "who": who, "role": x["role"], "call": call["id"], "line": i, "named_by": lines[i]["who"],
                              "stance": x["stance"] if j is not None else None, "stance_line": j})
    return out


# ---------------------------------------------------------------- promises
def _days(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def _item(entries, call, line, kind, field=None):
    """The review item built on the same line, if there is one: the reviewer's word beats the model's."""
    for e in entries:
        if e["call"]["id"] == call:
            for it in e["items"]:
                if it["kind"] == kind and it.get("line") == line and (field is None or it.get("field") == field):
                    return it
    return None


def _plain(text):
    return text.lower().replace("’", "'")


def judge(p, later, promises, today):
    """What became of one promise: (state, evidence, moved_to). The first later line that settles it wins."""
    ours = p["by"] in TEAM
    if p["brings"] and later:
        first = p["brings"].split()[0].lower()
        e = later[0]
        who = next((k for k, n in e["call"]["speakers"].items() if n.split()[0].lower() == first), None)
        if who is None:
            return "broken", None, None
        return "kept", {"call": e["call"]["id"], "line": next((i for i, ln in enumerate(e["lines"]) if ln["who"] == who), 0)}, None
    for e in later:
        for i, ln in enumerate(e["lines"]):
            text = _plain(ln["text"])
            if not any(a in text for a in p["about"]):
                continue
            if ASKED.search(text) and (ln["who"] in TEAM) != ours:
                return "broken", {"call": e["call"]["id"], "line": i}, None
            if DONE.search(text):
                return "kept", {"call": e["call"]["id"], "line": i}, None
    for q in promises:
        if q["at"] > p["at"] and q["by"] == p["by"] and set(q["about"]) & set(p["about"]):
            return "moved", {"call": q["call"], "line": q["line"]}, q["id"]
    if p["due"] and p["due"] < today:
        return "overdue", None, None
    return "open", None, None


def ledger(entries, state, today):
    promises = []
    for e in entries:
        for p in e["read"]["promises"]:
            it = _item(entries, p["call"], p["line"], "action")
            if it and it["state"] == "rejected":
                continue
            promises.append(dict(p, due=it["due"]) if it and it.get("edited_by") else dict(p))
    out = []
    for p in promises:
        later = [e for e in entries if e["call"]["at"] > p["at"]]
        verdict, ev, to = judge(p, later, promises, today)
        mark = state.get("marks", {}).get(p["id"])
        out.append(dict(p, ours=p["by"] in TEAM, state=mark["state"] if mark else verdict, evidence=None if mark else ev, moved_to=None if mark else to,
                        marked_by=mark["by"] if mark else None,
                        late=_days(p["due"], today) if p["due"] and p["due"] < today and (mark["state"] if mark else verdict) in ("broken", "overdue") else 0))
    return out


def tally(promises):
    t = {side: {s: 0 for s in ("kept", "broken", "overdue", "moved", "open")} for side in ("us", "them")}
    for p in promises:
        t["us" if p["ours"] else "them"][p["state"]] += 1
    return t


# ---------------------------------------------------------------- facts
FACT_FIELD = {"price": "amount", "sign_by": "close_date"}


def facts(entries):
    """Every value a fact has had, in call order; the last one is what counts."""
    by = {}
    for e in entries:
        for f in e["read"]["facts"]:
            field = FACT_FIELD.get(f["key"])
            it = _item(entries, f["call"], f["line"], "crm", field) if field else None
            if it and it["state"] == "rejected":
                if it.get("conflict_resolved") == "crm":                 # the CRM was right, so nothing said before counts either
                    by.pop(f["key"], None)
                continue
            by.setdefault(f["key"], []).append({k: f[k] for k in ("value", "call", "line", "at", "who")})
    out = []
    for key in ("price", "budget", "sign_by", "sites", "dso"):
        vals = by.get(key)
        if vals:
            steps = [v for i, v in enumerate(vals) if i == 0 or v["value"] != vals[i - 1]["value"]]
            out.append({"key": key, "values": steps, "changed": len(steps) > 1})
    return out


# ---------------------------------------------------------------- buying group
def people(entries, state):
    by = {}
    for e in entries:
        for x in e["read"]["people"]:
            p = by.setdefault(x["name"], {"name": x["name"], "who": x["who"], "role": x["role"], "evidence": {"call": x["call"], "line": x["line"]},
                                          "named_by": x["named_by"], "stance": None, "stance_evidence": None})
            p["role"], p["evidence"] = x["role"], {"call": x["call"], "line": x["line"]}
            if x["stance"]:
                p["stance"], p["stance_evidence"] = x["stance"], {"call": x["call"], "line": x["stance_line"]}
        for who, name in e["call"]["speakers"].items():
            if who not in TEAM and name not in by:
                by[name] = {"name": name, "who": who, "role": None, "evidence": None, "named_by": None, "stance": None, "stance_evidence": None}
    out = []
    for p in by.values():
        seen = [e["call"]["id"] for e in entries if p["name"] in e["call"]["speakers"].values()]
        role = state.get("roles", {}).get(p["name"])
        out.append(dict(p, role=role or p["role"], role_set=bool(role), calls=seen, met=bool(seen)))
    return sorted(out, key=lambda p: (ROLES.index(p["role"]) if p["role"] else 9, not p["met"], p["name"]))


def gaps(deal, group, state):
    out = []
    if deal["stage"] in CLOSED:
        return out

    def add(kind, role=None, person=None, ask=None, evidence=None):
        gid = f"{kind}:{person or role or 'deal'}"
        out.append({"id": gid, "kind": kind, "role": role, "person": person, "ask": ask, "evidence": evidence, "task": state.get("tasks", {}).get(gid)})
    for role in NEEDS.get(deal["stage"], []):
        if not any(p["role"] == role for p in group):
            add("unknown", role)
    for p in group:
        if not p["met"] and p["role"] in ("signer", "evaluator", "legal"):
            add("not_met", p["role"], p["name"], p["named_by"], p["evidence"])
        if p["role"] == "signer" and p["stance"] in ("unsure", "against"):
            add("stance", "signer", p["name"], None, p["stance_evidence"])
    if sum(p["met"] for p in group) == 1 and (deal.get("amount") or 0) >= 20000:
        add("single", None, next(p["name"] for p in group if p["met"]))
    return out


ROLE_NAME = {"signer": "who signs", "sponsor": "a sponsor", "evaluator": "who evaluates it", "legal": "their legal contact", "user": "who will use it"}


def gap_task(g, company):
    """The task a gap turns into."""
    who = CONTACTS.get(g["ask"], {}).get("name")
    if g["kind"] == "not_met":
        return f"Ask {who or company} to bring {g['person']} to the next call"
    if g["kind"] == "unknown":
        return f"Find out {ROLE_NAME[g['role']]} at {company}" if g["role"] in ("signer", "evaluator") else f"Find {ROLE_NAME[g['role']]} at {company}"
    if g["kind"] == "stance":
        return f"Settle {g['person']}'s open point before the next call"
    return f"Meet a second person at {company} besides {g['person']}"


def usable(entries):
    return sorted([e for e in entries if e.get("lines") and e.get("read")], key=lambda e: e["call"]["at"])


def view(deal_id, deal, entries, state, today):
    entries = usable(entries)
    promises = ledger(entries, state, today)
    group = people(entries, state)
    return {"deal": deal_id, "calls": [e["call"]["id"] for e in entries], "promises": promises, "tally": tally(promises), "facts": facts(entries),
            "people": group, "gaps": gaps(deal, group, state)}


# ---------------------------------------------------------------- forecast
def row(deal_id, deal, entries, state, today, end, assume=()):
    v = view(deal_id, deal, entries, state, today)
    entries = usable(entries)
    last = {f["key"]: f["values"][-1] for f in v["facts"]}
    price, when = last.get("price"), last.get("sign_by")
    at = lambda x: {"call": x["call"], "line": x["line"]} if x else None  # noqa: E731
    signer = next((p for p in v["people"] if p["role"] == "signer" and p["met"]), None)
    yes = rival = None
    for e in entries:
        yes = None                                       # only the latest call can say yes
        for i, ln in enumerate(e["lines"]):
            if ln["who"] in TEAM:
                continue
            if yes is None and says_yes(ln["text"]):
                yes = {"call": e["call"]["id"], "line": i}
            if COMPETITOR_SAID.search(ln["text"]) or (deal.get("competitor") and deal["competitor"].lower() in ln["text"].lower()):
                rival = {"call": e["call"]["id"], "line": i}
    owed = [p for p in v["promises"] if p["ours"] and p["state"] in ("broken", "overdue")]
    found = {
        "price": (price is not None, price and price["value"], at(price)),
        "date": (when is not None and when["value"] <= end, when and when["value"], at(when)),
        "signer": (signer is not None, signer and signer["name"], signer and signer["evidence"]),
        "yes": (yes is not None, None, yes),
        "promises": (not owed, len(owed), (owed[0]["evidence"] or {"call": owed[0]["call"], "line": owed[0]["line"]}) if owed else None),
        "rival": (rival is None, None, rival),
    }
    checks = [{"id": c, "ok": found[c][0], "assumed": not found[c][0] and f"{deal_id}:{c}" in assume, "value": found[c][1], "evidence": found[c][2]} for c in CHECKS]
    good = {c["id"] for c in checks if c["ok"] or c["assumed"]}
    amount = price["value"] if price else deal.get("amount")
    closed = CLOSED.get(deal["stage"])
    if closed:
        backed = closed
    elif when and "date" not in good:
        backed = "later"
    elif amount and all(c in good for c in CHECKS):
        backed = "commit"
    elif amount and all(c in good for c in FOR_BEST):
        backed = "best"
    else:
        backed = "pipeline"
    boss = state.get("manager")
    return {"deal": deal_id, "company": deal["company"], "owner": deal["owner"], "stage": deal["stage"], "crm_amount": deal.get("amount"), "crm_close": deal.get("close_date"),
            "amount": amount, "close": when["value"] if when else deal.get("close_date"), "rep": state.get("rep") or "pipeline", "manager": boss,
            "backed": backed, "closed": closed, "checks": checks, "missing": [c["id"] for c in checks if c["id"] not in good],
            "in_quarter": not closed and bool((deal.get("close_date") and deal["close_date"] <= end) or (when and when["value"] <= end))}


def forecast(deals, entries, states, today, quarter, assume=()):
    """The quarter as the reps call it, as the manager calls it, and as the calls back it."""
    rows = [row(d, deals[d], [e for e in entries if e["call"]["deal"] == d], states.get(d, {}), today, quarter["end"], assume) for d in deals]
    order = {"commit": 0, "best": 1, "pipeline": 2, "omitted": 3}
    rows.sort(key=lambda r: (bool(r["closed"]), not r["in_quarter"], order[r["rep"]], -(r["crm_amount"] or 0), r["deal"]))
    q = [r for r in rows if r["in_quarter"]]
    called = lambda r: (r["manager"] or {}).get("call") or r["rep"]  # noqa: E731
    total = {"rep": sum(r["crm_amount"] or 0 for r in q if r["rep"] == "commit"),
             "manager": sum(r["crm_amount"] or 0 for r in q if called(r) == "commit"),
             "backed": sum(r["amount"] or 0 for r in q if r["backed"] == "commit"),
             "best": sum(r["amount"] or 0 for r in q if r["backed"] == "best"),
             "won": quarter["won"] + sum(r["crm_amount"] or 0 for r in rows if r["closed"] == "won"), "target": quarter["target"]}
    total["short"] = max(0, quarter["target"] - total["won"] - total["backed"])
    moves = [{"deal": r["deal"], "amount": r["amount"], "missing": r["missing"]} for r in q if r["amount"] and r["backed"] in ("best", "pipeline")]
    moves.sort(key=lambda m: (len(m["missing"]), -m["amount"], m["deal"]))
    return {"quarter": quarter["id"], "rows": rows, "total": total, "moves": moves}
