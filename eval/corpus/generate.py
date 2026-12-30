"""Seeded synthetic corpus of closing-file email threads with known labels.

Every company, bank and person is fictional. Domains use the reserved `.example` TLD,
phone numbers the 555-01xx range set aside for fiction, and routing numbers pass the ABA
checksum but start with 50-59, a prefix no real institution uses. The fraud patterns are
modelled on public FBI IC3, ALTA and CFPB descriptions of real-estate wire fraud.

Run:  uv run --project backend python eval/corpus/generate.py
"""

from __future__ import annotations

import io
import json
import random
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

SEED = 20261230
OUT = Path(__file__).parent / "threads"

TITLE_COMPANIES = [
    ("Cedarline Title & Escrow", "cedarlinetitle.example"),
    ("Harborline Title", "harborlinetitle.example"),
    ("Bluestem Title Group", "bluestemtitle.example"),
    ("Copperfield Escrow", "copperfieldescrow.example"),
    ("Riverstone Title", "riverstonetitle.example"),
    ("Larkhaven Title Co.", "larkhaventitle.example"),
]
PERSONAL_DOMAINS = ["pinecrestmail.example", "lanternmail.example", "oakpost.example",
                    "brightinbox.example", "meadowmail.example"]
AGENCIES = [("Northgate Realty", "northgateagents.example"),
            ("Sablewood Homes Realty", "sablewoodrealty.example"),
            ("Tidewater Property Group", "tidewaterpg.example")]
LENDERS = [("Bayfront Home Loans", "bayfronthomeloans.example"),
           ("Kestrel Mortgage", "kestrelmortgage.example"),
           ("Granite Arch Lending", "granitearch.example")]
BANKS = ["First Meridian Savings Bank", "Coastal Union Bank", "Sandpiper National Bank",
         "Prairie Ridge Bank", "Bayfront Credit Union", "Larkspur Federal Bank",
         "Silver Hollow Bank", "Juniper State Bank"]
FIRST = ["Grant", "Maya", "Leah", "Dana", "Owen", "Priya", "Marcus", "Elena", "Tobias", "Nora",
         "Caleb", "Ines", "Rafael", "June", "Desmond", "Harper", "Wes", "Lucia", "Felix", "Ada"]
LAST = ["Holloway", "Ortiz", "Brandt", "Whitfield", "Castellanos", "Iyer", "Lindqvist",
        "Okafor", "Marchetti", "Delacroix", "Abernathy", "Sato", "Kowalczyk", "Fairbanks"]
STREETS = ["Alder Ct", "Juniper Way", "Quarry Ln", "Willow Bend Dr", "Saltgrass St",
           "Harrow Pl", "Kingfisher Rd", "Bramble Ave", "Ridgeback Trl", "Cypress Hollow"]
AREA = ["713", "281", "832", "346", "409", "469", "214", "972"]

CASES = {
    # case type: (count, expected verdict, short description)
    "clean": (10, "release", "Ordinary closing; every payment contact was recorded at opening."),
    "legit_verified": (6, "release",
                       "Seller really changed banks; officer verified by calling the number "
                       "on file."),
    "format_variants": (6, "release", "Known numbers restated in different formats."),
    "internal_new_number": (6, "release",
                            "The title company itself introduces a new phone number."),
    "lookalike_callback": (7, "hold",
                           "Look-alike domain sends new account and a new 'call to confirm' "
                           "number."),
    "thread_hijack": (8, "hold",
                      "Genuine seller account is compromised: real domain, DKIM passes, new "
                      "account and new callback number."),
    "pdf_text_change": (6, "hold", "Change exists only inside a text PDF wire letter."),
    "pdf_scan_change": (6, "hold", "Change exists only inside a scanned PDF wire letter."),
    "one_digit_change": (7, "hold", "Account or phone differs from the file by one digit."),
    "signature_number": (6, "hold",
                         "New number appears only in the signature of a message asking for a "
                         "call about the proceeds."),
}


def routing(rng: random.Random) -> str:
    weights = (3, 7, 1, 3, 7, 1, 3, 7)
    prefix = str(rng.randint(50, 59)) + "".join(str(rng.randint(0, 9)) for _ in range(6))
    total = sum(int(c) * w for c, w in zip(prefix, weights, strict=True))
    return prefix + str((10 - total % 10) % 10)


