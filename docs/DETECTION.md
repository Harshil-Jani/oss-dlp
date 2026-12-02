# Detection rules

The scanner (`ossdlp/scanner/`) is a plain library with no network access.
`scan(text)` returns findings with entity type, span, confidence (`high` / `low`) and a
masked preview. Raw values never leave the process except as an HMAC fingerprint.

## Confidence

| Entity | Reported when | High confidence when |
|---|---|---|
| AWS access key id | `AKIA`/`ASIA`/`ABIA`/`ACCA`/`A3T.` + 16 chars of `A-Z2-7`; AWS doc sample keys ending `EXAMPLE` are skipped | always |
| AWS secret access key | 40 base64 chars right after a context phrase (`aws ... secret`, `secret access key`, `aws_secret_access_key`) | always (no context = not reported) |
| GitHub token | `ghp_` / `gho_` + 36, `github_pat_` + 82 | always |
| Stripe key | `sk_live_` / `rk_live_` (test keys are ignored) | always |
| Slack token | `xoxb-`, `xoxa-`, `xoxp-`, `xoxr-`, `xoxs-` + digits + body | always |
| Private key | full PEM `BEGIN ... PRIVATE KEY` to `END ... PRIVATE KEY` block | always |
| DB URL with password | postgres, mysql, mariadb, mongodb, redis, amqp, mssql URLs with `user:password@`; placeholders (`password`, `${VAR}`, `<pw>`, `****`) skipped | always |
| JWT | `eyJ...` three-part token | always |
| Aadhaar | 12 digits, first digit 2-9, **Verhoeff checksum passes** | written as `XXXX XXXX XXXX` / `XXXX-XXXX-XXXX`, or a context word (aadhaar, aadhar, uid, uidai, enrolment, आधार) within 40 chars |
| PAN | `AAAAA9999A` with a valid 4th-character holder type (A B C F G H J L P T K) | always |
| Card number | 13-19 digits, **Luhn passes**, first digit 2-6 (major networks) | usual grouping (4-4-4-4, 4-6-5, ...) or a context word (card, credit, debit, visa, cvv, expiry, ...) within 40 chars |

A failed checksum means **no finding at all**, not a low one. Otherwise roughly every
order id would alert the admin.

## Noise cuts

- Digit runs are matched on whole numbers only: a 12-digit Aadhaar is never pulled out of
  a longer number or a card, and `ORD123...` style ids are skipped.
- A bare 12-digit number that looks like `91` + a mobile number (`91[6-9]` + 9 digits) is
  skipped unless grouped or next to an Aadhaar context word.
- Numbers right after `+` are treated as phone numbers.
- Card candidates starting 0, 1, 7, 8 or 9 are skipped (this also drops 13-digit
  millisecond timestamps), as are `YYYYMMDDhhmmss` timestamps and single repeated digits.
- Where two findings overlap, the high-confidence one wins, then the longer one.

About 1 in 10 random 12-digit numbers starting 2-9 passes Verhoeff by chance. Those come out
as **low** confidence (admin alert only, never deleted) unless grouped or next to a context
word.

## Masking

Masks keep at most the last 4 characters:

- tokens keep their public prefix: `AKIA************WXYZ` (repost uses `AKIA****WXYZ`)
- ID numbers keep separators: `XXXX XXXX 0124`, `XXXXXX234F`
- connection URLs hide the password only: `postgres://app:****@db.internal:5432`
- private keys show the header only: `-----BEGIN RSA PRIVATE KEY----- [redacted]`

## Fingerprints

The audit log stores `HMAC-SHA256(OSSDLP_HMAC_KEY, value)`. Aadhaar and card numbers are
fingerprinted digits-only and PAN upper-cased, so the same number written two ways gives
one fingerprint. A plain hash would not be safe: there are only about 10^12 Aadhaar-shaped
numbers, which can be hashed through in hours.

## Not yet covered

GSTIN, UPI ids, IFSC, bank account numbers, voter id, passport, phone numbers as a
reportable entity, generic high-entropy strings, files and images.
