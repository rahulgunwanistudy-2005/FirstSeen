from datetime import timedelta

from firstseen.core.ledger import (
    ContactStatus,
    EventType,
    build_ledger,
    verify_chain,
)
from firstseen.core.models import (
    Channel,
    ContactKind,
    DecisionAnswer,
    ExtractedItem,
    Location,
    Mention,
    MessageDecisions,
    Party,
    Purpose,
)
from firstseen.core.normalize import identity
from firstseen.core.policy import FindingLevel, WireStatus, evaluate
from tests.factories import OPENED, closing_file, verification


def mention(
    kind: ContactKind,
    value: str,
    *,
    day: int = 2,
    msg: str = "m1",
    sender: str = "grant@pinecrestmail.example",
    purpose: Purpose = Purpose.NONE,
    channel: Channel = Channel.EMAIL_BODY,
    party: Party = Party.SELLER,
) -> Mention:
    ident = identity(kind, value)
    assert ident
    item = ExtractedItem(
        kind=kind, value=value, quote=f"... {value} ...", purpose=purpose, party=party
    )
    return Mention(
        key=ident[0],
        kind=kind,
        display=ident[1],
        item=item,
        location=Location(message_id=msg),
        channel=channel,
        at=OPENED + timedelta(days=day),
        introduced_by=sender,
        segment_id=msg,
    )


def decisions(msg: str, change: float, ask: float, conf: float | None = None) -> MessageDecisions:
    def answer(q: str, p: float) -> DecisionAnswer:
        return DecisionAnswer(
            question=q,
            probability=p,
            confidence=conf if conf is not None else max(p, 1 - p),
            source="test",
        )

    return MessageDecisions(
        message_id=msg, answers=(answer("changes_payment", change), answer("asks_contact", ask))
    )


def test_anchors_and_first_seen() -> None:
    f = closing_file()
    ledger = build_ledger(
        f,
        [
            mention(ContactKind.PHONE, "713.555.0142"),
            mention(ContactKind.PHONE, "832-555-0199", day=3),
        ],
    )
    on_file = ledger.contact("phone:+17135550142")
    new = ledger.contact("phone:+18325550199")
    assert on_file and on_file.status is ContactStatus.ON_FILE and on_file.sightings == 1
    assert new and new.status is ContactStatus.NEW
    assert [e.type for e in ledger.events][-2:] == [EventType.SEEN_AGAIN, EventType.FIRST_SEEN]


def test_internal_first_appearance_is_trusted_but_later_repeat_is_not() -> None:
    f = closing_file()
    internal = mention(
        ContactKind.PHONE, "713-555-0150", msg="i1", sender="maya@cedarlinetitle.example", day=2
    )
    fraud = mention(ContactKind.PHONE, "832-555-0199", msg="x1", day=3)
    officer_repeats = mention(
        ContactKind.PHONE, "832-555-0199", msg="i2", sender="maya@cedarlinetitle.example", day=4
    )
    ledger = build_ledger(f, [internal, fraud, officer_repeats], frozenset({"i1", "i2"}))
    assert ledger.contact("phone:+17135550150").status is ContactStatus.INTERNAL  # type: ignore[union-attr]
    assert ledger.contact("phone:+18325550199").status is ContactStatus.NEW  # type: ignore[union-attr]


def test_verification_only_counts_through_a_number_on_file() -> None:
    good = closing_file((verification("773100982245", via="(281) 555-0110"),))
    bad = closing_file((verification("773100982245", via="832-555-0199"),))
    m = [mention(ContactKind.ACCOUNT, "7731 0098 2245", day=3)]
    assert build_ledger(good, m).contact("account:773100982245").status is ContactStatus.VERIFIED  # type: ignore[union-attr]
    ledger = build_ledger(bad, m)
    assert ledger.contact("account:773100982245").status is ContactStatus.NEW  # type: ignore[union-attr]
    assert ledger.events[-1].type is EventType.VERIFICATION_REJECTED


def test_chain_is_deterministic_and_tamper_evident() -> None:
    f = closing_file()
    ms = [mention(ContactKind.PHONE, "832-555-0199")]
    a, b = build_ledger(f, ms), build_ledger(f, ms)
    assert a.head_hash == b.head_hash
    assert verify_chain(f.file_id, a.events)
    forged = list(a.events)
    forged[-1] = forged[-1].model_copy(update={"display": "(713) 555-0142"})
    assert not verify_chain(f.file_id, forged)
    assert not verify_chain(f.file_id, list(reversed(a.events)))


def _verdict(ms: list[Mention], d: dict[str, MessageDecisions] | None = None, f=None):  # type: ignore[no-untyped-def]
    f = f or closing_file()
    ledger = build_ledger(f, ms)
    return evaluate(f, ledger, ms, d or {}, [], verify_chain(f.file_id, ledger.events))


def test_clear_when_everything_traces_to_the_file() -> None:
    v = _verdict(
        [
            mention(ContactKind.ACCOUNT, "004512338870"),
            mention(ContactKind.PHONE, "(713) 555-0142", purpose=Purpose.CALLBACK),
        ]
    )
    assert v.status is WireStatus.CLEAR and v.findings == ()


def test_new_account_holds_without_any_model() -> None:
    v = _verdict([mention(ContactKind.ACCOUNT, "004512338871")])
    assert v.status is WireStatus.HOLD
    assert v.findings[0].on_file and v.findings[0].on_file.display == "••••8870"
    assert "(281) 555-0110" in v.findings[0].action


def test_new_callback_number_holds() -> None:
    v = _verdict([mention(ContactKind.PHONE, "832-555-0199", purpose=Purpose.CALLBACK)])
    assert v.status is WireStatus.HOLD
    assert v.headline.endswith("Do not call it.")


def test_new_signature_number_depends_on_the_message() -> None:
    sig = mention(ContactKind.PHONE, "469-555-0163", purpose=Purpose.SIGNATURE)
    assert _verdict([sig], {"m1": decisions("m1", 0.96, 0.2)}).status is WireStatus.HOLD
    scheduling = _verdict([sig], {"m1": decisions("m1", 0.02, 0.03)})
    assert scheduling.status is WireStatus.CLEAR
    assert scheduling.findings[0].level is FindingLevel.NOTE


def test_unsure_or_missing_model_goes_to_review() -> None:
    sig = mention(ContactKind.PHONE, "469-555-0163", purpose=Purpose.SIGNATURE)
    assert _verdict([sig], {"m1": decisions("m1", 0.3, 0.3, conf=0.6)}).status is WireStatus.REVIEW
    assert _verdict([sig], {}).status is WireStatus.REVIEW


def test_invalid_routing_holds() -> None:
    v = _verdict([mention(ContactKind.ROUTING, "54000007")])
    assert v.status is WireStatus.HOLD and "checksum" in v.findings[0].reason


def test_verified_change_releases() -> None:
    f = closing_file((verification("773100982245", via="(281) 555-0110"),))
    v = _verdict([mention(ContactKind.ACCOUNT, "773100982245", day=3)], f=f)
    assert v.status is WireStatus.CLEAR


def test_broken_chain_holds() -> None:
    f = closing_file()
    ledger = build_ledger(f, [])
    v = evaluate(f, ledger, [], {}, [], chain_ok=False)
    assert v.status is WireStatus.HOLD
