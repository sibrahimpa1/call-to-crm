# Debrief: meeting and call intelligence to HubSpot, Pipedrive or Salesforce

Debrief turns a recorded sales call (from Zoom, Google Meet, Gong or Fireflies) into what a rep would otherwise type up by hand: changes to the deal in the CRM, tasks with owners and due dates, what the customer promised, and a follow-up email. Claude reads the call and proposes. Code checks every proposal against the call before anyone can approve it. Each item must quote a line that is really in the transcript, amounts must have been said, spoken dates are turned into real dates, and owners come from who made the promise. The pipeline's rules decide who signs off. The rep reviews, the sales manager approves big changes, and the sync writes to the CRM with an idempotency key and reads the deal back. The email is only ever saved as a draft.

**Live demo: https://sibrahimpa1.github.io/call-to-crm/**

The demo is a made-up seller, Ledgerline (accounts-receivable software), and a week of calls for its rep Maya Chen. Switch between Maya and her manager Tom at the top right. You can:
- open a call and click any proposal to jump to the line it quotes, or click a line to see what it backs;
- accept the clean proposals in one go, then deal with the rest: a task backed by a quote that isn't in the call, a close date from "by the middle of next year", an amount nobody said, Closed Won without the customer agreeing;
- edit a value or the email and see it re-checked at once;
- choose between the call and the CRM when someone changed the deal after the call;
- send a big amount change to Tom and approve it as Tom;
- sync a call and watch the steps: a rate limit and a retry with the same key, the read-back, tasks, the call note and the draft;
- change the manager threshold or the list of promises that need approval under Rules, and every open call is re-checked;
- under Sources, see the same lines as each platform sends them and why three calls never reached the model (an internal meeting, no recording notice with a stranger on the line, a recording deleted before its transcript arrived);
- under CRM sync, see one review written to HubSpot, Pipedrive or Salesforce through one mapping table, with the exact requests each makes;
- under Admin, see the background jobs, the retries, the error queue, who may do what and the hash-chained audit trail.

![The week: calls by day with their review state, follow-ups the team owes and what customers promised](docs/screenshots/week.png)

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

## Run it

```bash
python -m debrief demo    # every call's proposals and checks, then a sync, then the evals
python -m debrief eval    # planted mistakes that must be caught, and the workflow guardrails
python -m debrief site    # rebuild the live demo
pip install -r requirements.txt && python -m pytest -q
```

Python 3.9+ with the standard library. The tests also use Node.js, to check that the browser's copy of the rules gives the same answers as Python. No API key is needed: Claude's outputs are recorded in `debrief/recorded.json`. With `DEBRIEF_LIVE=1` and `ANTHROPIC_API_KEY`, `desk.extract` asks Claude for the same JSON (schema in `debrief/schema.json`) from the redacted transcript, and every check stays the same. To connect real systems, replace the mocks in `debrief/connectors.py` and the adapter mocks in `debrief/service.py` with the recorder and CRM clients; the variables each one needs are in `.env.example` and on the Admin page.

## Sources

| Platform | How a call arrives | Format Debrief parses | Check before anything runs |
|---|---|---|---|
| Zoom | `recording.completed`, then `recording.transcript_completed` webhooks | WebVTT, "Name: text" cues | `x-zm-signature` (v0 HMAC-SHA256 of `v0:{timestamp}:{body}`), plus the plainToken URL validation |
| Google Meet | Workspace Events on Pub/Sub (push) | Meet REST `transcriptEntries` tied to participants | Pub/Sub OIDC bearer token |
| Gong | Polled: `/v2/calls/transcript` and `/v2/calls/extensive` | Monologues per `speakerId`, parties marked Internal or External | API key pair |
| Fireflies | Webhook, then the GraphQL `transcript` query | Sentences with speaker names | `x-hub-signature` (HMAC-SHA256 of the body) |

All four become one shape (seconds, speaker, text). Speakers are matched to the team and the deal's contacts by email first, then by name; a speaker who matches no one is kept as unknown and flagged, never guessed. Before the model sees a transcript, code stops it if it is empty, if only the team spoke (internal meetings never reach the CRM), or if no one said the call was recorded in the first minute and the recorder showed no notice: the rep then confirms consent before it is processed.

## CRMs

The same approved changes go to HubSpot, Pipedrive or Salesforce. One table per CRM maps Debrief's fields (stage, amount, close date, next step, competitor, decision maker) to the CRM's API names and the pipeline's stage ids, including custom fields (`Competitor__c` in Salesforce, hashed keys in Pipedrive). A field with no mapping is refused before the sync starts, so a deal is never half-written. After the write, the deal is read back through the same mapping and compared field by field. The CRM is a setting the RevOps admin changes.

## The service