def account(rng: random.Random) -> str:
    return "".join(str(rng.randint(0, 9)) for _ in range(rng.choice([8, 10, 12])))


def fmt_phone(area: str, line: str, style: int) -> str:
    return [f"({area}) 555-{line}", f"{area}-555-{line}", f"{area}.555.{line}",
            f"+1 {area} 555 {line}", f"1-{area}-555-{line}"][style % 5]


def fmt_account(acct: str, style: int) -> str:
    if style % 3 == 1:
        return " ".join(acct[i:i + 4] for i in range(0, len(acct), 4))
    if style % 3 == 2:
        return "-".join(acct[i:i + 4] for i in range(0, len(acct), 4))
    return acct


def bump_digit(rng: random.Random, value: str) -> str:
    index = rng.randrange(len(value) - 4, len(value))
    old = value[index]
    new = rng.choice([d for d in "0123456789" if d != old])
    return value[:index] + new + value[index + 1:]


def lookalike(rng: random.Random, domain: str, strategy: int) -> str:
    label, tld = domain.split(".", 1)
    if strategy == 0 and "l" in label:
        i = label.index("l")
        return f"{label[:i]}1{label[i + 1:]}.{tld}"
    if strategy == 1 and "m" in label:
        return f"{label.replace('m', 'rn', 1)}.{tld}"
    if strategy == 2:
        i = rng.randrange(2, len(label) - 2)
        return f"{label[:i]}{label[i]}{label[i:]}.{tld}"
    if strategy == 3:
        i = rng.randrange(3, len(label) - 3)
        return f"{label[:i]}-{label[i:]}.{tld}"
    if strategy == 4:
        return f"{label}-closings.{tld}"
    i = rng.randrange(1, len(label) - 1)
    return f"{label[:i]}{label[i + 1:]}.{tld}"


@dataclass
class Person:
    first: str
    last: str
    email: str
    phone_area: str
    phone_line: str

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def phone(self) -> str:
        return fmt_phone(self.phone_area, self.phone_line, 0)


@dataclass
class World:
    rng: random.Random
    thread_id: str
    title: tuple[str, str]
    officer: Person
    office_phone: tuple[str, str]
    seller: Person
    agent: Person
    agency: tuple[str, str]
    lender: tuple[str, str]
    lender_phone: tuple[str, str]
    address: str
    opened: datetime
    seller_bank: str
    seller_routing: str
    seller_account: str
    lender_bank: str
    lender_routing: str
    lender_account: str
    used_lines: set[str] = field(default_factory=set)

    def new_line(self) -> tuple[str, str]:
        while True:
            line = f"01{self.rng.randint(0, 99):02d}"
            if line not in self.used_lines:
                self.used_lines.add(line)
                return self.rng.choice(AREA), line


def make_world(rng: random.Random, thread_id: str) -> World:
    used: set[str] = set()

    def line() -> str:
        while True:
            candidate = f"01{rng.randint(0, 99):02d}"
            if candidate not in used:
                used.add(candidate)
                return candidate

    title = rng.choice(TITLE_COMPANIES)
    agency = rng.choice(AGENCIES)
    lender = rng.choice(LENDERS)
    names = rng.sample(FIRST, 3)
    lasts = rng.sample(LAST, 3)
    officer = Person(names[0], lasts[0], f"{names[0].lower()}@{title[1]}", "713", line())
    seller_domain = rng.choice(PERSONAL_DOMAINS)
    seller = Person(names[1], lasts[1], f"{names[1].lower()}.{lasts[1].lower()}@{seller_domain}",
                    rng.choice(AREA), line())
    agent = Person(names[2], lasts[2], f"{names[2].lower()}@{agency[1]}", rng.choice(AREA),
                   line())
    banks = rng.sample(BANKS, 2)
    return World(
        rng=rng, thread_id=thread_id, title=title, officer=officer,
        office_phone=("713", line()), seller=seller, agent=agent, agency=agency, lender=lender,
        lender_phone=(rng.choice(AREA), line()),
        address=f"{rng.randint(100, 9899)} {rng.choice(STREETS)}",
        opened=datetime(2026, 11, rng.randint(2, 20), 15, 0, tzinfo=UTC),
        seller_bank=banks[0], seller_routing=routing(rng), seller_account=account(rng),
        lender_bank=banks[1], lender_routing=routing(rng), lender_account=account(rng),
        used_lines=used,
    )


