import pytest

from firstseen.core.forensics import Signal, inspect_thread, lookalike_of
from firstseen.core.ingest import (
    IngestError,
    html_to_text,
    parse_auth_results,
    parse_eml,
    parse_mbox,
    parse_pasted,
    split_quoted,
    thread_order,
)
from firstseen.core.models import AuthVerdict
from tests.factories import closing_file, eml, message


def test_parse_eml_reads_headers_body_and_auth() -> None:
    m = message("Hello\nCall 713-555-0142", reply_to="other@elsewhere.example")
    assert m.sender_address == "grant@pinecrestmail.example"
    assert m.reply_to == "other@elsewhere.example"
    assert m.auth.dkim is AuthVerdict.PASS
    assert m.auth.dkim_domain == "pinecrestmail.example"
    assert "713-555-0142" in m.new_text


def test_quoted_history_is_separated() -> None:
    body = "New number is 832-555-0199.\n\nOn Mon, Dec 1, 2026, Maya wrote:\n> call 713-555-0142"
    new, quoted = split_quoted(body)
    assert "832-555-0199" in new and "713-555-0142" not in new
    assert "713-555-0142" in quoted


def test_gt_quoted_lines_are_separated() -> None:
    new, quoted = split_quoted("Sounds good.\n> old line 713-555-0142\nThanks")
    assert "713-555-0142" in quoted and "Thanks" in new


def test_auth_results_failures() -> None:
    auth = parse_auth_results(["mx; spf=softfail smtp.mailfrom=x; dkim=fail; dmarc=fail"])
    assert (auth.spf, auth.dkim, auth.dmarc) == (
        AuthVerdict.SOFTFAIL,
        AuthVerdict.FAIL,
        AuthVerdict.FAIL,
    )


def test_html_only_body() -> None:
    assert "Call 713-555-0142" in html_to_text("<p>Call <b>713-555-0142</b></p><style>x</style>")


def test_empty_and_senderless_messages_are_rejected() -> None:
    with pytest.raises(IngestError):
        parse_eml(b"")
    with pytest.raises(IngestError):
        parse_eml(b"Subject: hi\n\nno sender")


def test_mbox_and_idempotent_order() -> None:
    a = eml("first", day=2)
    b = eml("second", day=3)
    mbox = b"From x Mon Dec 1 00:00:00 2026\n" + b + b"\nFrom y Mon Dec 1 00:00:00 2026\n" + a
    messages = parse_mbox(mbox)
    ordered = thread_order(messages + messages)
    assert [m.new_text for m in ordered] == ["first", "second"]


def test_pasted_thread_splits_on_header_blocks() -> None:
    text = (
        "From: Grant <grant@pinecrestmail.example>\nSent: Mon, 07 Dec 2026 10:00:00 +0000\n"
        "Subject: RE: wire\n\nNew cell 832-555-0199\n\n"
        "From: Maya <maya@cedarlinetitle.example>\nSent: Sun, 06 Dec 2026 10:00:00 +0000\n"
        "Subject: wire\n\nCall 713-555-0142\n"
    )
    messages = thread_order(parse_pasted(text))
    assert [m.sender_address for m in messages] == [
        "maya@cedarlinetitle.example",
        "grant@pinecrestmail.example",
    ]


def test_lookalike_domains() -> None:
    trusted = {"cedarlinetitle.example"}
    assert lookalike_of("cedar1inetitle.example", trusted) == "cedarlinetitle.example"
    assert lookalike_of("cеdarlinetitle.example", trusted) == "cedarlinetitle.example"
    assert lookalike_of("cedarlinetitle.example", trusted) is None
    assert lookalike_of("riverbendbank.example", trusted) is None


def test_inspect_thread_signals() -> None:
    spoof = message(
        "Use the attached.",
        sender="Maya <maya@cedar1inetitle.example>",
        auth="mx; spf=fail; dkim=none; dmarc=fail",
        reply_to="maya.ortiz@freemail.example",
    )
    signals = {f.signal for f in inspect_thread(closing_file(), [spoof])}
    assert {
        Signal.LOOKALIKE_DOMAIN,
        Signal.SPF_FAIL,
        Signal.DMARC_FAIL,
        Signal.REPLY_TO_MISMATCH,
        Signal.NEW_SENDING_DOMAIN,
    } <= signals


def test_hijack_from_genuine_account_has_no_header_signal() -> None:
    hijack = message("Call my cell 832-555-0199 to confirm the new account.")
    assert inspect_thread(closing_file(), [hijack]) == []
