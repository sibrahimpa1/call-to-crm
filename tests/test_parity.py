"""The browser re-checks edited proposals with web/rules.js. Same cases, same answers as rules.py."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from debrief import rules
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
            for v in said + [12345, 99000]:
                out.append({"kind": "crm", "field": "amount", "value": v, "line": line, "call": call, "deal": deal})
            for s in STAGES + ["Won-ish"]:
                out.append({"kind": "crm", "field": "stage", "value": s, "line": line, "call": call, "deal": deal})
            for d in ("2026-01-01", c["at"][:10], "2027-06-30"):
                out.append({"kind": "crm", "field": "close_date", "value": d, "line": line, "call": call, "deal": deal})
            for n in ("Greg Moss", "Dr. Hale", "Nobody Here"):
                out.append({"kind": "crm", "field": "decision_maker", "value": n, "line": line, "call": call, "deal": deal})
        em = RECORDED[c["id"]]["email"]
        for body in (em["body"], em["body"] + "\nWe can also offer a 10% discount.", em["body"] + " Price: $1,234.", "Short note."):
            for to in (em["to"], em["to"] + ["c-ivy"]):
                out.append({"kind": "email", "email": {"to": to, "subject": em["subject"], "body": body}, "call": call, "deal": deal})
    return out


def python_result(c):
    call = dict(c["call"], id="X", deal="D")
    if c["kind"] == "crm":
        ev = c["call"]["lines"][c["line"]]["text"] if c["line"] is not None else "words that are not in this call at all"
        r = rules.check_crm({"field": c["field"], "value": c["value"], "evidence": ev}, call, call["lines"], dict(c["deal"], history=[]))
        return {"problems": r["problems"], "needs": r["needs"]}
    return {"problems": rules.check_email(c["email"], call, call["lines"], c["deal"])["problems"]}


def test_browser_rules_match_python():
    if not shutil.which("node"):
        pytest.skip("needs node")
    cs = cases()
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
        assert js["problems"] == want["problems"], (c.get("field") or "email", c.get("value"), js, want)
        if "needs" in want:
            assert js["needs"] == want["needs"]
