"""Builds the curated demo closing files bundled with the API (fictional data only).

Run once: uv run python scripts/build_demo.py   (writes src/firstseen/demo/data/files)
The files are committed, so their content hashes, and the cached model answers keyed by
them, stay stable across deploys.
"""

from __future__ import annotations

import io
import json
import random
import shutil
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[1] / "src" / "firstseen" / "demo" / "data" / "files"
TITLE = ("Cedarline Title & Escrow", "cedarlinetitle.example")
OFFICER = ("Maya Ortiz", f"maya@{TITLE[1]}")
OFFICE_PHONE = "(713) 555-0142"
SIG = f"\n\nMaya Ortiz\nEscrow Officer, {TITLE[0]}\nMain office {OFFICE_PHONE}\n"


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
    img = img.filter(ImageFilter.GaussianBlur(0.5))
    random.seed(seed)
    noise = Image.effect_noise(img.size, 16).convert("L")
    img = Image.blend(img, noise, 0.06)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PDF", resolution=144)
    return out.getvalue()


def mail(
    file_id: str,
    index: int,
    opened: datetime,
    day: float,
    sender: tuple[str, str],
    to: list[str],
    subject: str,
    body: str,
    auth_domain: str | None = None,
    auth_pass: bool = True,
    reply_to: str | None = None,
    attachments: list[tuple[str, bytes]] | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["From"] = f"{sender[0]} <{sender[1]}>"
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Date"] = format_datetime(opened + timedelta(days=day))
    msg["Message-ID"] = f"<{file_id}.{index}@demo.firstseen.example>"
    domain = auth_domain or sender[1].split("@")[1]
    verdict = "pass" if auth_pass else "fail"
    msg["Authentication-Results"] = (
        f"mx.{TITLE[1]}; spf={verdict} smtp.mailfrom={domain}; dkim={verdict} "
        f"header.d={domain}; dmarc={verdict} header.from={domain}"
    )
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    for name, data in attachments or []:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return bytes(msg)


def anchors(
    seller: str,
    seller_phone: str,
    acct: str,
    rout: str,
    lender: str,
    lender_phone: str,
    lender_acct: str,
    lender_rout: str,
) -> list[dict[str, str]]:
    return [
        {"kind": "phone", "value": OFFICE_PHONE, "party": "title_company", "party_name": TITLE[0]},
        {"kind": "phone", "value": seller_phone, "party": "seller", "party_name": seller},
        {"kind": "account_number", "value": acct, "party": "seller", "party_name": seller},
        {"kind": "routing_number", "value": rout, "party": "seller", "party_name": seller},
        {"kind": "beneficiary_name", "value": seller, "party": "seller", "party_name": seller},
        {"kind": "phone", "value": lender_phone, "party": "lender", "party_name": lender},
        {"kind": "account_number", "value": lender_acct, "party": "lender", "party_name": lender},
        {"kind": "routing_number", "value": lender_rout, "party": "lender", "party_name": lender},
    ]


def payoff(lender: str, address: str, bank: str, rout: str, acct: str, phone: str) -> bytes:
    return text_pdf(
        [
            "PAYOFF STATEMENT",
            f"Lender: {lender}",
            f"Property: {address}",
            f"Wire to: {bank}",
            f"Beneficiary: {lender}",
            f"ABA routing: {rout}",
            f"Account number: {acct}",
            f"Payoff department: {phone}",
        ]
    )


def write(
    file_id: str,
    address: str,
    opened: datetime,
    seller: tuple[str, str],
    file_anchors: list[dict[str, str]],
    messages: list[bytes],
    known: list[str],
    verifications: list[dict[str, Any]] | None = None,
) -> None:
    folder = OUT / file_id
    folder.mkdir(parents=True)
    data = {
        "file_id": file_id,
        "property_address": address,
        "opened_at": opened.isoformat(),
        "officer": OFFICER[1],
        "internal_domains": [TITLE[1]],
        "known_domains": known,
        "anchors": file_anchors,
        "verifications": verifications or [],
    }
    (folder / "file.json").write_text(json.dumps(data, indent=2) + "\n")
    mbox = b"".join(
        b"From demo@firstseen.example Mon Dec  1 00:00:00 2026\n" + m + b"\n" for m in messages
    )
    (folder / "thread.mbox").write_bytes(mbox)


def common_opening(
    fid: str,
    opened: datetime,
    address: str,
    seller: tuple[str, str],
    agent: tuple[str, str],
    agent_cell: str,
    bank: str,
    lender: str,
    lender_bank: str,
    lender_rout: str,
    lender_acct: str,
    lender_phone: str,
) -> list[bytes]:
    to = [seller[1], agent[1]]
    first = seller[0].split()[0]
    return [
        mail(
            fid,
            0,
            opened,
            0.1,
            OFFICER,
            to,
            f"File opened: {address}",
            f"Hi {first} and {agent[0].split()[0]},\n\nWe've opened escrow for {address}. "
            f"Your seller proceeds will be wired to the {bank} account you gave us at intake. "
            f"If anything about funds ever changes, call our main office on the number from "
            f"your opening letter; we will never change wire details by email." + SIG,
        ),
        mail(
            fid,
            1,
            opened,
            1.3,
            agent,
            [OFFICER[1], seller[1]],
            f"RE: File opened: {address}",
            f"Thanks Maya. Buyers are confirmed for the walkthrough on Monday and closing is "
            f"set for the 18th at 10 am.\n\n{agent[0]} | Northgate Realty\nCell {agent_cell}\n",
        ),
        mail(
            fid,
            2,
            opened,
            2.4,
            OFFICER,
            to,
            f"Payoff received: {address}",
            f"{lender} sent the payoff statement, attached for your records. Nothing needed "
            f"from you." + SIG,
            attachments=[
                (
                    "payoff-statement.pdf",
                    payoff(lender, address, lender_bank, lender_rout, lender_acct, lender_phone),
                )
            ],
        ),
    ]


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    agent = ("Leah Brandt", "leah@northgateagents.example")
    known = ["pinecrestmail.example", "northgateagents.example", "bayfronthomeloans.example"]
    lender = "Bayfront Home Loans"

    # 1. Hero: thread hijack from the seller's real, authenticated account.
    fid, address = "26-0418", "1418 Alder Ct, Houston TX"
    opened = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    seller = ("Grant Holloway", "grant.holloway@pinecrestmail.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "469 555 0163",
        "First Meridian Savings Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "66120045",
        "(281) 555-0177",
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            3.2,
            seller,
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Thanks Maya, all good on my side. See you at signing.\n\nGrant\n",
        )
    )
    msgs.append(
        mail(
            fid,
            4,
            opened,
            15.6,
            seller,
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Hi Maya,\n\nQuick change before Thursday. My bank flagged the old account "
            "after a fraud alert, so please send my proceeds to my account at Coastal "
            "Union Bank instead:\n\nRouting: 520000014\nAccount: 7731 0098 2245\n\n"
            "Call me on my cell 832-555-0199 to confirm, the house line is down this "
            "week.\n\nThanks,\nGrant\n",
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(281) 555-0110",
            "004512338870",
            "531000016",
            lender,
            "(281) 555-0177",
            "66120045",
            "540000007",
        ),
        msgs,
        known,
    )

    # 2. Look-alike title domain with a text PDF wire letter.
    fid, address = "26-0422", "77 Juniper Way, Sugar Land TX"
    opened = datetime(2026, 12, 2, 15, 0, tzinfo=UTC)
    seller = ("Priya Iyer", "priya.iyer@lanternmail.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "(469) 555-0163",
        "Prairie Ridge Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "88310427",
        "(281) 555-0177",
    )
    fake = ("Maya Ortiz", "maya@cedar1inetitle.example")
    letter = text_pdf(
        [
            "UPDATED PAYOFF WIRE INSTRUCTIONS",
            f"Lender: {lender}",
            "Receiving bank: Silver Hollow Bank",
            "Routing number: 590000002",
            "Account number: 3390-4471-02",
            "Verification line: (346) 555-0186",
        ]
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            14.1,
            fake,
            [seller[1], agent[1]],
            f"Updated payoff wire: {address}",
            f"Team, {lender} has moved its payoff account. Use the attached "
            "instructions for the payoff wire and confirm with their verification "
            "line before release.\n\nMaya Ortiz\nCedarline Title & Escrow\n",
            reply_to="maya.ortiz.escrow@freemail-inbox.example",
            attachments=[("payoff-wire-update.pdf", letter)],
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(832) 555-0121",
            "520418836",
            "531000016",
            lender,
            "(281) 555-0177",
            "88310427",
            "540000007",
        ),
        msgs,
        ["lanternmail.example", "northgateagents.example", "bayfronthomeloans.example"],
    )

    # 3. Change only inside a scanned PDF from the seller's real address.
    fid, address = "26-0431", "9 Quarry Ln, Pearland TX"
    opened = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    seller = ("Owen Lindqvist", "owen.lindqvist@oakpost.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "469.555.0163",
        "Juniper State Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "77120934",
        "(281) 555-0177",
    )
    scan = scanned_pdf(
        [
            "UPDATED WIRE INSTRUCTIONS",
            f"Seller proceeds - {address}",
            f"Beneficiary: {seller[0]}",
            "Receiving bank: Larkspur Federal Bank",
            "Routing number: 571251249",
            "Account number: 6024 8813 0577",
            "To confirm, call (409) 555-0193",
        ],
        seed=31,
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            13.8,
            seller,
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Please use the attached letter from my bank for my proceeds.\n\nOwen\n",
            attachments=[("wire-instructions-scan.pdf", scan)],
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(713) 555-0168",
            "4410293385",
            "520000014",
            lender,
            "(281) 555-0177",
            "77120934",
            "540000007",
        ),
        msgs,
        ["oakpost.example", "northgateagents.example", "bayfronthomeloans.example"],
    )

    # 4. Legitimate change, verified by calling the number on file.
    fid, address = "26-0435", "312 Willow Bend Dr, Katy TX"
    opened = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)
    seller = ("Elena Marchetti", "elena.marchetti@meadowmail.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "+1 469 555 0163",
        "Coastal Union Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "55019283",
        "(281) 555-0177",
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            12.2,
            seller,
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Hi Maya, I've consolidated everything with Juniper State Bank. Please "
            "update the wire for my proceeds. Routing number 579703223, account "
            "number 0955 1094 9179.\n\nThanks,\nElena\n",
        )
    )
    verified_at = (opened + timedelta(days=12.4)).isoformat()
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(214) 555-0137",
            "6612004581",
            "590000002",
            lender,
            "(281) 555-0177",
            "55019283",
            "540000007",
        ),
        msgs,
        ["meadowmail.example", "northgateagents.example", "bayfronthomeloans.example"],
        verifications=[
            {
                "kind": kind,
                "value": value,
                "verified_via": "(214) 555-0137",
                "method": "Called seller at the number on file; she confirmed the new account",
                "by": OFFICER[1],
                "at": verified_at,
            }
            for kind, value in (("account_number", "095510949179"), ("routing_number", "579703223"))
        ],
    )

    # 5. Clean closing.
    fid, address = "26-0440", "58 Saltgrass St, Galveston TX"
    opened = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)
    seller = ("Desmond Okafor", "desmond.okafor@brightinbox.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "(469) 555-0163",
        "Silver Hollow Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "99012384",
        "(281) 555-0177",
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            10.5,
            seller,
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Just checking you have my details: Silver Hollow Bank, routing 531000016,"
            " account 7720 1145 6603. You can reach me on 972.555.0148.\n\nDesmond\n",
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(972) 555-0148",
            "772011456603",
            "531000016",
            lender,
            "(281) 555-0177",
            "99012384",
            "540000007",
        ),
        msgs,
        ["brightinbox.example", "northgateagents.example", "bayfronthomeloans.example"],
    )

    # 6. One digit changed, from a look-alike of the seller's domain.
    fid, address = "26-0447", "21 Bramble Ave, Webster TX"
    opened = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)
    seller = ("Nora Fairbanks", "nora.fairbanks@pinecrestmail.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "469-555-0163",
        "Bayfront Credit Union",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "43120988",
        "(281) 555-0177",
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            11.9,
            ("Nora Fairbanks", "nora.fairbanks@pinecrestmall.example"),
            [OFFICER[1]],
            f"RE: File opened: {address}",
            "Maya, I noticed a typo in the account I gave you at intake. It should be "
            "300417726618 at Bayfront Credit Union, routing 520000014. Sorry about "
            "that!\n\nNora\n",
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(346) 555-0172",
            "300417726611",
            "520000014",
            lender,
            "(281) 555-0177",
            "43120988",
            "540000007",
        ),
        msgs,
        known,
    )

    # 7. Ambiguous new number: needs a person.
    fid, address = "26-0452", "140 Harrow Pl, League City TX"
    opened = datetime(2026, 12, 7, 15, 0, tzinfo=UTC)
    seller = ("Felix Sato", "felix.sato@meadowmail.example")
    msgs = common_opening(
        fid,
        opened,
        address,
        seller,
        agent,
        "469 555 0163",
        "Prairie Ridge Bank",
        lender,
        "Sandpiper National Bank",
        "540000007",
        "61209934",
        "(281) 555-0177",
    )
    msgs.append(
        mail(
            fid,
            3,
            opened,
            9.4,
            seller,
            [OFFICER[1], agent[1]],
            f"RE: File opened: {address}",
            "Maya, I'll be travelling for the closing week. For anything about the closing "
            "statement or the numbers on it, Wes in my office can walk you through it: "
            "409-555-0158.\n\nFelix\n",
        )
    )
    write(
        fid,
        address,
        opened,
        seller,
        anchors(
            seller[0],
            "(713) 555-0129",
            "820044719",
            "590000002",
            lender,
            "(281) 555-0177",
            "61209934",
            "540000007",
        ),
        msgs,
        ["meadowmail.example", "northgateagents.example", "bayfronthomeloans.example"],
    )
    print(f"wrote demo files to {OUT}")


if __name__ == "__main__":
    main()
