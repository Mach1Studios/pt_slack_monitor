from __future__ import annotations

import importlib
import logging
import os
import platform
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .config import Config
from .locator import SessionLocator
from .session import SessionInfo

_LOG = logging.getLogger(__name__)

_EM_DASH = "\u2014"
_EM_DASH_REGEX = r"\u2014"


class SessionProvider:
    """Base interface for session detection providers."""

    def current_session(self) -> Optional[SessionInfo]:
        raise NotImplementedError

    def is_available(self) -> bool:
        return True

    def is_authoritative(self) -> bool:
        return False


@dataclass
class SDKSessionProvider(SessionProvider):
    module_name: str

    def __post_init__(self) -> None:
        self._module = self._load_module(self.module_name)

    @staticmethod
    def _load_module(module_name: str):
        try:
            return importlib.import_module(module_name)
        except ModuleNotFoundError:
            _LOG.debug("Pro Tools SDK module %s not found", module_name)
            return None

    def current_session(self) -> Optional[SessionInfo]:
        if not self._module:
            return None
        getter = getattr(self._module, "get_current_session", None)
        if callable(getter):
            return _normalize_session(getter())
        manager = getattr(self._module, "SessionManager", None)
        if manager:
            current = getattr(manager, "current_session", None)
            if callable(current):
                return _normalize_session(current())
            if isinstance(current, (str, Path)):
                return _normalize_session(current)
        return None


class PTSLSessionProvider(SessionProvider):
    def __init__(self, config: Config) -> None:
        self._config = config
        self._client = None
        self._next_retry_at = 0.0
        self._import_failed = False

    def is_available(self) -> bool:
        return self._client is not None

    def is_authoritative(self) -> bool:
        return self._client is not None

    def _ensure_client(self):
        if self._client:
            return self._client
        if time.time() < self._next_retry_at:
            return None
        try:
            from ptsl import Client
        except ImportError:
            if not self._import_failed:
                _LOG.debug("py-ptsl package not available")
            self._import_failed = True
            self._schedule_retry(600)
            return None
        company = self._config.avid_company or "PT Slack Monitor"
        application = self._config.avid_application or "PT Slack App"
        try:
            client = Client(company_name=company, application_name=application)
        except Exception as exc:  # pragma: no cover - depends on SDK state
            _LOG.debug("Unable to open PTSL client: %s", exc)
            self._schedule_retry(30)
            self._client = None
            return None
        self._client = client
        self._import_failed = False
        _LOG.info("Connected to Pro Tools via PTSL")
        return client

    def current_session(self) -> Optional[SessionInfo]:
        client = self._ensure_client()
        if not client:
            return None
        try:
            from ptsl import ops
            from ptsl.errors import CommandError
        except ImportError:
            _LOG.debug("py-ptsl modules missing during session query")
            self._reset_client(delay=300)
            return None
        try:
            op_name = ops.GetSessionName()
            client.run(op_name)
            name_response = getattr(op_name, "response", None)
            session_name_val = getattr(name_response, "session_name", "") if name_response else ""
            if not isinstance(session_name_val, str):
                session_name_val = str(session_name_val or "")
            session_name = session_name_val.strip()
            if not session_name:
                return None
            op_path = ops.GetSessionPath()
            client.run(op_path)
            path_response = getattr(op_path, "response", None)
            session_path_val = getattr(path_response, "session_path", "") if path_response else ""
            if not isinstance(session_path_val, str):
                session_path_val = str(session_path_val or "")
            session_path = session_path_val.strip()
        except CommandError as exc:  # pragma: no cover - depends on SDK state
            message = str(exc)
            if "PT_NoOpenedSession" in message or "No open session" in message:
                return None
            _LOG.debug("PTSL command error: %s", exc)
            self._reset_client(delay=30)
            return None
        except Exception as exc:  # pragma: no cover - depends on SDK state
            _LOG.debug("PTSL session query failed: %s", exc)
            self._reset_client(delay=15)
            return None
        path_obj = Path(session_path) if session_path else None
        return SessionInfo(name=session_name, path=path_obj)

    def _reset_client(self, delay: float = 5.0) -> None:
        if self._client:
            try:
                self._client.close()
            except Exception:  # pragma: no cover - defensive
                pass
        self._client = None
        self._schedule_retry(delay)

    def _schedule_retry(self, delay: float) -> None:
        self._next_retry_at = time.time() + max(delay, 1.0)

    def __del__(self):  # pragma: no cover - cleanup guard
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None


