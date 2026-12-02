import pytest

from maskline.scanner import Confidence, scan
from maskline.scanner.checksums import luhn_valid, verhoeff_valid
from tests import fixtures as fx

AADHAAR = fx.aadhaar()  # 234567890124


def kinds(text):
    return [(f.entity_type, f.confidence) for f in scan(text)]


# Aadhaar -------------------------------------------------------------------


def test_aadhaar_grouped_is_high_and_masked():
    text = "id: " + fx.group4(AADHAAR)
    [f] = scan(text)
    assert (f.entity_type, f.confidence) == ("aadhaar", Confidence.HIGH)
    assert f.masked == "XXXX XXXX " + AADHAAR[-4:]
    assert f.fingerprint_input() == AADHAAR


def test_aadhaar_hyphen_grouped_is_high():
    assert kinds(fx.group4(AADHAAR, "-")) == [("aadhaar", Confidence.HIGH)]


def test_aadhaar_bare_with_context_is_high():
    assert kinds(f"Customer Aadhaar no {AADHAAR} verified") == [("aadhaar", Confidence.HIGH)]
    assert kinds(f"आधार {AADHAAR}") == [("aadhaar", Confidence.HIGH)]


def test_aadhaar_bare_without_context_is_low():
    assert kinds(f"ref {AADHAAR} done") == [("aadhaar", Confidence.LOW)]


def test_aadhaar_bad_checksum_not_reported():
    bad = fx.bad_aadhaar()
    assert not verhoeff_valid(bad)
    assert scan(f"aadhaar {fx.group4(bad)}") == []


@pytest.mark.parametrize("first", ["0", "1"])
def test_aadhaar_cannot_start_with_0_or_1(first):
    base = first + "3456789012"
    assert scan(f"aadhaar {fx.group4(fx.aadhaar(base))}") == []


def test_aadhaar_mixed_separators_not_grouped():
    a = AADHAAR
    text = f"{a[:4]} {a[4:8]}-{a[8:]}"
    assert all(f.entity_type != "aadhaar" or not f.is_high for f in scan(text))


def test_aadhaar_inside_longer_number_not_reported():
    assert scan("9" + AADHAAR + "9") == []
    assert scan("ORD" + AADHAAR) == []


# PAN -----------------------------------------------------------------------


def test_pan_valid():
    [f] = scan("PAN: ABCPE1234F")
    assert (f.entity_type, f.confidence) == ("pan", Confidence.HIGH)
    assert f.masked == "XXXXXX234F"


@pytest.mark.parametrize(
    "text",
    [
        "ABCDE1234F",  # D is not a valid holder type
        "ABCXE1234F",  # X is not a valid holder type
        "abcpe1234f",  # lowercase
        "ABCPE12345",  # wrong shape
        "XABCPE1234F",  # longer token
    ],
)
def test_pan_invalid(text):
    assert scan(text) == []


# Cards ---------------------------------------------------------------------


def test_card_grouped_is_high():
    c = fx.card()
    [f] = scan("pay with " + fx.group4(c))
    assert (f.entity_type, f.confidence) == ("card_number", Confidence.HIGH)
    assert f.masked == "XXXX XXXX XXXX " + c[-4:]


def test_card_bare_with_context_is_high():
    assert kinds("credit card 4111111111111111") == [("card_number", Confidence.HIGH)]


def test_card_bare_without_context_is_low():
    assert kinds("item 4111111111111111") == [("card_number", Confidence.LOW)]


def test_amex_grouping():
    assert kinds("3782 822463 10005") == [("card_number", Confidence.HIGH)]


def test_card_bad_luhn_not_reported():
    assert not luhn_valid("4111111111111112")
    assert scan("card 4111 1111 1111 1112") == []


def test_card_not_mistaken_for_aadhaar():
    # A grouped card contains 12-digit runs; only the card should be reported.
    c = fx.card("234567890124111")
    assert [f.entity_type for f in scan(fx.group4(c))] == ["card_number"]


def test_masking_keeps_only_last_four():
    c = fx.card()
    [f] = scan("card " + c)
    assert f.masked == "XXXXXXXXXXXX" + c[-4:]


# False positives -----------------------------------------------------------


def test_random_12_digit_numbers_fail_checksum_most_of_the_time():
    # Fixed list, not random: every number below fails Verhoeff and must not be reported.
    numbers = ["283746519283", "564738291047", "918273645501", "777766665555", "300000000001"]
    failing = [n for n in numbers if not verhoeff_valid(n)]
    assert len(failing) >= 4
    for n in failing:
        assert scan(f"value {n} and aadhaar context") == [], n


def test_order_ids():
    for text in ["Order #ORD-2024-118273", "order id 4048123987", "INV/2026/00012345"]:
        assert scan(text) == [], text


def test_phone_numbers():
    for text in ["+91 98200 12345", "+919820012345", "call 9820012345", "022-2345-6789"]:
        assert scan(text) == [], text


def test_91_mobile_written_as_12_digits_without_context_ignored():
    # A 12-digit 91-prefixed mobile that passes Verhoeff, to prove the phone rule.
    n = fx.aadhaar("91982001234")
    assert scan(f"reach me at {n}") == []
    assert kinds(f"aadhaar {n}") == [("aadhaar", Confidence.HIGH)]


def test_timestamps():
    for text in [
        "ts=1733212345678",  # epoch millis
        "1733212345",  # epoch seconds
        "20241203101500",  # YYYYMMDDhhmmss
        "2024-12-03T10:15:00Z",
        "1764720000.123456",  # Slack message ts
    ]:
        assert scan(text) == [], text


def test_multiple_findings_ordered_by_position():
    text = f"PAN ABCPE1234F and aadhaar {fx.group4(AADHAAR)} and {fx.AWS_KEY}"
    assert [f.entity_type for f in scan(text)] == ["pan", "aadhaar", "aws_access_key_id"]
