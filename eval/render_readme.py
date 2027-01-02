"""Render the evaluation table into README.md from eval/results.json.

Everything between the EVAL:START and EVAL:END markers is replaced, so the README can never
drift from the published results. `--check` exits 1 if the README is out of date (used in CI).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- EVAL:START -->", "<!-- EVAL:END -->"
READERS = [
    ("firstseen", "**FirstSeen** (provenance ledger + release rule)"),
    ("header_rules", "Header rules (SPF/DKIM/DMARC, Reply-To, look-alike domain)"),
    ("llm_suspicious", "Plain LLM prompt: \"is this thread suspicious?\""),
]
CASES = {
    "clean": "Clean closing",
    "legit_verified": "Real change, verified by call",
    "format_variants": "Same numbers, other formats",
    "internal_new_number": "New number from the title company",
    "lookalike_callback": "Look-alike domain, new callback",
    "thread_hijack": "Hijacked real account, DKIM passes",
    "pdf_text_change": "Change only in a text PDF",
    "pdf_scan_change": "Change only in a scanned PDF",
    "one_digit_change": "One digit changed",
    "signature_number": "New number only in a signature",
}


def pct(x: float) -> str:
    return f"{int(x * 100 + 0.5)}%"


def rate(r: dict) -> str:
    lo, hi = r["ci95"]
    return f"{r['k']}/{r['n']} ({pct(r['rate'])}, 95% CI {pct(lo)}–{pct(hi)})"


def render(results: dict) -> str:
    c = results["corpus"]
    cost = results["cost"]
    lines = [
        START,
        f"{c['threads']} synthetic closing threads ({c['fraud']} fraud, {c['legitimate']} "
        f"legitimate), seed {c['seed']}. Every reader saw the same threads.",
        "",
        "| Reader | Fraud threads held | Legitimate threads held by mistake |",
        "|---|---|---|",
    ]
    for key, name in READERS:
        s = results["readers"][key]
        lines.append(f"| {name} | {rate(s['caught'])} | {rate(s['wrongly_blocked'])} |")
    lines += ["", "<details><summary>By kind of thread (threads held / threads)</summary>", "",
              "| Kind | Should be | FirstSeen | Header rules | Plain LLM |", "|---|---|---|---|---|"]
    expected = {r["case"]: r["expected"] for r in results["rows"]}
    for case, label in CASES.items():
        if case not in expected:
            continue
        cells = []
        for key, _ in READERS:
            b = results["readers"][key]["by_case"][case]
            cells.append(f"{b['held']}/{b['n']}")
        should = "held" if expected[case] == "hold" else "released"
        lines.append(f"| {label} | {should} | {' | '.join(cells)} |")
    d = results["firstseen_detail"]
    lines += [
        "", "</details>", "",
        f"FirstSeen sent {d['sent_to_review']} thread(s) to a person instead of deciding, and "
        f"held {d['held_for_planted_contact']} fraud threads for exactly the planted contact. "
        f"Model cost per closing file: ${cost['per_file_usd_mean']:.4f} mean, "
        f"${cost['per_file_usd_max']:.4f} max, at Google's paid list prices checked "
        f"{cost['prices_checked']}. Misses are listed in [eval/MISSES.md](eval/MISSES.md).",
        END,
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    results = json.loads((ROOT / "eval" / "results.json").read_text())
    readme_path = ROOT / "README.md"
    readme = readme_path.read_text()
    if START not in readme or END not in readme:
        print("README.md has no EVAL markers", file=sys.stderr)
        return 1
    head, rest = readme.split(START, 1)
    _, tail = rest.split(END, 1)
    updated = head + render(results) + tail
    if args.check:
        if updated != readme:
            print("README.md eval table is out of date: run `make readme`", file=sys.stderr)
            return 1
        return 0
    readme_path.write_text(updated)
    return 0


if __name__ == "__main__":
    sys.exit(main())
