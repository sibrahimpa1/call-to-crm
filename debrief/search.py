"""Ask the calls: search what was said across every reviewed call.

Plain words or a "quoted phrase". A few sales words widen to what people actually say (price finds
cost, rate and budget; security finds SSO, SOC 2 and questionnaires). Results can be limited to the
customer's lines or ours and to one deal. Every hit is a real line with its call and second, ranked by
how many of the asked-for ideas it matches; the search runs on the redacted transcript, so it never
shows a phone number or card the redaction removed."""
from __future__ import annotations

import re

from .data import TEAM

STOP = set("a an and are at be but by did do for from has have how i in is it me my of on or our said say says the their them they this to was we what when where which who why with you your about any did does".split())
WIDEN = {
    "price": ["price", "pricing", "cost", "rate", "budget", "discount", "$"],
    "pricing": ["price", "pricing", "cost", "rate", "budget", "discount", "$"],
    "competitor": ["competitor", "corvid", "vendor", "demo from", "offered us"],
    "competitors": ["competitor", "corvid", "vendor", "demo from", "offered us"],
    "security": ["security", "sso", "single sign-on", "soc 2", "questionnaire", "compliance"],
    "timeline": ["january", "february", "quarter", "deadline", "before the", "by the", "fiscal", "next year"],
    "decision": ["decide", "signs", "sign", "approve", "approves", "board", "cfo", "superintendent"],
    "integration": ["netsuite", "connector", "integration", "export", "api", "powerschool"],
    "budget": ["budget", "plan", "$", "price", "cost"],
    "decides": ["decide", "signs", "sign", "approve", "approves", "board", "cfo", "superintendent"],
}


def _stem(w):
    for suf in ("ing", "ed", "es", "s", "e"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def parse(q):
    phrases = [p.lower() for p in re.findall(r'"([^"]+)"', q)]
    rest = re.sub(r'"[^"]+"', " ", q).lower()
    words = [w for w in re.findall(r"[a-z0-9$][a-z0-9'$-]*", rest) if w not in STOP]
    ideas = [(w, WIDEN.get(w, [w])) for w in words]
    return phrases, ideas


def _hits_idea(text, idea):
    low = text.lower()
    toks = {_stem(t) for t in re.findall(r"[a-z0-9]+", low)}
    for alt in idea:
        if " " in alt or not alt.isalnum():
            if alt in low:
                return alt
        elif _stem(alt) in toks:
            return alt
    return None


def search(entries, q, who=None, deal=None, limit=30):
    phrases, ideas = parse(q)
    if not phrases and not ideas:
        return {"query": q, "total": 0, "hits": []}
    hits = []
    for e in entries:
        c = e["call"]
        if c.get("failed") or (deal and c["deal"] != deal):
            continue
        for i, ln in enumerate(e.get("lines", [])):
            ours = ln["who"] in TEAM
            if (who == "customer" and ours) or (who == "team" and not ours):
                continue
            low = ln["text"].lower()
            if any(p not in low for p in phrases):
                continue
            found = [(w, _hits_idea(ln["text"], alts)) for w, alts in ideas]
            matched = [m for _, m in found if m]
            if ideas and not matched:
                continue
            exact = sum(1 for w, m in found if m and _stem(m) == _stem(w))     # the word itself beats a widened one
            score = 3 * len(phrases) + len(matched) + exact + (len(matched) == len(ideas)) * 2
            items = [it["id"] for it in e["items"] if it.get("line") == i]
            hits.append({"call": c["id"], "deal": c["deal"], "title": c["title"], "at": c["at"], "line": i, "t": ln["t"],
                         "who": c["speakers"].get(ln["who"], ln["who"]), "customer": not ours, "text": ln["text"],
                         "matched": sorted(set(matched + phrases)), "score": score, "items": items})
    hits.sort(key=lambda h: (-h["score"], h["at"], h["t"]))
    return {"query": q, "total": len(hits), "hits": hits[:limit]}
