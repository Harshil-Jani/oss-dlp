"""Masking helpers. Previews keep at most the last 4 characters of a value."""

MAX_STARS = 16
SHORT_STARS = 4
MIN_LEN_TO_SHOW_TAIL = 8


def mask_token(value: str, prefix: str = "", *, max_stars: int = MAX_STARS) -> str:
    """Mask a secret token, keeping its public prefix and its last 4 characters.

    ``mask_token("AKIA...WXYZ", "AKIA")`` gives ``AKIA************WXYZ``. If the part after
    the prefix is too short to safely show a tail, all of it is masked.
    """
    body = value[len(prefix) :] if prefix and value.startswith(prefix) else value
    shown_prefix = prefix if prefix and value.startswith(prefix) else ""
    if len(body) < MIN_LEN_TO_SHOW_TAIL:
        return shown_prefix + "*" * min(len(body), max_stars)
    stars = min(len(body) - 4, max_stars)
    return shown_prefix + "*" * stars + body[-4:]


def mask_digits(value: str, *, mask_char: str = "X") -> str:
    """Mask every character except separators and the last 4 alphanumerics.

    ``"1234 5678 9012"`` gives ``"XXXX XXXX 9012"``.
    """
    alnum_positions = [i for i, ch in enumerate(value) if ch.isalnum()]
    keep = set(alnum_positions[-4:])
    return "".join(
        ch if (i in keep or not ch.isalnum()) else mask_char for i, ch in enumerate(value)
    )
