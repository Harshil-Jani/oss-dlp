from maskline.scanner.checksums import (
    luhn_check_digit,
    luhn_valid,
    verhoeff_check_digit,
    verhoeff_valid,
)


def test_verhoeff_known_vector():
    # Published Verhoeff example: 236 -> check digit 3.
    assert verhoeff_check_digit("236") == "3"
    assert verhoeff_valid("2363")
    assert not verhoeff_valid("2364")


def test_verhoeff_detects_single_digit_errors_and_transpositions():
    base = "23456789012"
    good = base + verhoeff_check_digit(base)
    assert verhoeff_valid(good)
    for i in range(len(good)):
        for d in "0123456789":
            if d != good[i]:
                assert not verhoeff_valid(good[:i] + d + good[i + 1 :])
    for i in range(len(good) - 1):
        if good[i] != good[i + 1]:
            swapped = good[:i] + good[i + 1] + good[i] + good[i + 2 :]
            assert not verhoeff_valid(swapped)


def test_luhn_known_test_cards():
    assert luhn_valid("4111111111111111")
    assert luhn_valid("378282246310005")
    assert luhn_valid("5555555555554444")
    assert not luhn_valid("4111111111111112")
    assert luhn_check_digit("411111111111111") == "1"


def test_rejects_non_digits():
    assert not luhn_valid("")
    assert not verhoeff_valid("12a4")
