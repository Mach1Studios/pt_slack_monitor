from __future__ import annotations

import json
import logging
import signal
import threading
import time
from dataclasses import replace
from typing import Optional

from .config import Config
from .lock_manager import LockManager
from .session import SessionInfo, SessionState
from .slack import SlackClient
from .locator import SessionLocator
from .protools import ProToolsSessionResolver

_LOG = logging.getLogger(__name__)


class SessionMonitor:
    def __init__(
        self,
        config: Config,
        slack_client: Optional[SlackClient] = None,
    ) -> None:
        self._config = config
        self._locator = SessionLocator(config)
        self._resolver = ProToolsSessionResolver(config, self._locator)
        self._slack = slack_client or SlackClient(config)
        self._locks = LockManager(config, root_supplier=lambda: self._locator.roots)
        self._current: Optional[SessionState] = None
        self._running = threading.Event()
        self._running.clear()
        self._heartbeat_deadline = 0.0
        self._pause_lock = threading.Lock()
        self._paused = not config.start_enabled

    def start(self) -> None:
        self._running.set()
        poll_seconds = max(1, int(self._config.poll_seconds))
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, self._handle_stop_signal)
            except ValueError:
                pass
        if self.is_paused():
            _LOG.info("Session monitor starting in paused state")
        _LOG.info("Session monitor started with %ss poll", poll_seconds)
        try:
            while self._running.is_set():
                if not self.is_paused():
                    self._tick()
                else:
                    _LOG.debug("Monitoring paused; skipping session poll")
                self._locks.cleanup_stale()
                self._emit_heartbeat()
                time.sleep(poll_seconds)
        finally:
            self._shutdown()

    def stop(self) -> None:
        self._running.clear()

    def is_paused(self) -> bool:
        with self._pause_lock:
            return self._paused

    def set_paused(self, paused: bool) -> None:
        with self._pause_lock:
            if self._paused == paused:
                return
            self._paused = paused
        if paused:
            _LOG.info("Session monitoring paused")
            if self._current:
                self._handle_session_closed(self._current)
                self._current = None
            self._slack.update_status(None, None)
        else:
            _LOG.info("Session monitoring resumed")
            self._heartbeat_deadline = 0.0

    def toggle_paused(self) -> bool:
        paused = not self.is_paused()
        self.set_paused(paused)
        return paused


    def update_display_name(self, display_name: Optional[str], persist: bool = True) -> None:
        normalized: Optional[str]
        if display_name is None:
            normalized = None
        else:
            trimmed = display_name.strip()
            normalized = trimmed if trimmed else None
        self._slack.update_display_name(normalized)
        if normalized is None:
            _LOG.info("Display name override cleared")
        else:
            _LOG.info("Display name override set to '%s'", normalized)
        self._config = replace(self._config, display_name=normalized)
        if persist:
            self._persist_config_value("display_name", normalized)
        if self._current:
            session_path_str = str(self._current.path) if self._current.path else None
            self._slack.update_status(self._current.name, session_path_str)

    def update_slack_token(self, token: str, persist: bool = True) -> None:
        token = token.strip()
        if not token:
            raise ValueError("Slack token cannot be empty")
        self._slack.update_token(token)
        self._config = replace(self._config, slack_user_token=token)
        if persist:
            self._persist_config_value("slack_user_token", token)

    def _persist_config_value(self, key: str, value) -> None:
        path = self._config.config_path
        if not path:
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _LOG.warning("Unable to read config file %s: %s", path, exc)
            return
        current = data.get(key)
        if current == value:
            return
        data[key] = value
        try:
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            _LOG.info("Persisted %s in %s", key, path)
        except OSError as exc:
            _LOG.error("Unable to write config file %s: %s", path, exc)

    def _handle_stop_signal(self, signum, frame) -> None:  # pragma: no cover - signal handling
        _LOG.info("Received signal %s; shutting down", signum)
        self.stop()

    def _tick(self) -> None:
        info = self._resolver.current_session()
        if info:
            if self._current and self._current.info == info:
                return
            self._handle_session_change(info)
        else:
            if self._current:
                self._handle_session_closed(self._current)
                self._current = None
                self._slack.update_status(None, None)

    def _handle_session_change(self, info: SessionInfo) -> None:
        now = time.time()
        new_state = SessionState(info=info, opened_at=now)
        if self._current:
            self._handle_session_closed(self._current)
        self._current = new_state
        self._locks.create_or_update(new_state)
        session_path_str = str(info.path) if info.path else None
        self._slack.update_status(info.name, session_path_str)
        self._slack.post_session_notification("opened", session_path_str, info.name)
        _LOG.info("Session '%s' opened", info.name)

    def _handle_session_closed(self, session: SessionState) -> None:
        lock_path = session.lock_path
        if lock_path:
            self._locks.clear(lock_path)
        session_path = str(session.path) if session.path else None
        self._slack.post_session_notification("closed", session_path, session.name)
        _LOG.info("Session '%s' closed", session.name)

    def _emit_heartbeat(self) -> None:
        heartbeat_seconds = max(10, int(self._config.heartbeat_seconds))
        now = time.time()
        if now < self._heartbeat_deadline:
            return
        if self.is_paused():
            status = "paused"
        else:
            status = self._current.name if self._current else "idle"
        _LOG.debug("Heartbeat: %s", status)
        self._heartbeat_deadline = now + heartbeat_seconds

    def _shutdown(self) -> None:
        if self._current:
            self._handle_session_closed(self._current)
            self._current = None
        self._slack.update_status(None, None)
        self._locks.cleanup_stale()
        _LOG.info("Session monitor stopped")
