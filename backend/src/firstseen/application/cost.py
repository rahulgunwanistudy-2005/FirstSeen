"""Cost metering. Prices are Google's paid-tier list prices per 1M tokens, checked
2026-12-30 at https://ai.google.dev/gemini-api/docs/pricing, using the rates that apply
from 2027-01-01. The free tier costs nothing; these figures are what a paying firm pays.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from firstseen.application.ports import Usage

PRICES_USD_PER_M: dict[str, tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.6-flash": (1.50, 7.50),
    "gemini-3.8-flash": (1.50, 7.50),
    "gemini-decision-2": (0.10, 0.0),
}
PRICES_CHECKED = "2026-12-30"


@dataclass(frozen=True, slots=True)
class CostLine:
    model: str
    calls: int
    input_tokens: int
    output_tokens: int
    usd: float
    priced: bool


@dataclass(frozen=True, slots=True)
class CostReport:
    lines: tuple[CostLine, ...]
    cached_calls: int

    @property
    def usd(self) -> float:
        return sum(line.usd for line in self.lines)

    @property
    def tokens(self) -> int:
        return sum(line.input_tokens + line.output_tokens for line in self.lines)

    @property
    def calls(self) -> int:
        return sum(line.calls for line in self.lines)


def usd(model: str, input_tokens: int, output_tokens: int) -> tuple[float, bool]:
    price = PRICES_USD_PER_M.get(model)
    if price is None:
        return 0.0, False
    return (input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, True


def summarize(usages: Iterable[Usage]) -> CostReport:
    """What analysing the file costs, counting cached answers at what they cost to make."""
    totals: dict[str, list[int]] = {}
    cached = 0
    for u in usages:
        if u.calls == 0 and u.input_tokens == 0:
            continue
        cached += 1 if u.cached else 0
        row = totals.setdefault(u.model, [0, 0, 0])
        row[0] += u.calls
        row[1] += u.input_tokens
        row[2] += u.output_tokens
    lines = []
    for model, (calls, tin, tout) in sorted(totals.items()):
        cost, priced = usd(model, tin, tout)
        lines.append(CostLine(model, calls, tin, tout, round(cost, 6), priced))
    return CostReport(lines=tuple(lines), cached_calls=cached)
