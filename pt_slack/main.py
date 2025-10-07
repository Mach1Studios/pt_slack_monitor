from __future__ import annotations

import argparse
import logging
import pathlib
import sys
import threading
from typing import List, Optional

from .config import Config, load_config
from .monitor import SessionMonitor
from .slack import SlackClient, SlackError


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Monitor Pro Tools sessions and update Slack status")
    parser.add_argument("--config", type=pathlib.Path, default=pathlib.Path("config.json"), help="Path to configuration JSON")
    parser.add_argument("--log-level", default=None, help="Override logging level")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--tray", action="store_true", help="Force-enable system tray (requires pystray, Pillow, tkinter)")
    group.add_argument("--no-tray", action="store_true", help="Run without the system tray controller")
    return parser


def configure_logging(level: str | None, config: Config) -> None:
    desired = level or config.log_level
    logging.basicConfig(
        level=getattr(logging, desired.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def tray_is_supported() -> bool:
    try:
        import pystray  # type: ignore  # noqa: F401
    except ImportError:
        return False
    return True


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)
    configure_logging(args.log_level, config)
    log = logging.getLogger(__name__)
    log.info("Using config %s", config.config_path)

    try:
        slack_client = SlackClient(config)
    except SlackError as exc:
        log.error("Unable to initialize Slack client: %s", exc)
        return 1

    monitor = SessionMonitor(config, slack_client=slack_client)
    monitor_thread = threading.Thread(target=monitor.start, name="pt-slack-monitor", daemon=True)
    monitor_thread.start()

    use_tray = False
    tray_requested = bool(args.tray)
    tray_available = tray_is_supported()
    if args.no_tray:
        use_tray = False
    elif tray_requested or tray_available:
        if not tray_available and tray_requested:
            log.error("System tray requested but pystray is not installed")
        else:
            try:
                from .tray import TrayApplication

                tray_app = TrayApplication(monitor)
                use_tray = True
                tray_app.run()
            except Exception as exc:  # pragma: no cover - GUI dependent
                log.error("Unable to start system tray: %s", exc)
                use_tray = False

    if not use_tray:
        try:
            while monitor_thread.is_alive():
                monitor_thread.join(timeout=0.5)
        except KeyboardInterrupt:  # pragma: no cover - CLI entry
            log.info("Interrupted by user; shutting down")
            monitor.stop()

    monitor_thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
