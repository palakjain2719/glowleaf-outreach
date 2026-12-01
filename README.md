# Glowleaf Outreach Desk

**Live app:** https://glowleaf-outreach-beta.vercel.app (no login)

The brand manager uploads one roster. The desk emails every creator their standard fee, negotiates within the approved
maximum, escalates anything off-brief, chases silence once, and sends **one** summary when every invitation is closed,
all inside two hours.

```
INV-001 | CONFIRMED | 13500
INV-002 | CONFIRMED | 11000
INV-003 | ESCALATED | -
INV-004 | DECLINED | -
INV-005 | DECLINED | -
INV-006 | NO_RESPONSE | -
```

## How to test it

**In the browser (2 minutes, no email needed)**
1. Open the app and click **Download the template** (or use `samples/Glowleaf_Demo_Roster.xlsx`).
2. Drop it in the upload box, pick **Sandbox**, click **Check file and send offers**. Six offers are created.
3. Click a creator and type their reply with **Reply as …**, e.g. `I need 25k`, `Fine, 14k works`,
   `Yes but I need exclusivity`, `Please don't email me again`, `Hmm, not sure`.
4. Click **Skip ahead 40 min** twice: silent creators get one reminder, then close as `NO_RESPONSE`.
5. The **Summary** box shows the final lines; the same text is what the manager is emailed.

**With real email (the default once Gmail is connected, as it is on the live app)**: put your own addresses in the
roster (creator email and manager email), upload in **Live** mode, and reply from the creator inbox. Offers, counters and
confirmations come back in the same thread; the manager inbox gets `ESCALATION [INV-xxx]` and `Creator outreach summary`.
First emails from a new sender can land in Spam.

**Bad files:** `samples/bad_missing_invitations_sheet.xlsx` and `samples/bad_three_problems.xlsx` are rejected with every
problem listed by row, and nobody is emailed.

**From a script:**
```bash
curl -F "file=@samples/Glowleaf_Demo_Roster.xlsx" -F mode=sandbox https://glowleaf-outreach-beta.vercel.app/api/upload
curl -X POST -H "Content-Type: application/json" -d '{"invite_id":"INV-001","text":"I need 18000"}' \
     https://glowleaf-outreach-beta.vercel.app/api/campaigns/<id>/reply
curl https://glowleaf-outreach-beta.vercel.app/api/campaigns/<id>/summary
```

## Component map

```mermaid
flowchart LR
  subgraph T[Trigger]
    M[Brand manager<br/>uploads roster]
  end
  subgraph I[Input]
    R[roster.py<br/>read + check every row]
  end
  subgraph C[Context]
    X[Fee on the table, approved max,<br/>brief, reply minus quoted text]
  end
  subgraph P[Processing]
    V[reader.py checks the AI:<br/>fee must be in the reply,<br/>opt-out wins, term safety net]
    RU[rules.py<br/>decides every outcome]
    TM[Timers: 1 reminder,<br/>NO_RESPONSE, 2-hour stop]
  end
  subgraph A[AI]
    G[Gemini reads the reply:<br/>intent, fee, extra terms]
  end
  subgraph O[Output]
    E[Fixed email templates<br/>via Gmail]
    S[Creator outreach summary]
  end
  H{{Human gate:<br/>manager decides escalations}}
  M --> R -->|bad file: list problems,<br/>email manager, send nothing| M
  R -->|sound| E
  E -->|creator replies| X --> G --> V --> RU
  RU --> E
  RU -->|exclusivity / ad usage / off-brief| H
  TM --> E
  RU -->|all closed| S --> M
```

## The rules (code, not the AI, decides every one)

| Creator does | Desk does | Ends as |
|---|---|---|
| Says yes | Confirms at the fee on the table | CONFIRMED |
| Names a fee up to their max | Agrees | CONFIRMED at that fee |
| Names a fee above max (first time) | Offers the max once, as final. Follower counts and rival offers change nothing | waits |
| Still above max | Polite no | DECLINED |
| Asks for exclusivity, ad usage, deadline/deliverable/payment changes the brief doesn't cover | Neither agrees nor refuses; tells the creator the manager will reply; emails the manager `ESCALATION [INV-xxx]` | ESCALATED |
| Unclear | Asks once | waits; unclear again → DECLINED |
| No | Short thank-you | DECLINED |
| "Don't email me" | Never emails them again, in this or any later campaign | DECLINED |
| Silent | One reminder after 40 min, closed 40 min later; hard stop at 115 min | NO_RESPONSE |

Every creator email's subject starts with the invite ID, as the brief asks:
`[INV-xxx] Glowleaf collaboration for <product>`. Escalations use exactly `ESCALATION [INV-xxx]`; the wrap-up uses
exactly `Creator outreach summary`, one line per invitation.