class WindowSessionProvider(SessionProvider):
    def current_session(self) -> Optional[SessionInfo]:
        system = platform.system()
        if system == "Windows":
            return self._windows_session()
        if system == "Darwin":
            return self._mac_session()
        return None

    @staticmethod
    def _windows_session() -> Optional[SessionInfo]:
        try:
            import ctypes
        except ImportError:
            return None

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        hwnd = user32.GetForegroundWindow()
        if hwnd:
            title = _get_window_title(hwnd)
            info = _session_from_title(title)
            if info:
                return info
        titles = _enumerate_windows()
        for title in titles:
            info = _session_from_title(title)
            if info:
                return info
        return None

    @staticmethod
    def _mac_session() -> Optional[SessionInfo]:  # pragma: no cover - mac specific
        script = """
        tell application "System Events"
            set frontApp to first application process whose frontmost is true
            set appName to name of frontApp
            if appName is not "Pro Tools" then return ""
            tell process "Pro Tools"
                try
                    set windowTitle to name of front window
                on error
                    set windowTitle to ""
                end try
            end tell
        end tell
        return windowTitle
        """
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except (FileNotFoundError, subprocess.SubprocessError):
            return None
        title = result.stdout.strip()
        if not title:
            return None
        return _session_from_title(title)


def _get_window_title(hwnd: int) -> str:
    try:
        import ctypes
    except ImportError:
        return ""
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value.strip()


def _enumerate_windows() -> list[str]:
    titles: list[str] = []
    try:
        import ctypes
    except ImportError:
        return titles

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def enum_handler(hwnd, lparam):  # type: ignore[unused-argument]
        title = _get_window_title(hwnd)
        if title:
            titles.append(title)
        return True

    user32.EnumWindows(enum_handler, 0)
    return titles


_TITLE_PATTERNS = (
    re.compile(r"^(?P<name>.+?)\s+-\s+Pro Tools.*$"),
    re.compile(r"^Pro Tools.*-\s+(?P<name>.+)$"),
    re.compile(rf"^(?P<name>.+?)\s+{_EM_DASH_REGEX}\s+Pro Tools.*$"),
)


def _session_from_title(title: str) -> Optional[SessionInfo]:
    if not title or "Pro Tools" not in title:
        return None
    name = None
    for pattern in _TITLE_PATTERNS:
        match = pattern.match(title)
        if match:
            name = match.group("name").strip()
            break
    if not name:
        name = title.replace("Pro Tools", "").strip(" -" + _EM_DASH)
    if not name:
        return None
    stem = os.path.splitext(name)[0]
    return SessionInfo(name=stem, path=None)


def _normalize_session(value) -> Optional[SessionInfo]:
    if value is None:
        return None
    if isinstance(value, SessionInfo):
        return value
    if isinstance(value, (str, Path)):
        path = Path(value)
        return SessionInfo(name=path.stem, path=path)
    if isinstance(value, dict):
        name = value.get("name")
        path = value.get("path")
        if not name and path:
            path = Path(path)
            return SessionInfo(name=path.stem, path=path)
        if name:
            return SessionInfo(name=name, path=Path(path) if path else None)
    for attr in ("name", "path"):
        if not hasattr(value, attr):
            return None
    name = getattr(value, "name")
    path = getattr(value, "path", None)
    return SessionInfo(name=name, path=Path(path) if path else None)


class ProToolsSessionResolver:
    def __init__(self, config: Config, locator: SessionLocator) -> None:
        self._config = config
        self._locator = locator
        candidates: list[SessionProvider] = []
        self._ptsl_provider = PTSLSessionProvider(config)
        candidates.append(self._ptsl_provider)
        module_names: list[str] = []
        if config.sdk_module:
            module_names.append(config.sdk_module)
        module_names.extend([
            "avid.protools.sdk",
            "avid.ProTools",
            "protools.sdk",
        ])
        seen = set()
        for module_name in module_names:
            if module_name in seen:
                continue
            seen.add(module_name)
            provider = SDKSessionProvider(module_name)
            if provider._module:
                candidates.append(provider)
        candidates.append(WindowSessionProvider())
        self._providers = candidates

    def current_session(self) -> Optional[SessionInfo]:
        for provider in self._providers:
            try:
                session = provider.current_session()
            except Exception as exc:  # pragma: no cover - defensive
                _LOG.debug("Provider %s failed: %s", provider, exc)
                continue
            if session:
                if session.path and session.path.exists():
                    self._locator.remember(session.name, session.path)
                    return session
                located = self._locator.find(session.name)
                if located:
                    return SessionInfo(name=session.name, path=located)
                return session
            if provider.is_authoritative() and provider.is_available():
                return None
        return None
