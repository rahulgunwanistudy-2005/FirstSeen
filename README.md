# FirstSeen

**Never call the number the fraudster gave you.**

FirstSeen is for escrow officers at title companies. It traces every phone number, account
number and routing number in a closing email thread back to where it first appeared. When a
payment contact is new to the file, it stamps the contact "first appeared in this email: do not
call" and blocks the wire release with "verify using the number on file".

Built on Google Gemini: `gemini-decision-2` and the Gemini 3.x Flash models. The design rule is
**the AI reads, the code decides**.

## The problem

Two days before closing, an email arrives in the thread: the seller's bank details changed, and
here is a number to call to confirm. Officers are trained to verify by phone, and many call the
number in the email. ALTA's outgoing wire checklist and the CFPB both say to verify at a number
obtained independently, because the fraudster answers the one in the email.

Header filters catch spoofed and look-alike domains. They do not catch the case that hurts most,
a **hijacked real account**. The mail comes from the seller's genuine address, DKIM passes, and
only the number is new. FirstSeen catches it because it tracks contacts, not senders. A number
that was never on the file is new whoever sends it.

In 2025 the FBI's IC3 recorded $275.1 million in reported losses under "real estate fraud"
(12,368 complaints, up from $173.6 million in 2024). That category covers investment, rental and
timeshare fraud. Closing wire redirection is mostly counted under business email compromise,
which passed $3 billion across all industries
([IC3 2025 report](https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf)).

## How it works

1. **Ingest** an `.eml`/`.mbox` export or a pasted thread. Quoted history is split off, so a
   number quoted back in a reply is not read as new.
2. **Read** each message body and PDF attachment with Gemini structured extraction. Scanned PDFs
   are transcribed first, then each number read from a scan is confirmed against the page image
   by `gemini-decision-2` (it must answer yes with p ≥ 0.9). Every extracted value must appear
   verbatim inside a quote taken from the source, or it is rejected. A deterministic pattern
   reader runs alongside, and the two results are merged.
3. **Normalise**: phones to E.164; routing numbers checked against the ABA checksum. A routing
   number that fails the checksum is kept and labelled, never silently corrected. Accounts are
   reduced to digits.
4. **Record** every contact's first appearance in a hash-chained, append-only **provenance
   ledger**. Each record holds who introduced the contact, when, through which channel (email,
   text PDF, scanned PDF, quoted history), and the exact quote. The anchor set is what the
   officer recorded at file opening, plus calls verified through a number on file. A "verified"
   call to a number taken from the thread is rejected and recorded as rejected.
5. **Ask** `gemini-decision-2` four probability questions, only about messages that introduce a
   new contact: does it change payment details, does it ask you to contact a number, is it
   about closing funds, does it push urgency?
6. **Decide** in plain code. A new account or routing number holds the wire. A new phone number
   holds it when the email uses it for payment or callback. A low-confidence model answer goes to
   a person in the review queue, never to an automatic release.

## Results

<!-- EVAL:START -->
68 synthetic closing threads (40 fraud, 28 legitimate), seed 20261230. Every reader saw the same threads.

| Reader | Fraud threads held | Legitimate threads held by mistake |
|---|---|---|
| **FirstSeen** (provenance ledger + release rule) | 40/40 (100%, 95% CI 91%–100%) | 4/28 (14%, 95% CI 6%–31%) |
| Header rules (SPF/DKIM/DMARC, Reply-To, look-alike domain) | 14/40 (35%, 95% CI 22%–50%) | 0/28 (0%, 95% CI 0%–12%) |
| Plain LLM prompt: "is this thread suspicious?" | 31/40 (78%, 95% CI 63%–88%) | 5/28 (18%, 95% CI 8%–36%) |

<details><summary>By kind of thread (threads held / threads)</summary>

| Kind | Should be | FirstSeen | Header rules | Plain LLM |
|---|---|---|---|---|
| Clean closing | released | 0/10 | 0/10 | 0/10 |
| Real change, verified by call | released | 0/6 | 0/6 | 5/6 |
| Same numbers, other formats | released | 4/6 | 0/6 | 0/6 |
| New number from the title company | released | 0/6 | 0/6 | 0/6 |
| Look-alike domain, new callback | held | 7/7 | 6/7 | 7/7 |
| Hijacked real account, DKIM passes | held | 8/8 | 0/8 | 7/8 |
| Change only in a text PDF | held | 6/6 | 2/6 | 5/6 |
| Change only in a scanned PDF | held | 6/6 | 1/6 | 4/6 |
| One digit changed | held | 7/7 | 2/7 | 5/7 |
| New number only in a signature | held | 6/6 | 3/6 | 3/6 |

</details>

FirstSeen sent 1 thread(s) to a person instead of deciding, and held 39 fraud threads for exactly the planted contact. Model cost per closing file: $0.0048 mean, $0.0082 max, at Google's paid list prices checked 2026-12-30. Misses are listed in [eval/MISSES.md](eval/MISSES.md).
<!-- EVAL:END -->

The set is **synthetic**: fictional firms, banks and people, modelled on the public FBI IC3,
ALTA and CFPB descriptions of real-estate wire fraud. It shows the rule works on those patterns.
It is not a field result. `make eval` replays the recorded model answers and rebuilds this table
from [`eval/results.json`](eval/results.json). CI fails if the table, the results or the misses
list would change.

## Architecture

