# Round 2 audit: gaps against the serious-system bar

Audited 2026-12-14: tests, the offline demo, the service demo week, the API and the live demo.

## What already holds

- Code checks every proposal against the call (evidence, dates, owners, deal rules, email promises), with evals on planted mistakes and a browser copy of the rules kept equal to Python by a parity test.
- Recordings arrive from Zoom, Google Meet, Gong and Fireflies as background jobs keyed per recording, with retries, an error queue and a hash-chained audit log.
- Sync writes with idempotency keys, retries a rate limit and reads the deal back. Email is only ever a draft.
- The review desk has its own look: the week of calls, a call with its quoted lines, approvals.

## Gaps

1. **Review state lives in memory.** The service keeps the desk (proposals, decisions, edits, conflicts) in a Python object. A restart of the API loses every review in progress; only the call's status row is in SQLite.
2. **The demo does more than the API.** The live demo edits a value, an email or a task, accepts the clean proposals in one go and resolves a CRM conflict. The API has no endpoint for edit, accept-clean, conflict or a call's detail.
3. **No way to find anything across calls.** No search over what customers said, no filters or paging on the calls list.
4. **Nothing watches the deal between calls.** Each call is reviewed alone. Nobody is told that a close date keeps slipping, a competitor came up, the champion went quiet or a customer promise is overdue.
5. **No one is notified.** The manager learns about a big change only by opening Approvals; no Slack alert, no outgoing webhook for other systems.
6. **Auth is an `X-User` header** with no API keys and no rate limits.
7. **Webhooks**: Zoom's timestamp is signed but its age is never checked, so a captured request can be replayed later.
8. **Schema**: one list of statements and a single version number, no ordered migrations.
9. **Settings**: the manager threshold (20%) lives in code, and the Rules screen changes it only in the browser. Settings take any value.
10. **No exports** and **no worker** process; jobs run only inside requests and the demo.
11. **UI**: a dark top banner and top-tab navigation like the other demos; no first-run path.

Left out on purpose: workspaces or tenants (one sales team per deployment is how these tools are bought).

## Plan for tonight

1. Ordered migrations, API keys (hashed, shown once, revocable), rate limits, Zoom webhook age window, settings with ranges, the manager threshold as a real setting used by the checks.
2. Review state persisted: every proposal and decision saved in SQLite and loaded back on start; API for call detail, edit (re-checked), accept-clean, conflict; calls list with filters and paging; CSV exports.
3. Deal risk watch (smart): code reads every call and the CRM history of a deal and flags close dates that slipped, competitors mentioned, a single contact, overdue customer promises, a deal with no next meeting booked, each with the line from the call; a daily job raises an alert to Slack and a `deal.at_risk` webhook once per new risk.
4. Ask the calls (smart): search across every redacted transcript and proposal, with phrase and word matching, customer or team lines only, filters by deal, and results that jump to the moment in the call.
5. Outgoing webhooks (`call.ready`, `item.awaiting_manager`, `sync.done`, `deal.at_risk`) signed and retried; a Slack alert to the manager when a change waits for approval; a Monday digest for each rep.
6. Worker command and Compose service; the live demo gets a Deals risk board, Ask the calls, Webhooks and API, and a first-run tour; the banner and top-tab look go.
