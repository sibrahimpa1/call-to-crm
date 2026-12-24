# Debrief: meeting and call intelligence to HubSpot, Pipedrive or Salesforce

Debrief turns a recorded sales call (from Zoom, Google Meet, Gong or Fireflies) into what a rep would otherwise type up by hand: changes to the deal in the CRM, tasks with owners and due dates, what the customer promised, and a follow-up email. Claude reads the call and proposes. Code checks every proposal against the call before anyone can approve it. Each item must quote a line that is really in the transcript, amounts must have been said, spoken dates are turned into real dates, and owners come from who made the promise. The pipeline's rules decide who signs off. The rep reviews, the sales manager approves big changes, and the sync writes to the CRM with an idempotency key and reads the deal back. The email is only ever saved as a draft.

**Live demo: https://sibrahimpa1.github.io/call-to-crm/**

The demo is a made-up seller, Ledgerline (accounts-receivable software), and a week of calls for its rep Maya Chen. Switch between Maya and her manager Tom at the top right; a short tour starts on the first visit (or "Take the tour" under the search bar). You can:
- open a call and click any proposal to jump to the line it quotes, or click a line to see what it backs;
- accept the clean proposals in one go, then deal with the rest: a task backed by a quote that isn't in the call, a close date from "by the middle of next year", an amount nobody said, Closed Won without the customer agreeing;
- edit a value or the email and see it re-checked at once;
- choose between the call and the CRM when someone changed the deal after the call;
- send a big amount change to Tom and approve it as Tom;
- sync a call and watch the steps: a rate limit and a retry with the same key, the read-back, tasks, the call note and the draft;
- under Deals, see which deals are slipping and why: a competitor named on the call, a close date that moved, a signer nobody has met, a customer promise that's due, follow-ups nobody synced. Each signal quotes the line behind it and says what usually moves it, and the scores change as you review calls;
- type a question in the bar at the top (competitor, budget, "sign before") and get the lines that answer it from every call, from the customer or from us, each one a click from that moment in the call;
- drag the manager threshold under Rules and see which open changes would go to Tom before you apply it; edit the list of promises that need approval, and every open call is re-checked;
- under Sources, see the same lines as each platform sends them and why three calls never reached the model (an internal meeting, no recording notice with a stranger on the line, a recording deleted before its transcript arrived);
- under CRM sync, see one review written to HubSpot, Pipedrive or Salesforce through one mapping table, with the exact requests each makes;
- under Admin, see the Slack alerts and Monday digest, signed outgoing webhooks (one retried), incoming webhooks handled once, API keys, settings with their limits, CSV exports, the background jobs, the error queue, who may do what and the hash-chained audit trail.

![Deals at risk: scores from every call and the CRM, each signal with the line behind it and a next step](docs/screenshots/deals.png)

## What it does

- **Evidence or it doesn't count.** Every proposal quotes the call. Code looks the quote up in the transcript (at least four words, normalised), and a proposal without one is blocked: the model may have made it up. Clicking a proposal shows the line; the call timeline marks every quoted moment.
- **Owners from who said it.** If a customer says "I'll send you a sample export", that is tracked as waiting on the customer and goes into the CRM note, not onto the rep's task list. "I'll ask Priya to write that up" stays with Priya.
- **Dates worked out by code.** The model passes the phrase ("by Wednesday", "Tuesday next week", "before the end of January", "the week of the 8th"); code turns it into a date relative to the call. Vague phrases ("by the middle of next year") are blocked until a person picks a date.
- **Deal rules.** Amounts must have been said on the call. A deal moves one stage per call. Proposal needs an amount and a close date. Closed Won needs the customer agreeing on the call and the manager. Amount changes of 20% or more go to the manager (a setting).
- **Conflicts with the CRM.** If someone changed a field after the call, Debrief shows who and when, and asks which value to keep.
- **Email that promises only what was agreed.** Prices in the draft must have been said on the call. Promises like a discount or holding last year's rate are blocked if the rep only said she'd check. There is no send: the draft waits in the rep's mailbox.
- **Redaction first.** Phone numbers, card numbers and email addresses are removed before the transcript goes to the model.
- **Sync you can retry.** CRM, tasks, note and draft are written with idempotency keys, so a retry after a rate limit writes nothing twice; the deal is read back and compared field by field.
- **Talk metrics.** Talk share, questions asked and the longest stretch, from the transcript.
- **Deal risk watch.** Every morning code reads each deal's calls and CRM record and scores the signals that predict a slip (competitor, price pressure, a close date pushed two weeks or more, a smaller amount, a signer who was never on a call, one contact on a deal of $20,000 or more, a customer promise that's due, our follow-ups past due, no call for a week). Each signal carries its quote and a next step. A new risk is posted to Slack and sent as a `deal.at_risk` webhook once; the same risk the next day is not repeated. On Mondays each rep gets a digest of what is waiting.
- **Promises across calls.** Every promise either side made, and what became of it: kept, asked for again, moved, overdue or open, each with the later line that settled it. A person can mark one by hand and take that back.
- **The buying group.** Who signs, sponsors, evaluates or uses it, who has only been named, and who to ask for an introduction. A gap becomes one task for the deal's owner.
- **A forecast the calls can back.** Six checks per deal (price said, a customer date inside the quarter, the signer on a call, a yes on the last call, our promises kept, no rival) next to the rep's own call, with a what-if and the manager's call with a reason.
- **Undo.** The last ten steps of a review can be taken back until it is synced; accepting everything at once is one step, and a change already waiting for the manager is withdrawn.
- **Ask the calls.** Search every redacted transcript by word or "exact phrase", for the customer's lines or ours, on one deal or all. A few sales words widen to what people say (price finds cost, rate and budget). The browser runs the same search and risk code, and the parity test holds them to the Python answers.