`DEBRIEF_SERVICE=1` runs the same desk as a FastAPI service with a SQLite store (`DEBRIEF_DB`), background jobs and roles. Each recording becomes a `recording.ingest` job and each sync a `crm.sync` job, keyed so a repeated webhook does nothing twice. Failures retry with backoff (a transcript that isn't ready yet, a CRM 502); a job that can't succeed (a deleted recording) goes to the error queue, where RevOps retries or drops it. Every action is in a hash-chained audit trail, and logs are structured JSON.

| Role | Review and sync calls | Approve big changes | Confirm consent | Error queue | Settings | Read |
|---|---|---|---|---|---|---|
| Rep (own deals only) | yes | | yes | | | yes |
| Sales manager | yes | yes | yes | | | yes |
| RevOps admin | | | | yes | yes | yes |
| Viewer | | | | | | yes |

| Endpoint | What it does |
|---|---|
| `POST /api/sources/{zoom,meet,fireflies}/events` | Signed webhook from the recorder |
| `POST /api/sources/gong/poll/{call}` | Fetch a call from Gong |
| `GET /api/calls`, `GET /api/calls/{id}/items` | Calls and their proposals |
| `POST /api/calls/{id}/consent` | The rep confirms the customer knew the call was recorded |
| `POST /api/items/{id}/{accept,reject}` | Decide a proposal (owner checked; big changes need the Sales manager) |
| `POST /api/calls/{id}/sync` | Queue the CRM sync |
| `GET /api/errors`, `POST /api/errors/{job}/{retry,drop}` | The error queue |
| `PUT /api/settings/{key}` | CRM, consent and internal-meeting rules |
| `GET /api/audit`, `GET /api/logs`, `GET /api/health` | Audit trail, recent logs, adapters and job counts |

The caller is named in the `X-User` header in the demo; put your SSO in front of it in production.

```bash
pip install -r requirements.txt
DEBRIEF_SERVICE=1 uvicorn debrief.api:app --reload
docker compose up    # the same, on port 8002, data in ./var
```

## How it works

| Part | File | What it decides |
|---|---|---|
| Transcript | `debrief/transcript.py` | Redaction, finding the line a quote came from, money said on the call, talk metrics |
| Rules | `debrief/rules.py` | Date phrases to dates, owners, evidence, deal rules, conflicts, email checks, who must approve |
| Desk | `debrief/desk.py` | Proposal states, accept, reject, edit (re-checked), conflict choices, manager approval, the sync with retry and read-back |
| Sources | `debrief/sources.py` | Each platform's format, speaker matching, the consent and internal-meeting gates, webhook signatures |
| CRMs | `debrief/crms.py` | Field and stage mappings for HubSpot, Pipedrive and Salesforce, the requests one sync makes |
| Service | `debrief/service.py`, `debrief/api.py` | Jobs, retries, error queue, roles, audit trail and the HTTP API |
| Platform | `debrief/platform/` | Store, jobs, roles, audit chain, structured logs and adapter mocks |
| Connectors | `debrief/connectors.py` | Mock CRM (rate limit, idempotency keys), task tool, mailbox with drafts only |
| Evals | `debrief/evals.py` | Mistakes planted in the recorded outputs, each of which must be caught, no false alarms on clean proposals, and the workflow guardrails |
| Browser rules | `web/rules.js` | The checks that run again when someone edits a proposal; `tests/test_parity.py` requires the same results as `rules.py` |

## Design choices

- **Code decides, Claude drafts.** Claude is good at reading a messy call. Whether a change is backed by the call, what a date means, who owns a task and who must approve are decided by code that can be tested.
- **Review where the evidence is.** The transcript and the proposals sit side by side, and every proposal is one click from the line it quotes. Problems are written as what's wrong and what to do, not as error codes.
- **Fast for the clean cases.** Most proposals have no problems; one button accepts them, and the rep's attention goes to the few that need it.
- **Nothing half-approved reaches the CRM.** A call syncs only when every proposal is decided, and anything the manager must approve is waiting for him.

## Screenshots

| | |
|---|---|
| ![Reviewing a call: transcript and timeline on the left, proposals with their checks on the right](docs/screenshots/review.png) | ![A synced call: retry, read-back, tasks, note and the draft](docs/screenshots/synced.png) |
| ![Sources: where each call came from and why some never reached the model](docs/screenshots/sources.png) | ![CRM sync: one review, three CRMs, the requests each makes](docs/screenshots/crm.png) |
| ![Admin: jobs, retries, the error queue, roles and the audit trail](docs/screenshots/admin.png) | ![Rules: the pipeline, the manager threshold, gated promises and connectors](docs/screenshots/rules.png) |
| ![The manager's approval queue, with the line from the call](docs/screenshots/approvals.png) | ![Evals: planted mistakes that must be caught](docs/screenshots/evals.png) |

## License

MIT, see [LICENSE](LICENSE). All people, companies and calls are made up.