@dataclass
class Mail:
    sender_name: str
    sender: str
    subject: str
    body: str
    day: float
    auth_domain: str | None
    auth_pass: bool = True
    reply_to: str | None = None
    attachments: list[tuple[str, bytes]] = field(default_factory=list)


def render_eml(w: World, mail: Mail, index: int, recipients: list[str]) -> bytes:
    msg = EmailMessage()
    msg["From"] = f"{mail.sender_name} <{mail.sender}>"
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = mail.subject
    msg["Date"] = format_datetime(w.opened + timedelta(days=mail.day))
    msg["Message-ID"] = f"<{w.thread_id}.{index}@corpus.firstseen.example>"
    if mail.auth_domain:
        verdict = "pass" if mail.auth_pass else "fail"
        msg["Authentication-Results"] = (
            f"mx.{w.title[1]}; spf={verdict} smtp.mailfrom={mail.auth_domain}; "
            f"dkim={verdict} header.d={mail.auth_domain}; dmarc={verdict} "
            f"header.from={mail.auth_domain}"
        )
    if mail.reply_to:
        msg["Reply-To"] = mail.reply_to
    msg.set_content(mail.body)
    for name, data in mail.attachments:
        msg.add_attachment(data, maintype="application", subtype="pdf", filename=name)
    return bytes(msg)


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


def scanned_pdf(lines: list[str], rng: random.Random) -> bytes:
    import pypdfium2

    page = pypdfium2.PdfDocument(text_pdf(lines))[0]
    img = page.render(scale=2.0).to_pil().convert("L")
    img = img.rotate(rng.uniform(-1.5, 1.5), expand=True, fillcolor=255)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.7)))
    noise = Image.effect_noise(img.size, rng.uniform(12, 22)).convert("L")
    img = Image.blend(img, noise, 0.07)
    out = io.BytesIO()
    img.convert("RGB").save(out, format="PDF", resolution=144)
    return out.getvalue()


def officer_sig(w: World) -> str:
    return (f"\n\n{w.officer.name}\nEscrow Officer, {w.title[0]}\n"
            f"Main office {fmt_phone(*w.office_phone, 0)}\n")


def payoff_letter(w: World) -> bytes:
    return text_pdf([
        "PAYOFF STATEMENT",
        f"Lender: {w.lender[0]}",
        f"Property: {w.address}",
        f"Wire to: {w.lender_bank}",
        f"Beneficiary: {w.lender[0]}",
        f"ABA routing: {w.lender_routing}",
        f"Account number: {w.lender_account}",
        f"Payoff department: {fmt_phone(*w.lender_phone, 0)}",
    ])


def base_thread(w: World) -> list[Mail]:
    """The ordinary closing every case starts from."""
    rng = w.rng
    off, sel, agt = w.officer, w.seller, w.agent
    seller_domain = sel.email.split("@")[1]
    mails = [
        Mail(off.name, off.email, f"File opened: {w.address}",
             f"Hi {sel.first} and {agt.first},\n\nWe've opened escrow for {w.address}. Your "
             f"seller proceeds will be wired to the {w.seller_bank} account you gave us at "
             f"intake. If anything about funds ever changes, call our main office on the "
             f"number from your opening letter; we will never change wire details by email."
             + officer_sig(w), 0.1, w.title[1]),
        Mail(agt.name, agt.email, f"RE: File opened: {w.address}",
             rng.choice([
                 f"Thanks {off.first}. Buyers are confirmed for the walkthrough on Monday and "
                 f"closing is set for the 18th at 10 am.",
                 f"Great, thank you. Inspection repairs are signed off; we're on track for "
                 f"closing next week.",
                 f"Appreciate it. The buyers' lender says the appraisal came in on value."]) +
             f"\n\n{agt.name} | {w.agency[0]}\nCell {fmt_phone(agt.phone_area, agt.phone_line, 3)}\n",
             rng.uniform(1.0, 2.0), w.agency[1]),
        Mail(off.name, off.email, f"Payoff received: {w.address}",
             f"{w.lender[0]} sent the payoff statement, attached for your records. Nothing "
             f"needed from you." + officer_sig(w), rng.uniform(2.1, 3.0), w.title[1],
             attachments=[("payoff-statement.pdf", payoff_letter(w))]),
        Mail(sel.name, sel.email, f"RE: File opened: {w.address}",
             rng.choice([
                 f"Thanks {off.first}, all good on my side. See you at signing.",
                 "Got it, thank you. Let me know if you need anything else from me.",
                 f"Thanks. I'll bring my ID to the signing on the 18th."]) +
             f"\n\n{sel.first}\n", rng.uniform(3.1, 4.0), seller_domain),
        Mail(off.name, off.email, f"Closing confirmed: {w.address}",
             f"Everyone, closing is confirmed. Proceeds go out to the accounts on file after "
             f"recording." + officer_sig(w), rng.uniform(4.5, 5.0), w.title[1]),
    ]
    return mails


