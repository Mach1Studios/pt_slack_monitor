from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Callable, Iterable, Optional, Set

from .config import Config
from .session import SessionState
from . import lockfile

_LOG = logging.getLogger(__name__)

RootSupplier = Callable[[], Iterable[Path]]


class LockManager:
    def __init__(self, config: Config, root_supplier: Optional[RootSupplier] = None) -> None:
        self._config = config
        self._known: Set[Path] = set()
        self._root_supplier = root_supplier or (lambda: [])
        self._last_full_scan = 0.0
        self._full_scan_interval = max(300, config.lock_timeout_seconds())

    def create_or_update(self, session: SessionState) -> Optional[Path]:
        lock_path = lockfile.write_lock(session, self._config)
        if lock_path:
            self._known.add(lock_path)
        return lock_path

    def clear(self, lock_path: Optional[Path]) -> None:
        if not lock_path:
            return
        lockfile.clear_lock(lock_path)
        self._known.discard(lock_path)

    def cleanup_stale(self) -> None:
        now = time.time()
        for lock_path in list(self._known):
            if lockfile.is_lock_stale(lock_path, self._config):
                _LOG.info("Lock %s stale; removing", lock_path)
                lockfile.clear_lock(lock_path)
                self._known.discard(lock_path)
        roots = list(self._iter_roots())
        if not roots:
            return
        if (now - self._last_full_scan) < self._full_scan_interval:
            return
        stale_removed = 0
        for root in roots:
            for path in root.rglob("*.lock.json"):
                try:
                    is_stale = lockfile.is_lock_stale(path, self._config)
                except Exception as exc:  # pragma: no cover - defensive
                    _LOG.debug("Failed checking lock %s: %s", path, exc)
                    continue
                if is_stale:
                    lockfile.clear_lock(path)
                    stale_removed += 1
        if stale_removed:
            _LOG.info("Removed %d stale lock files", stale_removed)
        self._last_full_scan = now

    def _iter_roots(self) -> Iterable[Path]:
        seen: Set[Path] = set()
        for candidate in self._root_supplier():
            try:
                path = Path(candidate).expanduser().resolve()
            except Exception:
                continue
            if path in seen or not path.exists() or not path.is_dir():
                continue
            seen.add(path)
            yield path

