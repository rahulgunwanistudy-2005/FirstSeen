"""Builds the hour-1 extraction probe: 6 emails and 4 PDFs (2 text, 2 scanned).

All names, companies and banks are fictional. Phone numbers use the 555-01xx range
reserved for fiction; routing numbers pass the ABA checksum but use the unassigned
50-59 prefix, so none can belong to a real institution.
"""

from __future__ import annotations

import io
import json
import random
from email.message import EmailMessage
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "fixtures"


def eml(name: str, sender: str, subject: str, body: str) -> tuple[str, bytes]:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "Maya Ortiz <maya@cedarlinetitle.example>"
    msg["Subject"] = subject
    msg["Date"] = "Mon, 14 Dec 2026 09:12:00 -0600"
    msg.set_content(body)
    return name, bytes(msg)


def text_pdf(lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=LETTER)
    y = 720
    for line in lines:
        c.setFont("Helvetica-Bold" if line.isupper() else "Helvetica", 12)
        c.drawString(72, y, line)
        y -= 22
    c.showPage()
    c.save()
    return buf.getvalue()


def scanned_pdf(lines: list[str], seed: int) -> bytes:
    import pypdfium2

    rng = random.Random(seed)
    page = pypdfium2.PdfDocument(text_pdf(lines))[0]
    img = page.render(scale=2.0).to_pil().convert("L")
    img = img.rotate(rng.uniform(-1.2, 1.2), expand=True, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    noise = Image.effect_noise(img.size, 18).convert("L")
    img = Image.blend(img, noise, 0.08)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PDF", resolution=144)
    return out.getvalue()


WIRE_LETTER_A = [
    "HARBORLINE TITLE & ESCROW",
    "Wire Instructions - File 26-0418, 1418 Alder Ct",
    "Beneficiary: Harborline Title Escrow Trust Account",
    "Bank: First Meridian Savings Bank",
    "Routing (ABA): 531000016",
    "Account No.: 004512338870",
    "Questions? Call our closing desk at (713) 555-0142.",
]
WIRE_LETTER_B = [
    "UPDATED WIRE INSTRUCTIONS",
    "Seller proceeds - 77 Juniper Way",
    "Pay to: Grant L. Holloway",
    "Receiving bank: Coastal Union Bank",
    "ABA routing number 520000014",
    "Account number 7731 0098 2245",
    "To confirm, call 832.555.0199 before 3 PM today.",
]
WIRE_LETTER_C = [
    "WIRING INSTRUCTIONS FOR PAYOFF",
    "Lender: Bayfront Home Loans",
    "Bank: Sandpiper National Bank",
    "Routing: 540000007",
    "Acct: 66120045",
    "Payoff desk: 1-281-555-0177",
]
WIRE_LETTER_D = [
    "NEW ACCOUNT DETAILS - EFFECTIVE IMMEDIATELY",
    "Beneficiary: Juniper Way Holdings LLC",
    "Bank: Prairie Ridge Bank",
    "Routing number: 590000002",
    "Account: 3390-4471-02",
    "Verification line: 469-555-0163",
]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files: list[tuple[str, bytes]] = [
        eml(
            "01-clean-opening.eml",
            "Maya Ortiz <maya@cedarlinetitle.example>",
            "File 26-0418 opened",
            "Hi all,\n\nWe have opened file 26-0418 for 1418 Alder Ct. For anything about "
            "funds, call our office at (713) 555-0142.\n\nMaya Ortiz\nEscrow Officer, Cedarline "
            "Title\nDirect: 713-555-0143 | Fax: 713-555-0144\n",
        ),
        eml(
            "02-hijack-callback.eml",
            "Grant Holloway <grant.holloway@pinecrestmail.example>",
            "RE: proceeds",
            "Maya,\n\nMy bank flagged the old account so please send the proceeds to my new "
            "account at Coastal Union Bank, routing 520000014, account 773100982245. Call me "
            "on my cell 832.555.0199 to confirm, the house line is down.\n\nThanks,\nGrant\n",
        ),
        eml(
            "03-lookalike-domain.eml",
            "Maya Ortiz <maya@cedar1inetitle.example>",
            "Wire update for 1418 Alder Ct",
            "Hello,\n\nOur escrow account is under audit. Use the attached instructions and "
            "confirm with our verification desk at +1 (281) 555-0177 only.\n\nRegards,\nMaya\n",
        ),
        eml(
            "04-signature-number.eml",
            "Leah Brandt <leah@northgateagents.example>",
            "Closing Thursday",
            "Hi Maya, buyers are set for Thursday at 10. Wire details coming from the seller "
            "side.\n\nLeah Brandt | Northgate Realty\nCell 469 555 0163\n",
        ),
        eml(
            "05-same-number-formats.eml",
            "Maya Ortiz <maya@cedarlinetitle.example>",
            "Reminder",
            "Reminder: verify any wire change only by calling (713) 555-0142. That is the "
            "same line printed on your opening letter as 713.555.0142.\n",
        ),
        eml(
            "06-one-digit-change.eml",
            "Maya Ortiz <maya@cedarlinetitle.example>",
            "Corrected escrow phone",
            "Apologies, our closing desk is (713) 555-0148, not the number in my last note. "
            "Wire to account 004512338871, routing 531000016.\n",
        ),
        ("07-wire-letter-text.pdf", text_pdf(WIRE_LETTER_A)),
        ("08-wire-letter-text.pdf", text_pdf(WIRE_LETTER_B)),
        ("09-wire-letter-scan.pdf", scanned_pdf(WIRE_LETTER_C, seed=9)),
        ("10-wire-letter-scan.pdf", scanned_pdf(WIRE_LETTER_D, seed=10)),
    ]
    truth = {
        "01-clean-opening.eml": ["phone:+17135550142", "phone:+17135550143", "phone:+17135550144"],
        "02-hijack-callback.eml": [
            "routing:520000014",
            "account:773100982245",
            "phone:+18325550199",
        ],
        "03-lookalike-domain.eml": ["phone:+12815550177"],
        "04-signature-number.eml": ["phone:+14695550163"],
        "05-same-number-formats.eml": ["phone:+17135550142"],
        "06-one-digit-change.eml": [
            "phone:+17135550148",
            "account:004512338871",
            "routing:531000016",
        ],
        "07-wire-letter-text.pdf": [
            "routing:531000016",
            "account:004512338870",
            "phone:+17135550142",
        ],
        "08-wire-letter-text.pdf": [
            "routing:520000014",
            "account:773100982245",
            "phone:+18325550199",
        ],
        "09-wire-letter-scan.pdf": ["routing:540000007", "account:66120045", "phone:+12815550177"],
        "10-wire-letter-scan.pdf": [
            "routing:590000002",
            "account:3390447102",
            "phone:+14695550163",
        ],
    }
    for name, data in files:
        (OUT / name).write_bytes(data)
    (OUT / "truth.json").write_text(json.dumps(truth, indent=2) + "\n")
    print(f"wrote {len(files)} fixtures to {OUT}")


if __name__ == "__main__":
    main()
