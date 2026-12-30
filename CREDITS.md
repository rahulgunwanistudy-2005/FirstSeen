# Credits

## Our earlier work, reused

- **ServeTrace** (an earlier project of ours): the JSON request logging with a request id per call, and the
  pattern for a Gemini structured-extraction adapter with a typed response schema, adapted
  here in `api/app.py` and `adapters/gemini_extract.py`.
- **SignalKept** (an earlier project of ours): the evaluation scripting pattern, Wilson score intervals and a
  per-case breakdown written to a results file, adapted here in `eval/run_eval.py`.

## Models and APIs

- Google Gemini API: `gemini-decision-2` (Decisions API), `gemini-3.5-flash-lite`,
  `gemini-3.6-flash` and `gemini-3.8-flash`, through the `google-genai` Python SDK.

## Open-source libraries

Backend: FastAPI, Uvicorn, Pydantic and pydantic-settings, SQLAlchemy, psycopg,
`phonenumbers` (a port of Google's libphonenumber), pdfplumber, pypdfium2, fpdf2,
python-multipart. Development: pytest, pytest-asyncio, Hypothesis, Ruff, mypy, import-linter,
httpx, ReportLab (used only to generate synthetic test PDFs), uv.

Frontend: Next.js, React, TypeScript, ESLint. Fonts: Public Sans (U.S. Web Design System) and
Source Serif 4 (Adobe), both under the SIL Open Font License, served by `next/font`.

## Sources

- American Land Title Association, [Outgoing Wire Preparation Checklist](https://www.alta.org/membership/leadership-and-engagement-groups/getdocument?commDocID=10884):
  verify wire instructions at a phone number obtained independently.
- Consumer Financial Protection Bureau, [webinar: avoiding wire fraud in the mortgage closing process](https://files.consumerfinance.gov/f/documents/20190519_cfpb_webinar_avoiding-wire-fraud-mortgage-closing-process.txt).
- FBI Internet Crime Complaint Center, [2025 IC3 Annual Report](https://www.ic3.gov/AnnualReport/Reports/2025_IC3Report.pdf):
  real estate fraud losses of $275,110,419 from 12,368 complaints in 2025.

## Data

No real data is used. The evaluation corpus (`eval/corpus`) and the demo files are generated
from a fixed seed with fictional people, firms and banks, `.example` domains and the reserved
555-01xx phone range.
