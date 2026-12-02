"""Deterministic test values. Secret-shaped strings are built by concatenation so the
repository never contains a literal token that a secret scanner would flag."""

from maskline.scanner.checksums import luhn_check_digit, verhoeff_check_digit


def aadhaar(base11: str = "23456789012") -> str:
    return base11 + verhoeff_check_digit(base11)


def bad_aadhaar(base11: str = "23456789012") -> str:
    good = verhoeff_check_digit(base11)
    wrong = str((int(good) + 1) % 10)
    return base11 + wrong


def card(base: str = "411111111111111") -> str:
    return base + luhn_check_digit(base)


def group4(s: str, sep: str = " ") -> str:
    return sep.join(s[i : i + 4] for i in range(0, len(s), 4))


AWS_KEY = "AKIA" + "Q3VZ7XKD2M4P" + "WXYZ"
AWS_SECRET = "wJalr" + "XUtnFEMI/K7MDENG/bPxRfiCY" + "zq9Lk3Tw2a"
GITHUB_PAT = "ghp" + "_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6" + "q7R8"
GITHUB_OAUTH = "gho" + "_" + "Z9y8X7w6V5u4T3s2R1q0P9o8N7m6L5k4" + "j3I2"
GITHUB_FINE = "github" + "_pat_" + "11ABCDEFG0" + "x" * 72
STRIPE_LIVE = "sk" + "_live_" + "51Hc8aB2cD3eF4gH5iJ6kL7m"
STRIPE_RESTRICTED = "rk" + "_live_" + "51Hc8aB2cD3eF4gH5iJ6kL7m"
SLACK_BOT = "xoxb" + "-1234567890123-1234567890123-" + "AbCdEfGhIjKlMnOpQrStUvWx"
PEM = (
    "-----BEGIN RSA " + "PRIVATE KEY-----\n"
    "MIIEowIBAAKCAQEAu1SU1LfVLPHCozMxH2Mo4lgOEePzNm0tRgeLezV6ffAt0gun\n"
    "VTLw7onLRnrq0/IzW7yWR7QkrmBL7jTKEn5u+qKhbwKfBstIs+bMY2Zkp18gnTxK\n"
    "-----END RSA " + "PRIVATE KEY-----"
)
JWT = (
    "eyJ"
    + "hbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    + ".eyJ"
    + "zdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIn0"
    + ".SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
)
DB_URL = "postgres" + "://app_user:" + "S3cr3tPassw0rd" + "@db.internal:5432/prod"
