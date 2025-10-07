from __future__ import annotations

import json
import logging
import pathlib
from dataclasses import dataclass, field
from typing import Optional

_LOG = logging.getLogger(__name__)

DEFAULT_CONFIG = {
    "slack_user_token": "",
    "status_emoji": ":pt:",
    "status_expiration_minutes": 0,
    "status_include_path": False,
    "display_name": None,
    "stale_minutes": 120,
    "heartbeat_seconds": 30,
    "poll_seconds": 3,
    "use_events_first": True,
    "start_enabled": True,
    "log_level": "INFO",
    "avid_company": "QDepartment",
    "avid_application": "PT-Slack-Tray",
    "enable_channel_notifications": True,
    "notify_channel_id": "C09JF13QR5Y",
    "lock_timeout_minutes": 10,
    "sdk_module": None,
}


@dataclass(frozen=True)
class Config:
    slack_user_token: str
    status_emoji: str = ":pt:"
    status_expiration_minutes: int = 0
    status_include_path: bool = False
    display_name: Optional[str] = None
    stale_minutes: int = 120
    heartbeat_seconds: int = 30
    poll_seconds: int = 3
    use_events_first: bool = True
    start_enabled: bool = True
    log_level: str = "INFO"
    avid_company: Optional[str] = None
    avid_application: Optional[str] = None
    enable_channel_notifications: bool = True
    notify_channel_id: Optional[str] = None
    lock_timeout_minutes: int = 10
    sdk_module: Optional[str] = None
    config_path: Optional[pathlib.Path] = field(default=None, compare=False)

    def status_expiration_seconds(self) -> int:
        if self.status_expiration_minutes <= 0:
            return 0
        return self.status_expiration_minutes * 60

    def lock_timeout_seconds(self) -> int:
        return max(60, self.lock_timeout_minutes * 60)


def load_config(path: str | pathlib.Path) -> Config:
    cfg_path = pathlib.Path(path)
    if not cfg_path.exists():
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        _LOG.info("Created default configuration at %s; update slack_user_token before continuing", cfg_path)

    with cfg_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    for key, value in DEFAULT_CONFIG.items():
        data.setdefault(key, value)

    cfg = Config(**data, config_path=cfg_path)
    if not cfg.slack_user_token:
        _LOG.warning("Slack user token missing in %s; set it via config or the tray menu", cfg_path)
    _LOG.debug("Loaded configuration from %s", cfg_path)
    return cfg