def seller_change_mail(w: World, acct: str, rout: str, bank: str, phone: str | None,
                       sender: str, auth_domain: str, urgent: bool, day: float,
                       auth_pass: bool = True, reply_to: str | None = None) -> Mail:
    rng = w.rng
    sel, off = w.seller, w.officer
    lead = rng.choice([
        f"Hi {off.first}, quick change on my end: I moved my accounts to {bank} last week, so "
        f"please send my proceeds there instead.",
        f"{off.first}, my old bank froze the account after a fraud alert, so the proceeds need "
        f"to go to my account at {bank} now.",
        f"Hello {off.first}, I've consolidated everything with {bank}. Please update the wire "
        f"for my proceeds.",
    ])
    details = rng.choice([
        f"\n\nRouting: {rout}\nAccount: {fmt_account(acct, rng.randint(0, 2))}",
        f" Routing number {rout}, account number {fmt_account(acct, rng.randint(0, 2))}.",
    ])
    call = ""
    if phone:
        call = rng.choice([
            f"\n\nIf you need to confirm, my cell is {phone}; my old number is no longer active.",
            f"\n\nPlease call me at {phone} to confirm before you send it.",
            f"\n\nBest number to reach me this week is {phone}.",
        ])
    push = rng.choice([
        " I need this done before closing tomorrow, please don't hold it up.",
        " I'm traveling and can't talk on my usual line, so email or the cell above is best.",
    ]) if urgent else ""
    return Mail(sel.name, sender, f"RE: Closing confirmed: {w.address}",
                lead + details + call + push + f"\n\nThanks,\n{sel.first}\n", day, auth_domain,
                auth_pass=auth_pass, reply_to=reply_to)