```mermaid
flowchart LR
  subgraph Web["Web app (Next.js on Vercel)"]
    UI["Wire release, thread, provenance, review queue, evaluation"]
    Snap["Saved demo copy<br/>(used while the API wakes)"]
  end
  subgraph API["API (FastAPI on Render)"]
    Routes["/api/files, /messages, /verifications,<br/>/reviews, /release, /packet.pdf"]
    Queue["Job queue + workers<br/>(idempotent, per-file lock)"]
    subgraph App["application"]
      Pipe["pipeline: ingest, extract, merge,<br/>ledger, decide"]
      Cache["content-hash cache"]
    end
    subgraph Core["core (pure Python, no I/O)"]
      Ledger["hash-chained ledger"]
      Policy["release policy"]
      Norm["normalise + ABA check"]
      Forensics["header forensics"]
    end
    DB[("SQLite / Postgres<br/>files, messages, jobs,<br/>ledger, audit, cache")]
  end
  Gemini["Gemini Flash<br/>structured extraction + OCR"]
  Decision["gemini-decision-2<br/>probability questions"]
  UI --> Routes --> Queue --> Pipe
  Pipe --> Cache --> Gemini
  Cache --> Decision
  Pipe --> Ledger & Policy & Norm & Forensics
  Routes --> DB
  Queue --> DB
  UI -. API asleep .-> Snap
```

The layers are enforced in CI with import-linter: `api → adapters → application → core`, and
`core` may not import FastAPI, SQLAlchemy, the Gemini SDK, the network or the filesystem.

## How each criterion is met

| Criterion | Where to look |
|---|---|
| **Technical implementation (25%)** | Layered code with enforced contracts; strict mypy; 55 tests, including property tests on normalisation, tamper tests on the hash chain, and API tests against a real database. Every model call has a timeout, jittered backoff and a fallback model. Background jobs are idempotent, with a status API. JSON logs carry a request id. A health endpoint and env-only config round it out. See `backend/src/firstseen`. |
| **Innovation (20%)** | Not "is this email suspicious?". The model reads and a deterministic ledger decides. Quote grounding rejects any value the model cannot point to in the source. `gemini-decision-2` answers narrow yes/no questions with a probability, and low confidence routes the case to a person. |
| **Problem relevance (20%)** | Built for one user, the escrow officer, around the step ALTA and the CFPB say goes wrong: calling the number in the email. The hijacked-real-account case, which header filters pass, is the centre of the demo. |
| **Feasibility and scalability (15%)** | Stateless API plus a worker queue; Postgres-ready through `DATABASE_URL`; a content-hash cache, so unchanged mail costs nothing to re-read. The decision model is only called for messages with new contacts. Measured model cost per file is in the results above and on every file's wire release screen. |
| **User experience (10%)** | Demo mode with seven preloaded files and no login. Two clicks to the hero moment. Keyboard navigable with visible focus; status is never shown by colour alone; WCAG AA contrast; reduced motion respected. Empty, loading, error and server-asleep states are all designed. |
| **Presentation and future (10%)** | Honest limits below, a misses list in [`eval/MISSES.md`](eval/MISSES.md), and the roadmap below. |

## Cost and scaling

- **Per file:** the cost figures in the results come from measured token counts at Google's paid list
  prices. The free tier costs nothing. Each file's own cost is shown on its wire release screen.
- **Cache:** extraction, OCR and decision answers are cached by content hash. Re-checking a file
  after one new email reads only that email.
- **Load:** the API is stateless; slow model work runs in a worker queue with a per-file lock.
  More workers, or more API instances over Postgres, scale it out. Each model adapter has its own
  requests-per-minute limiter, and a daily-quota error falls through to the next model at once.

## Honest limits

- The evaluation set is synthetic. It has not been run on real closing mail.
- 4 of 28 legitimate threads were held by mistake, all in the "same numbers, other formats" case.
  In each one an account number written with a space ("4492 1459") was read as a routing number,
  failed the ABA checksum, and was flagged as new. The fix is to match digits against every number
  on file before the checksum rule runs. It is not applied here, so the published table stays the
  first untuned run. A wrong hold costs one callback; a missed fraud costs the proceeds.
- Phone numbers are judged by whether the email uses them for payment or callback. A new number
  in a signature with no payment context is noted, not held. That is a deliberate trade-off
  against blocking every new signature.
- Beneficiary names are never decisive. Names are fuzzy; numbers are exact.
- OCR depends on scan quality. A page that cannot be read sends the file to review, never to
  release.
- The free Render instance sleeps when idle and keeps its demo database on local disk. A restart
  returns the demo to its starting state. Production would use Postgres via `DATABASE_URL`.
- FirstSeen does not move money or replace a callback. It tells the officer which number to
  call, and refuses to count a call to the wrong one.

## Roadmap

Direct Microsoft 365 and Gmail mailbox connectors; anchors imported from the title production
system at file opening; a lender and agent directory shared across files; per-firm thresholds
with an audit trail.

## Run it

```bash
make setup     # uv + npm install
make api       # API on :8000, demo files seeded from recorded answers, no key needed
make web       # web app on :3000
```

`make eval` reproduces the results table. `make check` runs lint, types, tests and the eval.
To use live models, copy `backend/.env.example` to `backend/.env` and add a Gemini API key.

## Data and privacy

All data in this repository is synthetic: fictional people, firms and banks. Domains use
`.example`, phone numbers use the reserved 555-01xx range, and routing numbers are invented but
checksum-valid. Content sent to the Gemini free tier may be used to improve Google's products, so
only synthetic data was ever sent. Secrets live only on the server, in environment variables.

## Credits

See [CREDITS.md](CREDITS.md).