## Run it

```bash
python -m debrief demo          # every call's proposals and checks, then a sync, then the evals
python -m debrief eval          # planted mistakes, risk signals and search answers that must hold, and the guardrails
python -m debrief service-demo  # the service's week: arrivals, reviews, syncs, the risk watch, alerts and webhooks
python -m debrief worker --once # one tick of the worker (risk watch daily, digest on Mondays, due jobs)
python -m debrief site          # rebuild the live demo
pip install -r requirements.txt && python -m pytest -q
```

Python 3.9+ with the standard library. The tests also use Node.js, to check that the browser's copy of the rules gives the same answers as Python. No API key is needed: Claude's outputs are recorded in `debrief/recorded.json`. With `DEBRIEF_LIVE=1` and `ANTHROPIC_API_KEY`, `desk.extract` asks Claude for the same JSON (schema in `debrief/schema.json`) from the redacted transcript, and every check stays the same. To connect real systems, replace the mocks in `debrief/connectors.py` and the adapter mocks in `debrief/service.py` with the recorder and CRM clients; the variables each one needs are in `.env.example` and on the Admin page.

## Sources

| Platform | How a call arrives | Format Debrief parses | Check before anything runs |
|---|---|---|---|
| Zoom | `recording.completed`, then `recording.transcript_completed` webhooks | WebVTT, "Name: text" cues | `x-zm-signature` (v0 HMAC-SHA256 of `v0:{timestamp}:{body}`), plus the plainToken URL validation |
| Google Meet | Workspace Events on Pub/Sub (push) | Meet REST `transcriptEntries` tied to participants | Pub/Sub bearer token: RS256 signature, audience, sender and expiry |
| Gong | Polled: `/v2/calls/transcript` and `/v2/calls/extensive` | Monologues per `speakerId`, parties marked Internal or External | API key pair |
| Fireflies | Webhook, then the GraphQL `transcript` query | Sentences with speaker names | `x-hub-signature` (HMAC-SHA256 of the body) |

All four become one shape (seconds, speaker, text). Speakers are matched to the team and the deal's contacts by email first, then by name; a speaker who matches no one is kept as unknown and flagged, never guessed. Before the model sees a transcript, code stops it if it is empty, if only the team spoke (internal meetings never reach the CRM), or if no one said the call was recorded in the first minute and the recorder showed no notice: the rep then confirms consent before it is processed.

## CRMs

The same approved changes go to HubSpot, Pipedrive or Salesforce. One table per CRM maps Debrief's fields (stage, amount, close date, next step, competitor, decision maker) to the CRM's API names and the pipeline's stage ids, including custom fields (`Competitor__c` in Salesforce, hashed keys in Pipedrive). A field with no mapping is refused before the sync starts, so a deal is never half-written. After the write, the deal is read back through the same mapping and compared field by field. The CRM is a setting the RevOps admin changes.

## The service

