from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from typing import Optional

from .config import Config

_LOG = logging.getLogger(__name__)

_SLACK_API_BASE = "https://slack.com/api"


class SlackError(RuntimeError):
    pass


class SlackClient:
    def __init__(self, config: Config) -> None:
        self._token = config.slack_user_token
        self._status_expiration = config.status_expiration_seconds()
        self._status_include_path = config.status_include_path
        self._status_emoji = config.status_emoji
        self._channel_id = config.notify_channel_id
        self._enable_channel_notifications = config.enable_channel_notifications
        self._display_name = (config.display_name.strip() if isinstance(config.display_name, str) and config.display_name else None)
        self._last_status_signature: tuple[Optional[str], Optional[str]] | None = None

    def _request(self, path: str, payload: dict) -> dict:
        request = urllib.request.Request(
            f"{_SLACK_API_BASE}/{path}",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": f"Bearer {self._token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # pragma: no cover - network dependent
            body = exc.read().decode("utf-8", errors="replace")
            raise SlackError(f"Slack HTTP error {exc.code}: {body}") from exc
        except urllib.error.URLError as exc:  # pragma: no cover - network dependent
            raise SlackError(f"Slack connection error: {exc}") from exc
        if not data.get("ok", False):
            raise SlackError(f"Slack API error: {data}")
        return data

    def update_status(self, session_name: Optional[str], session_path: Optional[str]) -> None:
        if session_name:
            text = session_path if (self._status_include_path and session_path) else session_name
            expires_at = 0 if self._status_expiration == 0 else int(time.time()) + self._status_expiration
        else:
            text = ""
            expires_at = 0

        signature = (text, session_name)
        if signature == self._last_status_signature:
            _LOG.debug("Skipping Slack status update; no change")
            return

        profile = {
            "status_text": text,
            "status_emoji": self._status_emoji if session_name else "",
            "status_expiration": expires_at,
        }
        if self._display_name is not None:
            profile["display_name"] = self._display_name

        self._request("users.profile.set", {"profile": profile})
        self._last_status_signature = signature
        if session_name:
            _LOG.info("Slack status set to '%s'", text)
        else:
            _LOG.info("Slack status cleared")

    def post_session_notification(self, event: str, session_path: Optional[str], session_name: str | None) -> None:
        if not self._enable_channel_notifications or not self._channel_id:
            return

        header = event.title()
        session_label = session_name or session_path
        message_lines = [f"*{header}*: `{session_label}`"]
        if session_path:
            message_lines.append(f"`{session_path}`")

        payload = {
            "channel": self._channel_id,
            "text": "\n".join(message_lines),
        }
        try:
            self._request("chat.postMessage", payload)
        except SlackError as exc:
            _LOG.error("Unable to post Slack channel notification: %s", exc)



    def update_display_name(self, display_name: Optional[str]) -> None:
        normalized: Optional[str]
        if display_name is None:
            normalized = None
        else:
            normalized = display_name.strip()
            if normalized == "":
                normalized = None
        if normalized == self._display_name:
            _LOG.debug("Slack display name unchanged")
            return
        self._display_name = normalized
        self._last_status_signature = None
        if normalized is None:
            _LOG.info("Slack display name override cleared")
        else:
            _LOG.info("Slack display name override set to '%s'", normalized)

    def update_token(self, token: str) -> None:
        token = token.strip()
        if not token:
            raise ValueError("Slack token cannot be empty")
        if token == self._token:
            _LOG.debug("Slack token unchanged")
            return
        self._token = token
        self._last_status_signature = None
        _LOG.info("Slack token updated")
