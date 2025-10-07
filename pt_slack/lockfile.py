from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Optional

from .config import Config
from .session import SessionState

_LOG = logging.getLogger(__name__)


def _lock_payload(session: SessionState, config: Config) -> dict:
    now = time.time()
    expires_at = now + config.lock_timeout_seconds()
    user_name = config.display_name or os.getenv("SLACK_DISPLAY_NAME") or os.getenv("USER") or os.getenv("USERNAME")
    return {
        "session_name": session.name,
        "session_path": str(session.path) if session.path else None,
        "opened_at": session.opened_at,
        "updated_at": now,
        "user": user_name,
        "expires_at": expires_at,
    }


def write_lock(session: SessionState, config: Config) -> Optional[Path]:
    lock_path = session.lock_path
    if not lock_path:
        return None
    try:
        lock_path.write_text(json.dumps(_lock_payload(session, config), indent=2), encoding="utf-8")
        _LOG.debug("Wrote lock file %s", lock_path)
    except OSError as exc:
        _LOG.error("Unable to write lock file %s: %s", lock_path, exc)
        return None
    return lock_path


def clear_lock(lock_path: Optional[Path]) -> None:
    if not lock_path:
        return
    try:
        lock_path.unlink(missing_ok=True)
        _LOG.debug("Removed lock file %s", lock_path)
    except OSError as exc:
        _LOG.warning("Unable to remove lock file %s: %s", lock_path, exc)


def is_lock_stale(lock_path: Path, config: Config) -> bool:
    try:
        content = json.loads(lock_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    expires_at = content.get("expires_at")
    if not isinstance(expires_at, (int, float)):
        return True
    return expires_at < time.time()
