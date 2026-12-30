# FirstSeen: three commands to run it, one to reproduce the published evaluation.
BACKEND := uv run --project backend --directory backend

.PHONY: setup api web test lint eval eval-live readme snapshot check

setup:            ## install backend and frontend dependencies
	uv sync --project backend
	npm --prefix frontend ci

api:              ## API on :8000, seeded with the demo files (no key needed: recorded answers)
	$(BACKEND) uvicorn firstseen.api.app:app --port 8000

web:              ## web app on :3000
	npm --prefix frontend run dev

test:
	$(BACKEND) pytest -q

lint:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) mypy
	$(BACKEND) lint-imports
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

eval:             ## replay the recorded model answers and rebuild eval/results.json + README table
	uv run --project backend python eval/run_eval.py
	uv run --project backend python eval/render_readme.py
	cp eval/results.json backend/src/firstseen/demo/data/eval_results.json

eval-live:        ## call Gemini for any answer not yet recorded (needs GEMINI_API_KEY in backend/.env)
	uv run --project backend python eval/run_eval.py --live
	uv run --project backend python eval/render_readme.py
	cp eval/results.json backend/src/firstseen/demo/data/eval_results.json

readme:
	uv run --project backend python eval/render_readme.py

snapshot:         ## save the demo from a running API for the web app's offline fallback
	npm --prefix frontend run snapshot

check: lint test eval
	git diff --exit-code -- eval/results.json eval/MISSES.md README.md
