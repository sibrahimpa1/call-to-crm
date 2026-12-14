"""python -m debrief demo | eval | site | service-demo | worker [--once]"""
import json
import sys

from . import evals, rules
from .data import TEAM
from .desk import Desk

MARK = {"block": "✗", "conflict": "≠", "fixed": "↺", "warn": "!", "info": "·"}


def show(desk, cid):
    e = desk.calls[cid]
    c = e["call"]
    print(f"\n{c['id']}  {c['title']}  ({c['source']}, {c['at']})")
    if e["status"] == "failed":
        print("  no transcript:", c["failed"])
        return
    if e["redacted"]:
        print(f"  removed before the model saw it: {', '.join(r['kind'] for r in e['redacted'])}")
    st = e["stats"]
    print(f"  we talked {st['our_share']}% of the time and asked {st['questions']} questions")
    for it in e["items"]:
        label = {"crm": lambda i: f"{i['field']}: {i['from']} → {i['to']}", "action": lambda i: f"{i['text']} ({rules.name_of(i['owner'] or i['waiting_on'])}, {i['due']})",
                 "email": lambda i: f"email: {i['subject']}"}.get(it["kind"], lambda i: i["text"])(it)
        print(f"  [{it['kind']:<8}] {label}" + ("  (manager)" if it["needs"] == "manager" else ""))
        for p in it["problems"]:
            print(f"      {MARK[p['level']]} {p['text']}")


def demo():
    desk = Desk()
    for cid in desk.calls:
        show(desk, cid)
    print("\nMaya accepts the clean proposals on the Lumen call and syncs:")
    desk.accept_clean("C-105", "maya")
    for s in desk.sync("C-105", "maya")["steps"]:
        print(f"  {'ok ' if s['ok'] else '...'} {s['step']}: {s['detail']}")
    e = evals.run()
    print(f"\nEvals: planted mistakes {'all caught' if all(c['caught'] for c in e['planted']) else 'MISSED'}; "
          f"false alarms: {len(e['false_alarms']) or 'none'}; guardrails {'hold' if all(e['guards'].values()) else 'FAIL'}")
    return 0 if e["ok"] else 1


def main(argv):
    cmd = argv[0] if argv else "demo"
    if cmd == "demo":
        return demo()
    if cmd == "eval":
        r = evals.run()
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 1
    if cmd == "service-demo":
        from .service import demo_run
        svc = demo_run()
        for r in svc.snapshot()["risks"]:
            print(f"{r['company']:<22} {r['level']:<6} {r['score']:>3}  " + "; ".join(s["text"] for s in r["signals"][:2]))
        for m in svc.adapters["slack"].sent:
            print(f"slack {m['channel']}: {m['text'][:110]}")
        print("webhook deliveries:", len(svc.adapters["webhooks"].calls), "audit chain ok:", svc.audit.verify()["ok"])
        return 0
    if cmd == "worker":
        import os
        import time as _t

        from .platform import logs
        from .platform.store import Store
        from .service import Service
        logs.setup()
        svc = Service(Store(os.environ.get("DEBRIEF_DB", "var/debrief.db")))
        while True:
            svc.schedule()
            done = svc.jobs.run_due()
            if "--once" in argv:
                print(json.dumps({"ran": len(done), "jobs": svc.jobs.counts()}))
                return 0
            _t.sleep(30)
    if cmd == "site":
        from . import sitebuild
        print("wrote", sitebuild.build())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
