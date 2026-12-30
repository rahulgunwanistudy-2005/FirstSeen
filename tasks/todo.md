## Task: FirstSeen, BeyondTomorrow Summit Chapter 02 entry
## Goal: a deployed, judged-ready product that blocks a wire when a payment contact is new to the closing file, with a reproducible eval and a complete Devpost submission by Jan 3, 11:00 PM IST.

### Steps
- [x] Hour 1: verify `gemini-decision-2` model ID, request shape, free-tier limits; run extraction on 10 mixed emails and PDFs; exact match on every number
- [x] Scaffold: backend (uv, FastAPI), CI, Makefile, lint/type/test gates
- [x] Core (pure): ingest, header forensics, normalisation, ledger (hash chain), policy
- [x] Adapters: Gemini extraction (strict schema, verbatim quote check), Decisions API + fallback, PDF text/scan, store (SQLAlchemy)
- [x] Application: pipeline, worker queue + status API, content-hash cache, cost meter
- [x] Outputs: verdict JSON, evidence packet PDF, audit export
- [ ] Eval (36 of 68 threads recorded; flash-lite free-tier daily cap of 500 reached Dec 30, resume after the 13:30 IST reset Dec 31): seeded corpus generator (>= 60 threads, 8 case types), three readers, Wilson CIs, results.json, MISSES.md, README table render
- [x] Frontend: Next.js, six screens, demo mode, a11y
- [ ] Deploy (config ready: render.yaml, backend/Dockerfile verified locally; needs the user's OK to create services): Render (API, SQLite re-seeded on boot: free Postgres expires after 30 days), Vercel (web), keep-warm ping
- [ ] README judge map, CREDITS.md (done; eval table pending), screenshots
- [ ] Submission: Devpost page, deck, video, Q&A sheet

### Risks / open questions
- Decisions API is preview (v1beta): pin the model, fallback adapter behind the same Protocol, never the only blocker.
- Free-tier limits on the extraction model may be low: cache by content hash and commit recorded responses so `make eval` replays offline.
- Scanned PDFs have no text layer: OCR transcription first, then quotes are verified against the transcription; deterministic regex runs as a safety net either way.
- LLM may miss a number: the deterministic pattern pass (phonenumbers matcher, ABA checksum) is unioned with model output, so a miss by the model cannot release a wire.
- Quoted replies must not count as new appearances: strip quoted blocks before attributing first appearance.
- Free-tier content may train Google models: synthetic data only.

### Done criteria (brief section 10)
- [ ] Deployed live demo, demo mode reaches the hero in two clicks
- [ ] Engine handles all eight case types; `make eval` reproduces the published table
- [ ] CI green: lint, types, tests, eval smoke
- [ ] README judge map, architecture, cost per file, honest limits, credits
- [ ] 8 to 14 captioned screenshots; video under 3 minutes; PPT deck
- [ ] Devpost page complete in FinTech, team added, submitted by Jan 3, 11:00 PM IST
- [ ] Round 2 Q&A sheet

### Review
- Dec 30: engine, API, web app, Makefile, Docker, README, credits pushed. CI workflow written, committed with the finished eval so main never goes red on a half-recorded cache.
- Lesson: gemini-3.6-flash free tier is 20 requests per day, flash-lite 500. Budget eval and demo recording against those, and fail fast on a daily quota.
- Lesson: never key a cache on rendered pixels; pdfium output differs across platforms.
