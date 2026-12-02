import pytest

from maskline.scanner import Confidence, scan
from tests import fixtures as fx


def only(text):
    found = scan(text)
    assert len(found) == 1, found
    return found[0]


@pytest.mark.parametrize(
    ("value", "entity", "masked"),
    [
        (fx.AWS_KEY, "aws_access_key_id", "AKIA************WXYZ"),
        (fx.GITHUB_PAT, "github_token", "ghp_****************q7R8"),
        (fx.GITHUB_OAUTH, "github_token", "gho_****************j3I2"),
        (fx.STRIPE_LIVE, "stripe_key", "sk_live_****************kL7m"),
        (fx.STRIPE_RESTRICTED, "stripe_key", "rk_live_****************kL7m"),
        (fx.SLACK_BOT, "slack_token", "xoxb-****************UvWx"),
    ],
)
def test_token_formats(value, entity, masked):
    f = only(f"here you go: {value} thanks")
    assert f.entity_type == entity
    assert f.confidence is Confidence.HIGH
    assert f.masked == masked
    assert f.value == value
    assert value not in f.masked


def test_short_mask_used_in_notices():
    assert only(fx.AWS_KEY).masked_short == "AKIA****WXYZ"


def test_github_fine_grained():
    f = only("token=" + fx.GITHUB_FINE)
    assert f.entity_type == "github_token"
    assert f.masked.startswith("github_pat_")


def test_span_points_at_value():
    text = "key: " + fx.AWS_KEY
    f = only(text)
    assert text[f.start : f.end] == fx.AWS_KEY


def test_aws_secret_needs_context():
    assert scan("random blob " + fx.AWS_SECRET) == []
    f = only("aws_secret_access_key = " + fx.AWS_SECRET)
    assert f.entity_type == "aws_secret_access_key"
    assert f.masked.endswith(fx.AWS_SECRET[-4:])


def test_aws_key_and_secret_together():
    text = f"AWS_ACCESS_KEY_ID={fx.AWS_KEY}\nAWS_SECRET_ACCESS_KEY={fx.AWS_SECRET}"
    types = [f.entity_type for f in scan(text)]
    assert types == ["aws_access_key_id", "aws_secret_access_key"]


def test_aws_documentation_example_key_ignored():
    assert scan("AKIA" + "IOSFODNN7" + "EXAMPLE") == []


def test_pem_block():
    f = only("my key\n" + fx.PEM + "\nplease keep safe")
    assert f.entity_type == "private_key"
    assert f.masked == "-----BEGIN RSA PRIVATE KEY----- [redacted]"
    assert "MIIE" not in f.masked


def test_pem_header_alone_is_not_a_key():
    assert scan("the file starts with -----BEGIN RSA " + "PRIVATE KEY----- and so on") == []


def test_jwt():
    f = only(f"Authorization: Bearer {fx.JWT}")
    assert f.entity_type == "jwt"
    assert f.masked.startswith("eyJ")


def test_db_url_masks_password_only():
    f = only("connect with " + fx.DB_URL)
    assert f.entity_type == "db_connection_url"
    assert f.masked == "postgres://app_user:****@db.internal:5432"
    assert f.value == "S3cr3tPassw0rd"


@pytest.mark.parametrize(
    "url",
    [
        "postgres" + "://user:password@localhost/db",
        "postgres" + "://user:${DB_PASSWORD}@localhost/db",
        "mysql" + "://root:<password>@localhost/db",
        "redis" + "://:****@cache:6379",
        "postgres" + "://user@localhost/db",
        "https://user:pw@example.com/",  # not a database scheme
    ],
)
def test_db_url_placeholders_ignored(url):
    assert scan(url) == []


@pytest.mark.parametrize(
    "text",
    [
        "AKIA is the prefix for AWS keys",
        "ghp_short",
        "sk" + "_test_" + "51Hc8aB2cD3eF4gH5iJ6kL7m",  # test-mode Stripe keys are not reported
        "xoxb-not-a-token",
        "eyJhbGciOi is how a JWT header starts",
        "",
    ],
)
def test_secret_false_positives(text):
    assert scan(text) == []


def test_repr_hides_raw_value():
    f = only(fx.AWS_KEY)
    assert fx.AWS_KEY not in repr(f)