`DEBRIEF_SERVICE=1` runs the same desk as a FastAPI service with a SQLite store (`DEBRIEF_DB`), background jobs and roles; `python -m debrief worker` runs the scheduled work. Each recording becomes a `recording.ingest` job and each sync a `crm.sync` job, keyed so a repeated webhook does nothing twice. Failures retry with backoff (a transcript that isn't ready yet, a CRM 502); a job that can't succeed (a deleted recording) goes to the error queue, where RevOps retries or drops it. Every action is in a hash-chained audit trail, and logs are structured JSON.

- **Reviews survive a restart.** Every proposal, edit and decision is saved after each change and loaded back on start. Changes take `If-Match` with the call's version; a stale one answers 409.
- **Incoming webhooks** are checked by signature, Zoom's timestamp must be within a window (five minutes by default), and each event id is handled once.
- **Outgoing webhooks** (`call.ready`, `item.awaiting_manager`, `sync.done`, `deal.at_risk`) are signed: `X-Debrief-Signature` is HMAC-SHA256 of `timestamp.body` with the subscription's secret, and deliveries retry.
- **The API and the worker share one database safely.** Every operation is one transaction that first loads what the other process saved. A job carries a lease: if its worker dies, another picks it up, and what the first one wrote was rolled back.
- **The sync never overwrites someone else's change.** If a field moved in the CRM after the review, the sync stops, the proposal opens again as a conflict and the owner is told.
- **Outgoing webhook URLs** must be https to a public host. At delivery the host is resolved once, every answer must be a public address, and the connection goes to that address; redirects are not followed.
- **API keys** are made by RevOps, shown once, stored as a hash and revocable; each acts as one person. Every caller has a rate limit (429 with `Retry-After`).
- **Settings have limits** (the manager threshold 5 to 100%, the webhook window, attempts, rate), and changing the threshold re-checks every open call; `GET /api/settings/preview/manager-threshold?pct=` shows the effect first.
- **Migrations** are ordered and recorded; **exports** (calls, proposals, risks, audit) are CSV for the sales manager and RevOps, and each one is audited.

| Role | Review and sync calls | Approve big changes | Confirm consent | Error queue | Settings | Read |
|---|---|---|---|---|---|---|
| Rep (own deals only) | yes | | yes | | | own deals and calls they were on |
| Sales manager | yes | yes | yes | | | yes |
| RevOps admin | | | | yes | yes, plus keys and webhooks | yes |
| Viewer | | | | | | yes |

The sales manager and RevOps can run the risk watch by hand and export CSV.

| Endpoint | What it does |
|---|---|
| `POST /api/sources/{zoom,meet,fireflies}/events` | Signed webhook from the recorder |
| `POST /api/sources/gong/poll/{call}` | Fetch a call from Gong |
| `GET /api/calls?status=&deal=&q=&limit=&offset=` | Calls, filtered and paged |
| `GET /api/calls/{id}` | The call, its transcript, proposals and version (for `If-Match`) |
| `POST /api/calls/{id}/consent` | The rep confirms the customer knew the call was recorded |
| `POST /api/calls/{id}/accept-clean` | Accept every proposal with no problems |
| `POST /api/items/{id}/{accept,reject}`, `PATCH /api/items/{id}` | Decide or edit a proposal (owner checked, edits re-checked; big changes need the Sales manager) |
| `POST /api/items/{id}/conflict` | Keep the call's value or the CRM's |
| `POST /api/calls/{id}/sync` | Queue the CRM sync |
| `POST /api/calls/{id}/undo` | Take back your last step on a review |
| `GET /api/deals/{id}`, `PUT /api/deals/{id}/{call,role}`, `POST /api/deals/{id}/task`, `PUT /api/promises/{id}` | A deal across its calls: promises, changed facts, buying group, forecast call |
| `GET /api/forecast?assume=D-204:yes` | The quarter as called and as the calls back it, with a what-if |
| `GET /api/search?q=&speaker=&deal=` | What was said, across every call |
| `GET /api/risks`, `POST /api/risks/run` | The deal risk watch |
| `GET /api/settings/preview/manager-threshold?pct=`, `PUT /api/settings/{key}` | What-if, then the change |
| `GET /api/errors`, `POST /api/errors/{job}/{retry,drop}` | The error queue |
| `GET/POST /api/webhooks`, `DELETE /api/webhooks/{id}` | Outgoing webhook subscriptions |
| `POST /api/keys`, `DELETE /api/keys/{id}` | API keys |
| `GET /api/export/{calls,proposals,risks,audit}.csv` | Exports |
| `GET /api/audit`, `GET /api/logs` | Audit trail and recent logs (not for reps) |
| `GET /api/health`, `GET /api/ready` | Is it up; is the database writable and the worker alive |

Callers send `X-API-Key`. The first key comes from the command line: `python -m debrief key lin`. Only `DEBRIEF_DEMO=1` turns on the `X-User` header, the published demo secrets and `/docs`.

```bash
pip install -r requirements.txt
DEBRIEF_DEMO=1 DEBRIEF_SERVICE=1 uvicorn debrief.api:app --reload
docker compose up    # the API on 127.0.0.1:8002 and the worker
docker compose exec debrief python -m debrief key lin
```

## How it works

| Part | File | What it decides |
|---|---|---|
| Transcript | `debrief/transcript.py` | Redaction, finding the line a quote came from, money said on the call, talk metrics |
| Rules | `debrief/rules.py` | Date phrases to dates, owners, evidence, deal rules, conflicts, email checks, who must approve |
| Desk | `debrief/desk.py` | Proposal states, accept, reject, edit (re-checked), conflict choices, manager approval, the sync with retry and read-back |
| Sources | `debrief/sources.py` | Each platform's format, speaker matching, the consent and internal-meeting gates, webhook signatures |
| CRMs | `debrief/crms.py` | Field and stage mappings for HubSpot, Pipedrive and Salesforce, the requests one sync makes |
| Risk | `debrief/risk.py` | The signals that predict a slipping deal, their weights, quotes and next steps |
| Search | `debrief/search.py` | Ask the calls: words, phrases, widened sales words, customer or team lines |
| Service | `debrief/service.py`, `debrief/api.py` | Saved reviews, If-Match, jobs, retries, error queue, roles, risk watch, digest, webhooks in and out, keys, rate limits, exports and the HTTP API |
| Platform | `debrief/platform/` | Store, jobs, roles, audit chain, structured logs and adapter mocks |
| Connectors | `debrief/connectors.py` | Mock CRM (rate limit, idempotency keys), task tool, mailbox with drafts only |
| Evals | `debrief/evals.py` | Mistakes planted in the recorded outputs, each of which must be caught, no false alarms on clean proposals, risk signals each deal must and must not raise, questions with a known answer, nothing redacted findable, and the workflow guardrails |
| Browser rules | `web/rules.js` | The checks, the search and the risk score the browser runs; `tests/test_parity.py` requires the same results as Python |

## Design choices

- **Code decides, Claude drafts.** Claude is good at reading a messy call. Whether a change is backed by the call, what a date means, who owns a task and who must approve are decided by code that can be tested.
- **Review where the evidence is.** The transcript and the proposals sit side by side, and every proposal is one click from the line it quotes. Problems are written as what's wrong and what to do, not as error codes.
- **Fast for the clean cases.** Most proposals have no problems; one button accepts them, and the rep's attention goes to the few that need it.
- **Nothing half-approved reaches the CRM.** A call syncs only when every proposal is decided, and anything the manager must approve is waiting for him.
- **Risk you can argue with.** A score is a sum of named signals, each with the quote or CRM fact behind it, not a number from a model. A rep can see why a deal is red and what would turn it.

## Screenshots

| | |
|---|---|
| ![The week: calls by day with their review state and deal risk](docs/screenshots/week.png) | ![Ask the calls: what customers said about competitors, across every call](docs/screenshots/ask.png) |
| ![Reviewing a call: transcript and timeline on the left, proposals with their checks on the right](docs/screenshots/review.png) | ![A synced call: retry, read-back, tasks, note and the draft](docs/screenshots/synced.png) |
| ![Sources: where each call came from and why some never reached the model](docs/screenshots/sources.png) | ![CRM sync: one review, three CRMs, the requests each makes](docs/screenshots/crm.png) |
| ![Admin: alerts, webhooks in and out, API keys, settings with limits and exports](docs/screenshots/admin.png) | ![Rules: the manager threshold with a what-if, gated promises and connectors](docs/screenshots/rules.png) |
| ![The manager's approval queue, with the line from the call](docs/screenshots/approvals.png) | ![Evals: planted mistakes that must be caught](docs/screenshots/evals.png) |

## License

MIT, see [LICENSE](LICENSE). All people, companies and calls are made up.
