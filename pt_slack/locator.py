from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Dict, Iterable, Optional

from .config import Config

_LOG = logging.getLogger(__name__)

_SESSION_EXTENSIONS = (".ptx", ".ptf")


def _iter_info_paths() -> Iterable[Path]:
    for env_var in ("APPDATA", "LOCALAPPDATA", "PROGRAMDATA"):
        base = os.environ.get(env_var)
        if not base:
            continue
        info_path = Path(base).expanduser() / "Dropbox" / "info.json"
        if not info_path.exists():
            continue
        try:
            data = json.loads(info_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            _LOG.debug("Unable to read Dropbox info file %s", info_path)
            continue
        for key in ("personal", "business"):
            entry = data.get(key)
            if isinstance(entry, dict):
                path = entry.get("path")
                if path:
                    yield Path(path)


def _candidate_dropbox_roots() -> Iterable[Path]:
    seen: set[Path] = set()

    def _remember(path: Path) -> Optional[Path]:
        try:
            expanded = path.expanduser()
        except Exception:
            return None
        try:
            resolved = expanded.resolve()
        except Exception:
            resolved = expanded
        if resolved in seen:
            return None
        seen.add(resolved)
        return resolved

    for info_path in _iter_info_paths():
        remembered = _remember(info_path)
        if remembered:
            yield remembered

    for key in ("DROPBOX", "DROPBOXPATH"):
        value = os.environ.get(key)
        if value:
            remembered = _remember(Path(value))
            if remembered:
                yield remembered

    home = Path.home()
    defaults = [
        home / "Dropbox",
        home / "Dropbox (Personal)",
        home / "Dropbox (Business)",
        home / "Dropbox (Team)",
        home / "Dropbox (Company)",
        home / "Dropbox (Enterprise)",
        home / "Library" / "CloudStorage" / "Dropbox",
    ]
    defaults.extend(home.glob("Dropbox *"))
    for entry in defaults:
        remembered = _remember(entry)
        if remembered:
            yield remembered


class SessionLocator:
    def __init__(self, config: Config, min_rescan_seconds: int = 300) -> None:
        self._config = config
        self._roots = self._discover_roots()
        self._min_rescan_seconds = min_rescan_seconds
        self._cache: Dict[str, Path] = {}
        self._last_scan = 0.0
        if self._roots:
            _LOG.info("Discovered %d Dropbox roots", len(self._roots))
            self._refresh(force=True)
        else:
            _LOG.warning("No Dropbox roots discovered; session paths may be missing")

    @staticmethod
    def _discover_roots() -> list[Path]:
        roots: list[Path] = []
        for candidate in _candidate_dropbox_roots():
            if not candidate.exists() or not candidate.is_dir():
                continue
            if candidate not in roots:
                roots.append(candidate)
        return roots

    @property
    def roots(self) -> list[Path]:
        return list(self._roots)

    def _refresh(self, force: bool = False) -> None:
        if not self._roots:
            return
        now = time.time()
        if not force and (now - self._last_scan) < self._min_rescan_seconds:
            return
        self._cache.clear()
        for root in self._roots:
            for ext in _SESSION_EXTENSIONS:
                for path in root.rglob(f"*{ext}"):
                    self._cache.setdefault(path.stem, path)
        self._last_scan = now
        _LOG.info("Indexed %d Pro Tools sessions across %d Dropbox roots", len(self._cache), len(self._roots))

    def find(self, session_name: str) -> Optional[Path]:
        if not session_name:
            return None
        path = self._cache.get(session_name)
        if path and path.exists():
            return path
        self._refresh(force=False)
        path = self._cache.get(session_name)
        if path and path.exists():
            return path
        for root in self._roots:
            found = self._search_root(root, session_name)
            if found:
                self._cache[session_name] = found
                return found
        _LOG.debug("Unable to resolve session '%s' within discovered Dropbox roots", session_name)
        return None

    def remember(self, session_name: str, path: Path) -> None:
        if not session_name or not path:
            return
        self._cache[session_name] = path
        if not path.exists():
            return
        dropbox_root = self._find_dropbox_root(path)
        if dropbox_root and dropbox_root not in self._roots:
            self._roots.append(dropbox_root)
            _LOG.info("Added Dropbox root %s from session memory", dropbox_root)

    def _search_root(self, root: Path, session_name: str) -> Optional[Path]:
        stem = session_name.lower()
        for ext in _SESSION_EXTENSIONS:
            pattern = f"**/{session_name}{ext}"
            for candidate in root.glob(pattern):
                if candidate.stem.lower() == stem:
                    return candidate
        return None

    @staticmethod
    def _find_dropbox_root(path: Path) -> Optional[Path]:
        for parent in path.parents:
            if "dropbox" in parent.name.lower():
                return parent
        return None

