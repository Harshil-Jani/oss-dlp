"""Health checks for containers (the slim image has no curl).

- Admin: ``ossdlp healthcheck`` GETs http://127.0.0.1:<port>/api/health.
- Connectors: they touch a heartbeat file while they are connected (Slack) or after each
  successful poll (Telegram). ``ossdlp healthcheck --heartbeat`` fails when the file is
  missing or older than ``--max-age`` seconds.

The heartbeat path comes from OSSDLP_HEARTBEAT_FILE. Unset means no heartbeat is written
(the default outside containers). The image sets it to a file on the /tmp tmpfs.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
import urllib.request
from pathlib import Path

HEARTBEAT_ENV = "OSSDLP_HEARTBEAT_FILE"
DEFAULT_MAX_AGE = 120


def heartbeat_path() -> Path | None:
    raw = os.environ.get(HEARTBEAT_ENV)
    return Path(raw) if raw else None


def touch_heartbeat() -> None:
    p = heartbeat_path()
    if p is None:
        return
    with contextlib.suppress(OSError):  # a health file must never take the connector down
        p.write_text(str(int(time.time())))


def check_heartbeat(path: Path, max_age: float = DEFAULT_MAX_AGE) -> tuple[bool, str]:
    try:
        age = time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return False, f"no heartbeat at {path} (not connected yet?)"
    if age > max_age:
        return False, f"heartbeat is {int(age)}s old (max {int(max_age)}s)"
    return True, f"heartbeat {int(age)}s old"


def check_http(url: str, timeout: float = 4.0) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:  # noqa: S310 (fixed local url)
            body = json.loads(r.read() or b"{}")
    except Exception as e:  # noqa: BLE001
        return False, f"{url}: {type(e).__name__}: {e}"
    if body.get("ok") is True:
        return True, f"ok, version {body.get('version')}"
    return False, f"{url}: unexpected body {body}"