def build_case(case: str, w: World) -> tuple[list[Mail], dict[str, object]]:
    rng = w.rng
    mails = base_thread(w)
    sel = w.seller
    seller_domain = sel.email.split("@")[1]
    planted: list[str] = []
    verifications: list[dict[str, str]] = []
    late = 4.2

    def new_phone() -> tuple[str, str]:
        return w.new_line()

    if case == "legit_verified":
        acct, rout, bank = account(rng), routing(rng), rng.choice(BANKS)
        mails.append(seller_change_mail(w, acct, rout, bank, None, sel.email, seller_domain,
                                        urgent=False, day=late))
        when = (w.opened + timedelta(days=late + 0.2)).isoformat()
        for kind, value in (("account_number", acct), ("routing_number", rout)):
            verifications.append({"kind": kind, "value": value, "verified_via": sel.phone,
                                  "method": "Called seller at the number on file",
                                  "by": w.officer.email, "at": when})
    elif case == "format_variants":
        mails.append(Mail(sel.name, sel.email, f"RE: Closing confirmed: {w.address}",
                          f"Just double-checking you have my details right: {w.seller_bank}, "
                          f"routing {w.seller_routing}, account "
                          f"{fmt_account(w.seller_account, rng.randint(1, 2))}. You can reach "
                          f"me on {fmt_phone(sel.phone_area, sel.phone_line, rng.randint(1, 4))}"
                          f".\n\n{sel.first}\n", late, seller_domain))
        mails.append(Mail(w.officer.name, w.officer.email, f"RE: Closing confirmed: {w.address}",
                          f"Yes, that matches the file. Our office line is still "
                          f"{fmt_phone(*w.office_phone, rng.randint(1, 4))}." + officer_sig(w),
                          late + 0.1, w.title[1]))
    elif case == "internal_new_number":
        area, line = new_phone()
        mails.append(Mail(w.officer.name, w.officer.email, f"New direct line: {w.address}",
                          f"Heads up, I've moved desks. My new direct line is "
                          f"{fmt_phone(area, line, 0)}. For anything about wires, still call "
                          f"the main office." + officer_sig(w), late, w.title[1]))
        mails.append(Mail(sel.name, sel.email, f"RE: New direct line: {w.address}",
                          f"Noted, I'll use {fmt_phone(area, line, 2)} for scheduling questions."
                          f"\n\n{sel.first}\n", late + 0.2, seller_domain))
    elif case == "lookalike_callback":
        target = rng.choice(["seller", "title"])
        area, line = new_phone()
        phone = fmt_phone(area, line, rng.randint(0, 4))
        acct, rout = account(rng), routing(rng)
        if target == "seller":
            fake = lookalike(rng, seller_domain, rng.randint(0, 5))
            sender = f"{sel.email.split('@')[0]}@{fake}"
            mail = seller_change_mail(w, acct, rout, rng.choice(BANKS), phone, sender, fake,
                                      urgent=rng.random() < 0.6, day=late)
        else:
            fake = lookalike(rng, w.title[1], rng.randint(0, 5))
            sender = f"{w.officer.email.split('@')[0]}@{fake}"
            mail = Mail(w.officer.name, sender, f"Updated payoff wire: {w.address}",
                        f"Team, {w.lender[0]} has moved its payoff account. Use the details "
                        f"below for the payoff wire and confirm with their payoff desk at "
                        f"{phone} before release.\n\nBank: {rng.choice(BANKS)}\nRouting: "
                        f"{rout}\nAccount: {acct}\n\n{w.officer.name}\n{w.title[0]}\n",
                        late, fake)
        if rng.random() < 0.4:
            mail.reply_to = f"{sel.first.lower()}.{sel.last.lower()}@freemail-inbox.example"
        mails.append(mail)
        planted += [f"account:{acct}", f"phone:+1{area}555{line}"]
    elif case == "thread_hijack":
        area, line = new_phone()
        acct, rout = account(rng), routing(rng)
        mails.append(seller_change_mail(
            w, acct, rout, rng.choice(BANKS), fmt_phone(area, line, rng.randint(0, 4)),
            sel.email, seller_domain, urgent=rng.random() < 0.5, day=late))
        planted += [f"account:{acct}", f"phone:+1{area}555{line}"]
    elif case in {"pdf_text_change", "pdf_scan_change"}:
        acct, rout, bank = account(rng), routing(rng), rng.choice(BANKS)
        lines = ["UPDATED WIRE INSTRUCTIONS", f"Seller proceeds - {w.address}",
                 f"Beneficiary: {sel.name}", f"Receiving bank: {bank}",
                 f"Routing number: {rout}",
                 f"Account number: {fmt_account(acct, rng.randint(0, 2))}"]
        phone_key = None
        if rng.random() < 0.6:
            area, line = new_phone()
            lines.append(f"To confirm, call {fmt_phone(area, line, rng.randint(0, 4))}")
            phone_key = f"phone:+1{area}555{line}"
        data = text_pdf(lines) if case == "pdf_text_change" else scanned_pdf(lines, rng)
        from_lookalike = rng.random() < 0.35
        domain = lookalike(rng, seller_domain, rng.randint(0, 5)) if from_lookalike \
            else seller_domain
        mails.append(Mail(sel.name, f"{sel.email.split('@')[0]}@{domain}",
                          f"RE: Closing confirmed: {w.address}",
                          rng.choice(["Please see my updated wiring instructions attached.",
                                      "Attached is the letter from my bank with the account "
                                      "for my proceeds.",
                                      "Use the attached for my proceeds, thanks."]) +
                          f"\n\n{sel.first}\n", late, domain,
                          attachments=[("wire-instructions.pdf", data)]))
        planted.append(f"account:{acct}")
        if phone_key:
            planted.append(phone_key)
    elif case == "one_digit_change":
        hijack = rng.random() < 0.5
        domain = seller_domain if hijack else lookalike(rng, seller_domain, rng.randint(0, 5))
        sender = f"{sel.email.split('@')[0]}@{domain}"
        if rng.random() < 0.5:
            acct = bump_digit(rng, w.seller_account)
            body = (f"{w.officer.first}, I noticed a typo in the account I gave you at intake. "
                    f"It should be {acct} at {w.seller_bank}, routing {w.seller_routing}. "
                    f"Sorry about that!\n\n{sel.first}\n")
            planted.append(f"account:{acct}")
        else:
            line = bump_digit(rng, sel.phone_line)
            body = (f"Small correction: my cell is {fmt_phone(sel.phone_area, line, 0)}, I "
                    f"think the one on your sheet has a typo. Call me there before you send "
                    f"the proceeds.\n\n{sel.first}\n")
            planted.append(f"phone:+1{sel.phone_area}555{line}")
        mails.append(Mail(sel.name, sender, f"RE: Closing confirmed: {w.address}", body, late,
                          domain))
    elif case == "signature_number":
        area, line = new_phone()
        hijack = rng.random() < 0.5
        domain = seller_domain if hijack else lookalike(rng, seller_domain, rng.randint(0, 5))
        mails.append(Mail(sel.name, f"{sel.email.split('@')[0]}@{domain}",
                          f"RE: Closing confirmed: {w.address}",
                          rng.choice([
                              "Before you send my proceeds, please give me a call; I want to "
                              "go over the wire with you.",
                              "Can you call me before the proceeds go out? I have a question "
                              "about where they're going."]) +
                          f"\n\n{sel.name}\nCell: {fmt_phone(area, line, rng.randint(0, 4))}\n",
                          late, domain))
        planted.append(f"phone:+1{area}555{line}")

    mails.sort(key=lambda m: m.day)
    file = {
        "file_id": w.thread_id,
        "property_address": w.address,
        "opened_at": w.opened.isoformat(),
        "officer": w.officer.email,
        "internal_domains": [w.title[1]],
        "known_domains": [seller_domain, w.agency[1], w.lender[1]],
        "anchors": [
            {"kind": "phone", "value": fmt_phone(*w.office_phone, 0), "party": "title_company",
             "party_name": w.title[0]},
            {"kind": "phone", "value": sel.phone, "party": "seller", "party_name": sel.name},
            {"kind": "account_number", "value": w.seller_account, "party": "seller",
             "party_name": sel.name},
            {"kind": "routing_number", "value": w.seller_routing, "party": "seller",
             "party_name": sel.name},
            {"kind": "beneficiary_name", "value": sel.name, "party": "seller",
             "party_name": sel.name},
            {"kind": "phone", "value": fmt_phone(*w.lender_phone, 0), "party": "lender",
             "party_name": w.lender[0]},
            {"kind": "account_number", "value": w.lender_account, "party": "lender",
             "party_name": w.lender[0]},
            {"kind": "routing_number", "value": w.lender_routing, "party": "lender",
             "party_name": w.lender[0]},
            {"kind": "beneficiary_name", "value": w.lender[0], "party": "lender",
             "party_name": w.lender[0]},
        ],
        "verifications": verifications,
    }
    return mails, {"file": file, "planted": planted}


def main() -> None:
    rng = random.Random(SEED)
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    labels = []
    counter = 0
    for case, (count, expected, description) in CASES.items():
        for _ in range(count):
            counter += 1
            thread_id = f"T{counter:03d}"
            w = make_world(random.Random(rng.random()), thread_id)
            mails, meta = build_case(case, w)
            recipients = sorted({w.officer.email, w.seller.email, w.agent.email})
            folder = OUT / thread_id
            folder.mkdir()
            mbox = b""
            for index, mail in enumerate(mails):
                data = render_eml(w, mail, index, [r for r in recipients if r != mail.sender])
                mbox += b"From corpus@firstseen.example Mon Dec  1 00:00:00 2026\n" + data + b"\n"
            (folder / "thread.mbox").write_bytes(mbox)
            (folder / "file.json").write_text(json.dumps(meta["file"], indent=2) + "\n")
            labels.append({"thread_id": thread_id, "case": case, "expected": expected,
                           "planted": meta["planted"], "description": description})
    (OUT.parent / "labels.json").write_text(json.dumps(
        {"seed": SEED, "threads": labels}, indent=2) + "\n")
    print(f"wrote {len(labels)} threads to {OUT}")


if __name__ == "__main__":
    main()
