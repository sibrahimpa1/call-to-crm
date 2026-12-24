"""Where calls come from: Zoom, Google Meet, Gong and Fireflies, each in its own format, turned into
one transcript shape (seconds, speaker key, text) that the rest of Debrief reads.

- Zoom posts `recording.completed` and, later, `recording.transcript_completed`; the transcript is
  a WebVTT file. Webhooks carry `x-zm-signature` (v0=HMAC-SHA256 of "v0:{timestamp}:{body}") and
  Zoom first validates the endpoint with a plainToken challenge.
- Google Meet: the Meet REST API lists transcript entries per conference record, each tied to a
  participant. New records arrive through Workspace Events on Pub/Sub (push, OIDC-signed).
- Gong: /v2/calls/transcript returns monologues per speakerId; /v2/calls/extensive names the
  parties and marks them Internal or External. Polled, not pushed.
- Fireflies: the GraphQL `transcript` query returns sentences with speaker names; its webhook is
  signed with `x-hub-signature` (HMAC-SHA256 of the body).

Speakers are matched to the team and the deal's contacts by email first, then by name. A speaker who
matches no one is kept as "unknown" and flagged, so a proposal can never be owned by a stranger.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re

from .data import CONTACTS, TEAM

SOURCES = ("Zoom", "Google Meet", "Gong", "Fireflies")


def _ts(sec: float) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.000"


def _email(key: str) -> str:
    return (TEAM.get(key) or CONTACTS.get(key) or {}).get("email", "")


# ---------- each platform's format, built from a call (for the demo and the round-trip tests) ----------
def render(call: dict, source: str) -> str:
    lines, names = call["lines"], call["speakers"]
    ends = [ln["t"] for ln in lines[1:]] + [call["duration"] or lines[-1]["t"] + 10] if lines else []
    if source == "Zoom":
        out = ["WEBVTT", ""]
        for k, (ln, end) in enumerate(zip(lines, ends), 1):
            out += [str(k), f"{_ts(ln['t'])} --> {_ts(end)}", f"{names.get(ln['who'], ln['who'])}: {ln['text']}", ""]
        return "\n".join(out)
    if source == "Gong":
        ids = {who: f"{5000 + i}" for i, who in enumerate(names)}
        parties = [{"speakerId": ids[w], "name": n, "emailAddress": _email(w), "affiliation": "Internal" if w in TEAM else "External"} for w, n in names.items()]
        mono = [{"speakerId": ids[ln["who"]], "sentences": [{"start": ln["t"] * 1000, "end": end * 1000, "text": ln["text"]}]} for ln, end in zip(lines, ends)]
        return json.dumps({"parties": parties, "callTranscripts": [{"callId": call["id"], "transcript": mono}]})
    if source == "Fireflies":
        sent = [{"index": i, "speaker_name": names.get(ln["who"], ln["who"]), "start_time": float(ln["t"]), "end_time": float(end), "text": ln["text"]}
                for i, (ln, end) in enumerate(zip(lines, ends))]
        return json.dumps({"data": {"transcript": {"id": call["id"], "title": call["title"], "participants": [_email(w) for w in names if _email(w)],
                                                   "sentences": sent}}})
    if source == "Google Meet":
        pid = {who: f"conferenceRecords/{call['id'].lower()}/participants/p{i + 1}" for i, who in enumerate(names)}
        parts = [{"name": pid[w], "signedinUser": {"displayName": n}} for w, n in names.items()]
        day = call["at"][:10]
        ent = [{"participant": pid[ln["who"]], "text": ln["text"], "startTime": f"{day}T{_ts(ln['t'])[:8]}Z"} for ln in lines]
        return json.dumps({"participants": parts, "transcriptEntries": ent})
    raise KeyError(source)


# ---------- parsing back to one shape ----------
def _sec(ts: str) -> int:
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + int(float(s))


def parse(source: str, raw: str) -> list:
    """Return [{t, name, email, text}] in call order."""
    if source == "Zoom":
        out = []
        for block in re.split(r"\n\s*\n", raw.strip()):
            rows = block.strip().splitlines()
            cue = next((r for r in rows if "-->" in r), None)
            if not cue:
                continue
            text = " ".join(rows[rows.index(cue) + 1:])
            name, _, said = text.partition(": ")
            out.append({"t": _sec(cue.split("-->")[0].strip()), "name": name.strip(), "email": None, "text": said.strip()})
        return out
    d = json.loads(raw)
    if source == "Gong":
        who = {p["speakerId"]: p for p in d["parties"]}
        out = [{"t": s["start"] // 1000, "name": who[m["speakerId"]]["name"], "email": who[m["speakerId"]].get("emailAddress"), "text": s["text"]}
               for m in d["callTranscripts"][0]["transcript"] for s in m["sentences"]]
        return sorted(out, key=lambda x: x["t"])
    if source == "Fireflies":
        return [{"t": int(s["start_time"]), "name": s["speaker_name"], "email": None, "text": s["text"]} for s in d["data"]["transcript"]["sentences"]]
    if source == "Google Meet":
        who = {p["name"]: p["signedinUser"]["displayName"] for p in d["participants"]}
        return [{"t": _sec(e["startTime"][11:19]), "name": who[e["participant"]], "email": None, "text": e["text"]} for e in d["transcriptEntries"]]
    raise KeyError(source)


def match_speakers(rows: list, deal_contacts: list) -> tuple:
    """Speaker keys for every row; unknown speakers are named and flagged, never guessed."""
    people = {k: v for k, v in TEAM.items()} | {k: CONTACTS[k] for k in deal_contacts}
    by_email = {v["email"].lower(): k for k, v in people.items()}
    by_name = {v["name"].lower(): k for k, v in people.items()}
    lines, unknown, speakers = [], [], {}
    for r in rows:
        key = by_email.get((r.get("email") or "").lower()) or by_name.get(r["name"].lower())
        if not key:
            key = "unknown:" + r["name"]
            if r["name"] not in unknown:
                unknown.append(r["name"])
        speakers[key] = r["name"]
        lines.append({"t": r["t"], "who": key, "text": r["text"]})
    return lines, speakers, unknown


# ---------- gates before the model sees anything ----------
NOTICE = re.compile(r"\b(record(ed|ing)?|transcrib(ed|ing))\b", re.I)


def gate(lines: list, meta: dict, settings: dict) -> str | None:
    """Why this transcript must not be processed (yet), or None."""
    if not lines:
        return "no transcript: the recorder captured no audio"
    if settings.get("skip_internal", True) and all(ln["who"] in TEAM for ln in lines):
        return "internal meeting: nothing goes to the CRM"
    if settings.get("require_recording_notice", True) and not meta.get("notice_shown"):
        early = [ln for ln in lines if ln["t"] <= 60]
        if not any(NOTICE.search(ln["text"]) for ln in early):
            return "no recording notice in the first minute: the rep confirms consent first"
    return None


# ---------- webhook signatures ----------
def zoom_signature(secret: str, ts: str, body: bytes) -> str:
    return "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()


def zoom_url_validation(secret: str, plain: str) -> dict:
    return {"plainToken": plain, "encryptedToken": hmac.new(secret.encode(), plain.encode(), hashlib.sha256).hexdigest()}


def fireflies_signature(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode("utf-8", "replace"))     # as bytes: a header may hold any character


def verify(source: str, secret: str, headers: dict, body: bytes) -> bool:
    """Zoom and Fireflies: an HMAC with a shared secret. Google Meet uses a signed token instead (platform/oidc.py)."""
    if not secret:
        return False
    h = {k.lower(): v for k, v in headers.items()}
    if source == "Zoom":
        return _same(zoom_signature(secret, h.get("x-zm-request-timestamp", ""), body), h.get("x-zm-signature", ""))
    if source == "Fireflies":
        return _same(fireflies_signature(secret, body), h.get("x-hub-signature", ""))
    raise KeyError(source)
