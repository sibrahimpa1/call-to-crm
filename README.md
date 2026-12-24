# Debrief

Debrief turns a recorded sales call into CRM changes, tasks and a follow-up draft, and shows the line of the call behind each one. Claude reads the transcript and proposes. Code checks every proposal, decides who must approve it, and syncs what people accepted to HubSpot, Pipedrive or Salesforce.

**[Open the demo](https://sibrahimpa1.github.io/call-to-crm/)**. The seller, the customers and the calls are made up, and the model outputs are samples, not live Claude answers.

![Reviewing a call: the player and the transcript with quoted lines marked, the CRM changes beside them](docs/screenshots/review.png)

## What it does

- **Reviews a call next to its evidence.** Every proposal quotes the call. Click it and the player and transcript move to that moment. A quote that isn't in the call, an amount nobody said, a vague date or a skipped stage blocks the proposal.
- **Follows promises across calls.** Each promise either side made is kept, asked for again, moved, overdue or open, with the later line that settled it. Prices, dates and budgets that changed between calls are shown with both quotes.
- **Maps the buying group.** Who signs, who sponsors, who has only been named, and whom to ask for an introduction. A gap becomes one task.
- **Compares the forecast with the calls.** Six checks per deal sit next to the rep's and the manager's own call. Try a failing check as passed to see what it would change; nothing is saved.
- **Prepares the next call.** The question you put off, what you owe, what they owe, the price and date the CRM has wrong, the rival, who is missing. In the order to raise them, each with its quote; print it or copy it into the invite.
- **Undoes.** The last ten steps of a review can be taken back until it is synced. Accepting everything without problems is one step.

![The brief for the next call: what to open with, then answers, promises, facts to confirm and people to bring in](docs/screenshots/next-call.png)

![A deal across its calls: promises on a timeline, changed facts and the buying group](docs/screenshots/deals.png)

![The quarter as the reps call it and as the calls support it](docs/screenshots/forecast.png)

![Overview: what the CRM says against what the calls say, and what needs a person](docs/screenshots/overview.png)

## Run it

Python 3.9 or newer. No API key is needed.

```bash
pip install -r requirements.txt
python -m debrief demo          # proposals, checks and a sync in the terminal
python -m debrief forecast      # what the reps commit and what the calls back
python -m debrief eval          # planted mistakes that must be caught
python -m debrief site          # rebuild the demo page
python -m pytest -q             # also uses Node.js, to compare the browser's rules with Python; with Playwright installed, the page too
```

The service, with the demo's sign-in by header:

```bash
DEBRIEF_DEMO=1 DEBRIEF_SERVICE=1 uvicorn debrief.api:app --reload
```

Or the API and the worker in containers, with real keys:

```bash
docker compose up
docker compose exec debrief python -m debrief key lin    # the first API key, shown once
```

Without `DEBRIEF_DEMO=1` every request needs an `X-API-Key`, webhook secrets come from the environment and `/docs` is off. `.env.example` lists the variables.

## How it is built

| Part | Where |
|---|---|
| Checks on proposals: evidence, dates, owners, stages, conflicts, emails | `debrief/rules.py`, `debrief/transcript.py` |
| Promises, facts, buying group, forecast | `debrief/deals.py` |
| The brief for the next call | `debrief/brief.py` |
| Deal risk and search | `debrief/risk.py`, `debrief/search.py` |
| Review states, undo and the sync | `debrief/desk.py`, `debrief/service.py` |
| Zoom, Google Meet, Gong and Fireflies formats; CRM field mappings | `debrief/sources.py`, `debrief/crms.py` |
| HTTP API and the worker | `debrief/api.py`, `debrief/__main__.py` |
| Storage, jobs, keys, audit, outgoing requests | `debrief/platform/` |
| The page, with the browser's copy of the rules | `web/` |

- **Code decides, the model drafts.** The model returns proposals with quotes. Whether a promise was kept or a deal counts as Commit is a rule you can read and test.
- **One set of answers.** The page runs a JavaScript copy of the rules, risk, search, promises, forecast and brief. A test runs both copies on the same cases and requires the same results.
- **Redaction comes first.** Phone, card and bank numbers and email addresses are removed before the transcript goes to the model, and only the redacted text is stored.
- **A sync can be repeated.** Each write has an idempotency key and is read back. If someone changed the field in the CRM after the review, the sync stops and asks. Email is only ever saved as a draft.
- **Two processes, one database.** Each operation is one SQLite transaction that starts from what the other process saved. Jobs carry a lease, so a crashed worker's job is picked up again.
- **Requests are checked at the edge.** Zoom and Fireflies signatures, Google's signed Pub/Sub token, body size, rate limits and stale versions (`If-Match`). Outgoing webhooks go only to public https addresses, checked again at delivery.

| Role | Can do |
|---|---|
| Rep | Review and sync their own deals; read calls they were on |
| Sales manager | The same on every deal, approve big changes, make their own forecast call, export |
| RevOps admin | Settings, API keys, webhooks, the error queue, export |
| Viewer | Read |

The API is described at `/docs` when the demo mode is on, and at the top of `debrief/api.py`.

## Limits

- The recorders, CRMs, Slack, task tool and mailbox are mocks behind adapters. Requests, mappings and signature checks follow each vendor's API; the network clients are not included, and nothing has been run against a live account.
- `DEBRIEF_LIVE=1` sends redacted transcripts to Claude with the same schemas. The evals cover the sample outputs, not live ones.
- Promises are settled by phrases and people named in later calls, so a promise kept by email stays open until someone marks it. The rules read English only.
- The brief knows what was said on calls. A question answered by email since then still shows, and "I'll check" is recognised by its wording.
- Consent is a gate per call. It does not know regional law.
- SQLite suits one team on one machine.

MIT, see [LICENSE](LICENSE).
