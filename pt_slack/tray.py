from __future__ import annotations

import logging
from typing import Optional

from .monitor import SessionMonitor

try:
    import pystray
except ImportError:  # pragma: no cover - optional dependency
    pystray = None

_LOG = logging.getLogger(__name__)


class TrayApplication:
    def __init__(self, monitor: SessionMonitor) -> None:
        if pystray is None:
            raise RuntimeError("pystray is not installed; system tray is unavailable")
        self._monitor = monitor
        self._icon: Optional[pystray.Icon] = None
        self._menu = self._build_menu()

    # pystray expects call signature (icon, item)
    def _toggle_pause(self, icon, item) -> None:
        paused = self._monitor.toggle_paused()
        state = "paused" if paused else "running"
        _LOG.info("Detection %s via tray command", state)

    def _enter_slack_token(self, icon, item) -> None:
        token = self._prompt_for_token()
        if token is None:
            return
        try:
            self._monitor.update_slack_token(token)
        except ValueError:
            self._show_message("Slack token cannot be empty", error=True)
            return
        self._show_message("Slack token updated")

    def _enter_display_name(self, icon, item) -> None:
        new_name = self._prompt_for_display_name()
        if new_name is None:
            return
        try:
            self._monitor.update_display_name(new_name)
        except ValueError:
            self._show_message("Display name cannot be empty", error=True)
            return
        if new_name:
            self._show_message(f"Display name set to '{new_name}'")
        else:
            self._show_message("Display name cleared")

    def _quit(self, icon, item) -> None:
        _LOG.info("Tray quit requested")
        self._monitor.stop()
        if self._icon:
            self._icon.stop()

    def run(self) -> None:
        image = self._create_image()
        self._icon = pystray.Icon("pt_slack_monitor", image, "PT Slack Monitor", self._menu)
        self._icon.run()

    def _build_menu(self) -> pystray.Menu:
        pause_item = pystray.MenuItem(
            "Pause Detection",
            self._toggle_pause,
            checked=lambda item: self._monitor.is_paused(),
        )
        token_item = pystray.MenuItem("Enter Slack Token", self._enter_slack_token)
        display_name_item = pystray.MenuItem("Set Display Name", self._enter_display_name)
        quit_item = pystray.MenuItem("Quit", self._quit)
        return pystray.Menu(
            pause_item,
            token_item,
            display_name_item,
            pystray.Menu.SEPARATOR,
            quit_item,
        )

    def _create_image(self):  # pragma: no cover - GUI specific
        try:
            from PIL import Image, ImageDraw
        except ImportError:
            _LOG.error("Pillow is required for the tray icon; install it or provide an icon image")
            raise
        size = (64, 64)
        image = Image.new("RGBA", size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((4, 4, 60, 60), fill=(98, 30, 142, 255))
        draw.rectangle((18, 28, 46, 36), fill=(255, 214, 0, 255))
        return image

    def _prompt_for_token(self) -> Optional[str]:  # pragma: no cover - GUI specific
        try:
            import tkinter as tk
            from tkinter import simpledialog, messagebox
        except ImportError:
            _LOG.error("tkinter is required to enter a Slack token from the tray menu")
            return None
        root = tk.Tk()
        root.withdraw()
        try:
            token = simpledialog.askstring(
                "Slack Token",
                "Enter Slack user token:",
                parent=root,
            )
            if token is None:
                return None
            token = token.strip()
            if not token:
                messagebox.showerror("Slack Token", "Token cannot be empty.", parent=root)
                return None
            return token
        finally:
            root.destroy()

    def _prompt_for_display_name(self) -> Optional[str]:  # pragma: no cover - GUI specific
        try:
            import tkinter as tk
            from tkinter import simpledialog, messagebox
        except ImportError:
            _LOG.error("tkinter is required to enter a display name from the tray menu")
            return None
        root = tk.Tk()
        root.withdraw()
        try:
            name = simpledialog.askstring(
                "Slack Display Name",
                "Enter display name (leave blank to clear):",
                parent=root,
            )
            if name is None:
                return None
            name = name.strip()
            if not name:
                confirm = messagebox.askyesno(
                    "Clear Display Name",
                    "Clear the custom display name?",
                    parent=root,
                )
                if not confirm:
                    return None
                return ""
            return name
        finally:
            root.destroy()

    def _show_message(self, message: str, *, error: bool = False) -> None:  # pragma: no cover - GUI specific
        try:
            import tkinter as tk
            from tkinter import messagebox
        except ImportError:
            level = _LOG.error if error else _LOG.info
            level(message)
            return
        root = tk.Tk()
        root.withdraw()
        try:
            if error:
                messagebox.showerror("PT Slack Monitor", message, parent=root)
            else:
                messagebox.showinfo("PT Slack Monitor", message, parent=root)
        finally:
            root.destroy()
