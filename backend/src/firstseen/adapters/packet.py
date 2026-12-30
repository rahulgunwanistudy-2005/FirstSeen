"""Printable evidence packet for a closing file: verdict, first-seen findings, ledger."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fpdf import FPDF

INK = (24, 28, 33)
MUTED = (96, 102, 110)
STAMP = (176, 28, 36)
RULE = (210, 206, 198)

_LATIN = str.maketrans(
    {
        "•": "*",
        "—": "-",
        "–": "-",
        "“": '"',
        "”": '"',
        "’": "'",
        "‘": "'",
        "…": "...",
        "→": "->",
        "✓": "OK",
    }
)


def _t(text: object) -> str:
    return str(text).translate(_LATIN).encode("latin-1", "replace").decode("latin-1")


class _Packet(FPDF):
    def __init__(self, file_id: str) -> None:
        super().__init__(format="Letter")
        self.closing_id = file_id
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 18, 18)

    def header(self) -> None:
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(*MUTED)
        self.cell(0, 6, _t(f"FirstSeen evidence packet - file {self.closing_id}"), align="L")
        self.cell(0, 6, _t(f"page {self.page_no()}"), align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*RULE)
        self.line(18, self.get_y(), self.w - 18, self.get_y())
        self.ln(4)

    def heading(self, text: str) -> None:
        self.ln(3)
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(*INK)
        self.cell(0, 7, _t(text), new_x="LMARGIN", new_y="NEXT")

    def body(
        self, text: str, size: int = 10, color: tuple[int, int, int] = INK, style: str = ""
    ) -> None:
        self.set_font("Helvetica", style, size)
        self.set_text_color(*color)
        self.multi_cell(0, 5, _t(text), new_x="LMARGIN", new_y="NEXT")


def render_packet(view: dict[str, Any], audit: list[dict[str, Any]]) -> bytes:
    file = view["file"]
    verdict = view["verdict"]
    ledger = view["ledger"]
    pdf = _Packet(file["file_id"])
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(*INK)
    pdf.cell(0, 10, _t(file["property_address"]), new_x="LMARGIN", new_y="NEXT")
    pdf.body(
        f"File {file['file_id']} - opened {file['opened_at'][:10]} by {file['officer']}", 9, MUTED
    )
    pdf.ln(2)
    color = STAMP if verdict["status"] != "clear" else INK
    pdf.body(f"WIRE {verdict['status'].upper()}", 14, color, "B")
    pdf.body(verdict["headline"], 11)
    pdf.body(
        f"Ledger head {ledger['head']} - chain "
        f"{'verified' if ledger['chain_ok'] else 'FAILED'} - history {ledger['history']}",
        8,
        MUTED,
    )

    pdf.heading("Findings")
    if not verdict["findings"]:
        pdf.body("No contact in the thread is new to the file.", 10, MUTED)
    for f in verdict["findings"]:
        pdf.body(
            f"[{f['level'].upper()}] {f['kind'].replace('_', ' ')} {f['display']}",
            10,
            STAMP if f["level"] == "hold" else INK,
            "B",
        )
        pdf.body(f["reason"], 9)
        if f.get("quote"):
            pdf.body(f'Source: "{f["quote"]}"', 9, MUTED, "I")
        if f.get("on_file"):
            pdf.body(f"On file: {f['on_file']['display']} ({f['on_file']['party_name']})", 9)
        pdf.body(
            f"First seen {f['first_seen_at'][:16].replace('T', ' ')} via "
            f"{f['channel'].replace('_', ' ')} from {f['introduced_by']}",
            9,
            MUTED,
        )
        pdf.body(f"Action: {f['action']}", 9, INK, "B")
        pdf.ln(2)

    if verdict["header_signals"]:
        pdf.heading("Header signals (context, not the decision)")
        pdf.body(", ".join(s.replace("_", " ") for s in verdict["header_signals"]), 9)

    pdf.heading("Provenance ledger")
    pdf.set_font("Helvetica", "", 7.5)
    for e in ledger["events"]:
        pdf.set_text_color(*INK)
        line = (
            f"#{e['seq']:>3} {e['at'][:16].replace('T', ' ')}  {e['type']:<22} "
            f"{e['kind']:<16} {e['display']:<22} {e['channel']:<16} {e['actor']}"
        )
        pdf.cell(0, 4, _t(line), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*MUTED)
        pdf.cell(
            0,
            3.5,
            _t(f"      hash {e['hash']}  prev {e['prev_hash'][:16]}..."),
            new_x="LMARGIN",
            new_y="NEXT",
        )

    if audit:
        pdf.heading("Audit log")
        for row in audit:
            pdf.body(f"{row['at'][:19].replace('T', ' ')}  {row['actor']}  {row['action']}", 8)

    cost = view.get("cost", {})
    pdf.heading("Model use for this file")
    pdf.body(
        f"{cost.get('calls', 0)} model calls, {cost.get('tokens', 0)} tokens, "
        f"${cost.get('usd', 0):.4f} at Google paid-tier list prices. The models read; "
        "the ledger and the release rule decide.",
        9,
        MUTED,
    )
    pdf.body(f"Generated {datetime.now(UTC).isoformat(timespec='seconds')}", 8, MUTED)
    return bytes(pdf.output())
