"""Mock connectors with the behaviour of the real ones that matters: a HubSpot-style CRM
that rate-limits and honours idempotency keys, a task tool, and a mailbox that can only
save drafts. Swap these for the real APIs; nothing else changes."""
import copy


class RateLimited(Exception):
    pass


class MockCRM:
    def __init__(self, deals, fail_first_patch=False):
        self.deals = copy.deepcopy(deals)
        self.notes = []
        self.seen = {}           # idempotency key -> result
        self.fail_next = fail_first_patch
        self.calls = 0

    def get(self, deal_id):
        return copy.deepcopy(self.deals[deal_id])

    def patch(self, deal_id, fields, key, by, at):
        self.calls += 1
        if key in self.seen:
            return self.seen[key]
        if self.fail_next:
            self.fail_next = False
            raise RateLimited("429 Too Many Requests: retry after 2s")
        d = self.deals[deal_id]
        for f, v in fields.items():
            d.setdefault("history", []).append({"field": f, "from": d.get(f), "to": v, "by": by, "at": at})
            d[f] = v
        self.seen[key] = {"ok": True, "deal": deal_id, "fields": sorted(fields)}
        return self.seen[key]

    def add_note(self, deal_id, text, key):
        if key in self.seen:
            return self.seen[key]
        self.notes.append({"deal": deal_id, "text": text})
        self.seen[key] = {"ok": True, "note": len(self.notes)}
        return self.seen[key]


class MockTasks:
    def __init__(self):
        self.tasks, self.seen = [], {}

    def create(self, title, owner, due, key):
        if key in self.seen:
            return self.seen[key]
        self.tasks.append({"id": f"T-{len(self.tasks) + 1:03d}", "title": title, "owner": owner, "due": due})
        self.seen[key] = self.tasks[-1]
        return self.tasks[-1]


class MockMail:
    """Drafts only. There is no send method, on purpose: a person sends from their own inbox."""
    def __init__(self):
        self.drafts, self.seen = [], {}

    def save_draft(self, to, subject, body, key):
        if key in self.seen:
            return self.seen[key]
        self.drafts.append({"id": f"DR-{len(self.drafts) + 1:03d}", "to": to, "subject": subject, "body": body})
        self.seen[key] = self.drafts[-1]
        return self.drafts[-1]
