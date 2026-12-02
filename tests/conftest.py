import os

import pytest

from maskline.store import Store

VAULT_KEY = os.urandom(32)
HMAC_KEY = os.urandom(32)


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "maskline.db")


@pytest.fixture
def store(db_path):
    return Store.open(db_path, vault_key=VAULT_KEY, hmac_key=HMAC_KEY)
