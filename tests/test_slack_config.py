import pytest

from maskline.connectors.slack.config import ConfigError, Mode, SlackConfig


def test_defaults():
    c = SlackConfig.from_dict(None)
    assert c.mode is Mode.AUTO
    assert c.vault_expiry_days == 7
    assert c.admin_channel is None


def test_overrides_and_yaml_booleans(tmp_path):
    p = tmp_path / "maskline.yaml"
    p.write_text(
        "mode: alert\nadmin_channel: CADMIN\nvault_expiry_days: 3\n"
        "channels:\n  C1: auto\n  C2: off\n  C3: 'off'\n"
    )
    c = SlackConfig.load(str(p))
    assert c.mode is Mode.ALERT
    assert c.mode_for("C1") is Mode.AUTO
    assert c.mode_for("C2") is Mode.OFF  # bare off parses as False in YAML
    assert c.mode_for("C3") is Mode.OFF
    assert c.mode_for("C9") is Mode.ALERT
    assert c.vault_expiry_days == 3


@pytest.mark.parametrize(
    "data",
    [
        {"mode": "delete"},
        {"vault_expiry_days": 0},
        {"vault_expiry_days": "7"},
        {"channels": ["C1"]},
        {"typo_key": 1},
    ],
)
def test_invalid(data):
    with pytest.raises(ConfigError):
        SlackConfig.from_dict(data)


def test_missing_explicit_file(tmp_path):
    with pytest.raises(ConfigError):
        SlackConfig.load(str(tmp_path / "nope.yaml"))
