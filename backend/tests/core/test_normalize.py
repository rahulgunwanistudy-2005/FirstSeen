import pytest
from hypothesis import given
from hypothesis import strategies as st

from firstseen.core.models import ContactKind
from firstseen.core.normalize import (
    INVALID_ROUTING_PREFIX,
    aba_checksum_ok,
    identity,
    mask_account,
    normalize_name,
)


@pytest.mark.parametrize(
    "raw",
    [
        "(713) 555-0142",
        "713.555.0142",
        "+1 713 555 0142",
        "713-555-0142 ext. 4",
        "１(713)５５５-0142",
    ],
)
def test_phone_formats_share_one_key(raw: str) -> None:
    assert identity(ContactKind.PHONE, raw) == ("phone:+17135550142", "(713) 555-0142")


def test_one_digit_change_is_a_different_phone() -> None:
    a = identity(ContactKind.PHONE, "(713) 555-0142")
    b = identity(ContactKind.PHONE, "(713) 555-0148")
    assert a and b and a[0] != b[0]


def test_account_spacing_merges_but_digits_do_not() -> None:
    assert identity(ContactKind.ACCOUNT, "7731 0098 2245") == identity(
        ContactKind.ACCOUNT, "773100982245"
    )
    assert identity(ContactKind.ACCOUNT, "004512338870") != identity(
        ContactKind.ACCOUNT, "004512338871"
    )


def test_aba_checksum() -> None:
    assert aba_checksum_ok("531000016")
    assert not aba_checksum_ok("531000014")
    assert not aba_checksum_ok("54000007")


def test_bad_routing_is_kept_as_invalid_not_dropped() -> None:
    ident = identity(ContactKind.ROUTING, "54000007")
    assert ident is not None and ident[0] == f"{INVALID_ROUTING_PREFIX}54000007"


def test_mask_account() -> None:
    assert mask_account("004512338870") == "••••8870"
    assert mask_account("123") == "•••"


def test_names_ignore_initials_case_and_suffixes() -> None:
    assert normalize_name("Grant L. Holloway") == normalize_name("GRANT HOLLOWAY")
    assert normalize_name("Juniper Way Holdings, LLC") == "juniper way holdings"


def test_phone_keys_are_namespaced_from_accounts() -> None:
    phone = identity(ContactKind.PHONE, "7135550142")
    account = identity(ContactKind.ACCOUNT, "7135550142")
    assert phone and account and phone[0] != account[0]


@given(st.integers(min_value=0, max_value=99_999_999))
def test_checksum_digit_is_unique(prefix: int) -> None:
    eight = f"{prefix:08d}"
    valid = [d for d in range(10) if aba_checksum_ok(f"{eight}{d}")]
    assert len(valid) == 1
