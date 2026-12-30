from firstseen.core.models import ContactKind, ExtractedItem, Purpose
from firstseen.core.patterns import find_all
from firstseen.core.quotes import grounded


def kinds(text: str) -> set[tuple[ContactKind, str]]:
    return {(i.kind, i.value) for i in find_all(text)}


def test_finds_phone_routing_account() -> None:
    text = "Wire to account 004512338871, routing 531000016. Call (713) 555-0148 to confirm."
    found = kinds(text)
    assert (ContactKind.ACCOUNT, "004512338871") in found
    assert (ContactKind.ROUTING, "531000016") in found
    assert (ContactKind.PHONE, "(713) 555-0148") in found


def test_cue_on_previous_line_does_not_leak() -> None:
    found = kinds("Acct: 66120045\nPayoff desk: 1-281-555-0177")
    assert (ContactKind.PHONE, "1-281-555-0177") in found
    assert all(k is not ContactKind.ACCOUNT or v == "66120045" for k, v in found)


def test_callback_cue_sets_purpose() -> None:
    items = find_all("Please call 832.555.0199 to confirm the new account.")
    assert items[0].purpose is Purpose.CALLBACK


def test_invalid_routing_under_cue_is_still_reported() -> None:
    assert (ContactKind.ROUTING, "54000007") in kinds("Routing: 54000007")


def test_no_numbers_in_plain_text() -> None:
    assert find_all("Closing is Thursday at 10 at our office.") == []


def test_grounded_requires_verbatim_quote_and_value_inside() -> None:
    source = "Call our desk at (713) 555-0142.\nThanks"
    good = ExtractedItem(kind=ContactKind.PHONE, value="713-555-0142",
                         quote="Call our desk at (713) 555-0142.")
    invented = ExtractedItem(kind=ContactKind.PHONE, value="(713) 555-0148",
                             quote="Call our desk at (713) 555-0148.")
    wrong_value = ExtractedItem(kind=ContactKind.PHONE, value="(713) 555-0148",
                                quote="Call our desk at (713) 555-0142.")
    assert grounded(good, source)
    assert not grounded(invented, source)
    assert not grounded(wrong_value, source)


def test_grounded_tolerates_whitespace_and_smart_quotes() -> None:
    source = "Our  “closing desk”\nnumber is 713-555-0142."
    item = ExtractedItem(kind=ContactKind.PHONE, value="713-555-0142",
                         quote='Our "closing desk" number is 713-555-0142.')
    assert grounded(item, source)