**Bad file** (missing sheet or column, creator not on the list, creator with no or invalid email, invitation with no
manager email, duplicate IDs, standard fee above max, non-numeric fees, blank fields): every problem is listed by
sheet and row, the manager(s) in the file get the same list by email, and **nothing goes to creators**.

## How it works

| Stage | What happens | Where |
|---|---|---|
| Trigger | Manager uploads the roster (web page or `POST /api/upload`) | `api/index.py` |
| Input | Workbook read; headers matched loosely; every row checked | `glowleaf/roster.py` |
| Context | For each reply: fee on the table, approved max, the brief (product, deliverables, deadline), the reply minus quoted text | `glowleaf/engine.py` |
| Processing | Code checks the AI's reading: fee must be written in the reply, opt-out always wins, ad-usage/exclusivity safety net, terms the brief already covers are not escalated | `glowleaf/reader.py`, `glowleaf/rules.py` |
| AI | Gemini classifies the reply (accept / counter / decline / opt-out / unclear / auto-reply), extracts the fee and any extra terms. Without a key, a rule reader does the same job | `glowleaf/reader.py` |
| Output | Fixed email templates (the AI never writes an email), sent through Gmail in the creator's thread; escalations and one summary to the manager | `glowleaf/emails.py`, `glowleaf/mailer.py` |
| Human gate | The manager decides every escalation; nothing off-brief is ever agreed for them | `ESCALATION [INV-xxx]` email |

The loop (`engine.tick`) pulls new Gmail replies, applies the rules, fires timers, and sends the summary when all
invitations are closed. It runs every 5 minutes from GitHub Actions, whenever the page is open, and daily from Vercel cron.
A per-campaign lease in Postgres stops two ticks from sending the same email twice.

**Modes.** *Sandbox* keeps every email in the app; you type the creator's reply ("Reply as …") and can
skip the clock ahead. *Live* (the default once Gmail is connected) sends from the connected Gmail and reads the
creators' real replies, so the whole negotiation runs email to email. Set `LIVE_NEEDS_KEY=1` to keep live mode for the
operator only (`/?key=<OPERATOR_KEY>`). Typed replies are refused on
live campaigns, so nobody can answer for a creator. Same rules, same emails in both modes.

**Inbox copies (Resend).** With `RESEND_API_KEY` and `DEMO_INBOX` set, the operator can tick "Also send a real copy of
every email to my inbox" on a sandbox upload: every offer, counter, `ESCALATION [INV-xxx]` and summary is also delivered
to `DEMO_INBOX`, marked with who it was meant for. Without a verified domain Resend can only deliver to the account
owner's own address and cannot receive replies, so this is for demos and checks, not for reaching creators.

## API (for scripts)

| Call | Does |
|---|---|
| `POST /api/upload` (multipart, field `file`; optional `mode=sandbox\|live`, `key` for live) | Checks the roster; if sound, sends the offers. Always HTTP 200 with JSON: `ok`, `id`, `status`, `errors`, `invites`, `summary` |
| `GET /api/campaigns/{id}` | Moves the campaign forward and returns its state |
| `POST /api/campaigns/{id}/reply` `{"invite_id","text"}` | Sandbox only: a creator reply typed in |
| `GET /api/campaigns/{id}/summary` | The summary lines as plain text |
| `POST /api/campaigns/{id}/advance` `{"minutes"}` | Sandbox only: move the clock |
| `GET /api/template` | The roster template |
| `GET /api/health` | Gmail / AI status and timers |

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q          # 117 tests, offline
.venv/bin/python scripts/sweep.py      # 53 roster layouts and broken files
.venv/bin/python scripts/sweep.py --url https://glowleaf-outreach-beta.vercel.app   # same, against a deployment
.venv/bin/uvicorn api.index:app --port 8765
```

Without any keys it runs in sandbox mode with files under `data/`. Sample rosters are in `samples/`.

### Deploy (Vercel)

1. Supabase: run `supabase_schema.sql`; set `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`.
2. Google Cloud: an OAuth client (Web), Gmail API enabled, redirect `https://<app>/api/google/callback`; set
   `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`. Publish the consent screen (in "Testing", tokens expire after 7 days).
3. Set `LLM_API_KEY` (Gemini), `OPERATOR_KEY`, `PUBLIC_URL` (and `SUPABASE_TABLE` / `COLLECTION_PREFIX` to share an existing table).
4. Open `https://<app>/api/google/connect?key=<OPERATOR_KEY>` once to connect the sending Gmail.
5. `.github/workflows/tick.yml` calls `/api/cron/tick` every 5 minutes. The tick is open on purpose: it is safe to repeat.

See `docs/reply-playbook.md` for every kind of creator reply and the exact email the desk sends back
(regenerate with `python scripts/playbook.py`), and `docs/lessons.md` for what we learned from reviewing another build.
