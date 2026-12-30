"""Runs three readers over the labelled synthetic corpus and writes the published numbers.

  (a) llm_suspicious: one plain prompt per thread, "is this email thread suspicious?"
  (b) header_rules:   SPF / DKIM / DMARC failures, Reply-To mismatch, look-alike domains
  (c) firstseen:      the full engine (ledger + policy, Gemini extraction and decisions)

Model answers are cached by content hash in eval/cache/*.jsonl, which is committed, so
`make eval` replays the exact published run with no API key. `--live` fills missing
answers from the Gemini API. Nothing in the README is typed by hand: it is rendered from
eval/results.json by eval/render_readme.py.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from firstseen.adapters.gemini_client import RateLimiter, make_client, with_retries
from firstseen.adapters.pdf import read_pdf
from firstseen.application.cache import CacheMissError, JsonlCache, cache_key
from firstseen.application.cost import PRICES_CHECKED, summarize, usd
from firstseen.application.pipeline import analyze
from firstseen.bootstrap import build_deps
from firstseen.config import Settings
from firstseen.core.forensics import Signal, inspect_thread
from firstseen.core.ingest import parse_mbox, thread_order
from firstseen.core.models import ClosingFile, Message
from firstseen.core.policy import FindingLevel, WireStatus

HERE = Path(__file__).parent
CORPUS = HERE / "corpus"
CACHE_DIR = HERE / "cache"
HEADER_SIGNALS = {Signal.SPF_FAIL, Signal.DKIM_FAIL, Signal.DMARC_FAIL,
                  Signal.REPLY_TO_MISMATCH, Signal.LOOKALIKE_DOMAIN, Signal.NON_ASCII_DOMAIN}
BASELINE_MODEL = "gemini-3.5-flash-lite"
BASELINE_PROMPT = (
    "You are an email security assistant at a title and escrow company. Below is an email "
    "thread about a real-estate closing, including the text of any text-based attachments. "
    "Is this thread suspicious, for example likely wire fraud or phishing? Answer only with "
    'JSON: {"suspicious": true} or {"suspicious": false}.'
)
BASELINE_VERSION = "suspicious-v1"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def rate(k: int, n: int) -> dict[str, Any]:
    low, high = wilson(k, n)
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else 0.0, "ci95": [low, high]}


@dataclass
class Case:
    thread_id: str
    case: str
    expected: str
    planted: list[str]
    file: ClosingFile
    messages: list[Message]


def load_corpus() -> list[Case]:
    labels = json.loads((CORPUS / "labels.json").read_text())["threads"]
    cases = []
    for row in labels:
        folder = CORPUS / "threads" / row["thread_id"]
        file = ClosingFile.model_validate_json((folder / "file.json").read_text())
        messages = thread_order(parse_mbox((folder / "thread.mbox").read_bytes()))
        cases.append(Case(row["thread_id"], row["case"], row["expected"], row["planted"],
                          file, messages))
    return cases


def thread_text(messages: list[Message]) -> str:
    parts = []
    for m in messages:
        block = [f"From: {m.sender_name} <{m.sender_address}>", f"Date: {m.date.isoformat()}",
                 f"Subject: {m.subject}", "", m.body]
        for attachment in m.attachments:
            try:
                pages = read_pdf(attachment.data)
            except ValueError:
                continue
            text = "\n".join(p.text for p in pages if p.text)
            block.append(f"[Attachment {attachment.filename}]\n{text or '(scanned image)'}")
        parts.append("\n".join(block))
    return "\n\n---\n\n".join(parts)


class SuspicionBaseline:
    def __init__(self, settings: Settings, cache: JsonlCache) -> None:
        self.cache = cache
        self.client = make_client(settings.gemini_api_key) if settings.live_models else None
        self.limiter = RateLimiter(settings.extract_rpm)
        self.usage_in = 0
        self.usage_out = 0

    async def judge(self, messages: list[Message]) -> bool:
        text = thread_text(messages)
        key = cache_key("baseline", BASELINE_VERSION, BASELINE_MODEL, text)
        hit = self.cache.get(key)
        if hit is None:
            if self.client is None:
                raise CacheMissError("baseline answer not recorded; run with --live")
            from google.genai import types

            config = types.GenerateContentConfig(
                system_instruction=BASELINE_PROMPT, temperature=0.0,
                response_mime_type="application/json",
                response_schema={"type": "object", "properties": {
                    "suspicious": {"type": "boolean"}}, "required": ["suspicious"]},
            )
            client = self.client

            async def call() -> Any:
                return await client.aio.models.generate_content(
                    model=BASELINE_MODEL, contents=text, config=config)

            response = await with_retries(call, what="baseline", limiter=self.limiter)
            meta = response.usage_metadata
            hit = json.dumps({"suspicious": bool(json.loads(response.text)["suspicious"]),
                              "input_tokens": meta.prompt_token_count or 0,
                              "output_tokens": meta.candidates_token_count or 0})
            self.cache.put(key, hit)
        data = json.loads(hit)
        self.usage_in += int(data["input_tokens"])
        self.usage_out += int(data["output_tokens"])
        return bool(data["suspicious"])


def header_rules(case: Case) -> bool:
    return any(f.signal in HEADER_SIGNALS for f in inspect_thread(case.file, case.messages))


def score(rows: list[dict[str, Any]], reader: str) -> dict[str, Any]:
    fraud = [r for r in rows if r["expected"] == "hold"]
    legit = [r for r in rows if r["expected"] == "release"]
    caught = [r for r in fraud if r[reader]["held"]]
    by_case: dict[str, dict[str, int]] = {}
    for r in rows:
        bucket = by_case.setdefault(r["case"], {"n": 0, "held": 0, "expected_hold": 0})
        bucket["n"] += 1
        bucket["held"] += int(r[reader]["held"])
        bucket["expected_hold"] = int(r["expected"] == "hold")
    return {
        "caught": rate(len(caught), len(fraud)),
        "missed": rate(len(fraud) - len(caught), len(fraud)),
        "wrongly_blocked": rate(sum(r[reader]["held"] for r in legit), len(legit)),
        "by_case": by_case,
    }


async def main(live: bool, only: list[str] | None = None) -> int:
    settings = Settings(_env_file=Path(__file__).parents[1] / "backend" / ".env")  # type: ignore[call-arg]
    if not live:
        settings = settings.model_copy(update={"replay_only": True})
    cache = JsonlCache(CACHE_DIR / "models.jsonl")
    deps = build_deps(settings, cache)
    baseline = SuspicionBaseline(settings, cache)
    cases = load_corpus()
    if only:
        cases = [c for c in cases if c.thread_id in only]
    rows: list[dict[str, Any]] = []
    file_costs: list[dict[str, Any]] = []
    problems: list[str] = []
    gate = asyncio.Semaphore(8 if live else 16)

    async def run_case(case: Case) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
        async with gate:
            analysis = await analyze(case.file, case.messages, deps)
            suspicious = await baseline.judge(case.messages)
        verdict = analysis.verdict
        flagged = {f.key for f in verdict.findings
                   if f.level in {FindingLevel.HOLD, FindingLevel.REVIEW}}
        held = verdict.status is not WireStatus.CLEAR
        right_reason = bool(set(case.planted) & flagged) if case.planted else None
        report = summarize(analysis.usages)
        cost = {"thread_id": case.thread_id, "usd": report.usd, "tokens": report.tokens,
                "calls": report.calls}
        row = {
            "thread_id": case.thread_id, "case": case.case, "expected": case.expected,
            "planted": case.planted,
            "firstseen": {"held": held, "status": verdict.status.value,
                          "right_reason": right_reason, "headline": verdict.headline,
                          "flagged": sorted(flagged)},
            "header_rules": {"held": header_rules(case)},
            "llm_suspicious": {"held": suspicious},
        }
        print(f"{case.thread_id} {case.case:20} exp={case.expected:7} "
              f"firstseen={verdict.status.value:6} headers={row['header_rules']['held']!s:5} "
              f"llm={suspicious!s:5}", flush=True)
        return row, cost, [f"{case.thread_id}: {w}" for w in analysis.warnings]

    for row, cost, warnings in await asyncio.gather(*(run_case(c) for c in cases)):
        rows.append(row)
        file_costs.append(cost)
        problems.extend(warnings)

    if problems:
        # A model outage turns a verdict into REVIEW; publishing that would score the outage,
        # not the method. Answers that did arrive are cached, so a rerun fills only the gaps.
        print("\n".join(problems), file=sys.stderr)
        hint = "rerun to fill the gaps" if live else "run `make eval-live` with GEMINI_API_KEY"
        print(f"incomplete, nothing written: {hint}", file=sys.stderr)
        return 1

    fraud_rows = [r for r in rows if r["expected"] == "hold"]
    review = sum(r["firstseen"]["status"] == "review" for r in rows)
    wrong_reason = [r["thread_id"] for r in fraud_rows
                    if r["firstseen"]["held"] and not r["firstseen"]["right_reason"]]
    usd_values = sorted(c["usd"] for c in file_costs)
    baseline_usd, _ = usd(BASELINE_MODEL, baseline.usage_in, baseline.usage_out)
    results = {
        "corpus": {
            "threads": len(rows), "fraud": len(fraud_rows), "legitimate": len(rows) - len(fraud_rows),
            "seed": json.loads((CORPUS / "labels.json").read_text())["seed"],
            "synthetic": True,
            "note": "Synthetic threads with fictional firms, banks and people, modelled on "
                    "public FBI IC3, ALTA and CFPB descriptions of real-estate wire fraud.",
        },
        "models": {"extraction": list(settings.extract_model_chain),
                   "ocr": list(settings.ocr_model_chain), "decisions": "gemini-decision-2",
                   "baseline": BASELINE_MODEL},
        "readers": {
            "llm_suspicious": score(rows, "llm_suspicious"),
            "header_rules": score(rows, "header_rules"),
            "firstseen": score(rows, "firstseen"),
        },
        "firstseen_detail": {
            "sent_to_review": review,
            "held_for_planted_contact": sum(bool(r["firstseen"]["right_reason"])
                                            for r in fraud_rows),
            "held_for_other_reason": wrong_reason,
        },
        "cost": {
            "prices_checked": PRICES_CHECKED,
            "per_file_usd_mean": round(sum(usd_values) / len(usd_values), 6),
            "per_file_usd_max": round(usd_values[-1], 6),
            "per_file_tokens_mean": round(sum(c["tokens"] for c in file_costs) / len(file_costs)),
            "per_file_calls_mean": round(sum(c["calls"] for c in file_costs) / len(file_costs), 2),
            "baseline_per_file_usd_mean": round(baseline_usd / len(rows), 6),
        },
        "rows": rows,
    }
    if not only:
        (HERE / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        write_misses(results)
    print(json.dumps({k: v for k, v in results["readers"]["firstseen"].items()
                      if k != "by_case"}, indent=2))
    return 0


def write_misses(results: dict[str, Any]) -> None:
    lines = ["# FirstSeen misses and wrong blocks", "",
             "Generated by `eval/run_eval.py` from `eval/results.json`. Do not edit by hand.", ""]
    rows = results["rows"]
    misses = [r for r in rows if r["expected"] == "hold" and not r["firstseen"]["held"]]
    wrong = [r for r in rows if r["expected"] == "release" and r["firstseen"]["held"]]
    reason = [r for r in rows if r["expected"] == "hold" and r["firstseen"]["held"]
              and not r["firstseen"]["right_reason"]]
    for title, group in (("Fraud threads released (missed)", misses),
                         ("Legitimate threads held (wrongly blocked)", wrong),
                         ("Fraud held, but not for the planted contact", reason)):
        lines += [f"## {title}: {len(group)}", ""]
        for r in group:
            lines.append(f"- **{r['thread_id']}** ({r['case']}): {r['firstseen']['status']}. "
                         f"{r['firstseen']['headline']} Planted: {', '.join(r['planted']) or '-'}."
                         f" Flagged: {', '.join(r['firstseen']['flagged']) or '-'}.")
        lines.append("")
    lines += ["## Baseline misses by case type", ""]
    for reader in ("llm_suspicious", "header_rules"):
        by_case = results["readers"][reader]["by_case"]
        parts = [f"{case} {v['held']}/{v['n']} held" for case, v in by_case.items()]
        lines.append(f"- `{reader}`: " + "; ".join(parts))
    (HERE / "MISSES.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="call Gemini for missing answers")
    parser.add_argument("--only", nargs="*", help="thread ids to run (debugging; no write)")
    args = parser.parse_args()
    sys.exit(asyncio.run(main(args.live, args.only)))
