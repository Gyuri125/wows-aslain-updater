"""Windows System Tray background monitor using pystray + thread-safe tkinter queue."""

from __future__ import annotations

import logging
from pathlib import Path
import queue
import threading
import tkinter as tk
from typing import Any

from PIL import Image, ImageDraw
import pystray

from . import APP_NAME
from .autostart import (
    disable_startup,
    enable_startup,
    is_startup_enabled,
)
from .config import (
    AppConfig,
    get_resource_path,
    load_config,
    load_state,
    save_state,
)
from .gui import (
    ConfigEditorDialog,
    MainDashboardWindow,
    UpdatePopupDialog,
    apply_window_icon,
)
from .scraper import ReleaseInfo, fetch_latest_release, is_newer_version, utc_now_iso
from .wows import detect_installed_version, find_wows_directory, is_wows_running

logger = logging.getLogger("aslain_updater.tray")


def _load_or_generate_tray_icon() -> Image.Image:
    """Loads app_icon.ico or draws a clean dark-navy/cyan shield icon."""
    icon_path = get_resource_path("app_icon.ico")
    if icon_path is not None:
        try:
            return Image.open(icon_path).convert("RGBA")
        except Exception:
            pass

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(15, 23, 42, 255), outline=(56, 189, 248, 255), width=4)
    draw.polygon([(32, 14), (48, 46), (38, 46), (32, 33), (26, 46), (16, 46)], fill=(56, 189, 248, 255))
    return img


class TrayMonitorApp:
    """Runs pystray icon + periodic background checker + main-thread tkinter dialogs."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.config_obj: AppConfig = load_config(data_dir)
        self.cmd_queue: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.stop_event = threading.Event()
        self.check_now_event = threading.Event()

        self._active_popup: UpdatePopupDialog | None = None
        self._active_dashboard: MainDashboardWindow | None = None
        self._pending_release: ReleaseInfo | None = None
        self._status_text = "Állapot: Várakozás az ellenőrzésre..."
        self._notified_running_version = ""

        self.root = tk.Tk()
        self.root.withdraw()
        apply_window_icon(self.root)

        self.icon = pystray.Icon(
            "WoWsAslainUpdater",
            _load_or_generate_tray_icon(),
            APP_NAME,
            menu=self._build_menu(),
        )

    def _build_menu(self) -> pystray.Menu:
        return pystray.Menu(
            pystray.MenuItem(lambda _item: self._status_text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Frissítés keresése most", self._menu_check_now),
            pystray.MenuItem("Főablak megnyitása", self._menu_open_dashboard),
            pystray.MenuItem("Config fájl szerkesztése", self._menu_open_config),
            pystray.MenuItem(
                "Indítás Windows-zal",
                self._menu_toggle_startup,
                checked=lambda _item: is_startup_enabled(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Kilépés", self._menu_quit),
        )

    def _menu_check_now(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.check_now_event.set()
        self.cmd_queue.put(("check_manual", None))

    def _menu_open_dashboard(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.cmd_queue.put(("open_dashboard", None))

    def _menu_open_config(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.cmd_queue.put(("open_config", None))

    def _menu_toggle_startup(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        if is_startup_enabled():
            disable_startup()
        else:
            enable_startup()
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def _menu_quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.cmd_queue.put(("quit", None))

    def run(self) -> None:
        self.icon.run_detached()
        checker_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        checker_thread.start()
        self.root.after(200, self._poll_queue)
        try:
            self.root.mainloop()
        finally:
            self.stop_event.set()
            try:
                self.icon.stop()
            except Exception:
                pass

    def _monitor_loop(self) -> None:
        # Initial brief delay before first background check
        if self.stop_event.wait(10):
            return

        while not self.stop_event.is_set():
            self.config_obj = load_config(self.data_dir)
            try:
                self._perform_check(interactive=False)
            except Exception:
                logger.exception("Unhandled error in tray monitor loop")

            # Wait shorter if an update is waiting for WoWs to close
            if self._pending_release is not None and self.config_obj.skip_if_game_running:
                wait_seconds = 120
            else:
                wait_seconds = max(5, self.config_obj.check_interval_minutes) * 60

            triggered = self.check_now_event.wait(timeout=wait_seconds)
            if triggered:
                self.check_now_event.clear()

    def _perform_check(self, interactive: bool) -> None:
        self._status_text = "Állapot: Verzió ellenőrzése..."
        rel = fetch_latest_release(self.config_obj)
        if rel is None:
            self._status_text = "Állapot: Ellenőrzési hiba (újrapróba később)"
            if interactive:
                self._notify("Sikertelen ellenőrzés", "Nem sikerült elérni az Aslain verzió-információt.")
            return

        state = load_state(self.data_dir)
        state.last_checked_at = utc_now_iso()
        state.last_seen_version = rel.version
        save_state(state, self.data_dir)

        wows_dir = find_wows_directory(self.config_obj.wows_dir)
        installed = detect_installed_version(
            state, wows_dir, self.config_obj.resolved_download_dir()
        )
        newer = is_newer_version(rel.version, installed)

        if not newer:
            self._pending_release = None
            self._status_text = f"Állapot: Naprakész ({rel.display_version})"
            if interactive:
                self._notify("Naprakész", f"A legfrissebb verzió ({rel.display_version}) már telepítve van.")
            return

        if not interactive and rel.version == state.skipped_version:
            self._status_text = f"Állapot: Kihagyott verzió ({rel.display_version})"
            return

        self._status_text = f"Új verzió: {rel.display_version}!"
        if not interactive and self.config_obj.skip_if_game_running and is_wows_running():
            self._pending_release = rel
            if self._notified_running_version != rel.version:
                self._notified_running_version = rel.version
                self._notify(
                    f"Új Aslain frissítés: {rel.display_version}",
                    "Várakozás a World of Warships bezárására...",
                )
            return

        self._pending_release = None
        self.cmd_queue.put(("show_popup", rel))

    def _notify(self, title: str, message: str) -> None:
        try:
            self.icon.notify(message, title)
        except Exception:
            logger.debug("Tray notification skipped: %s - %s", title, message)

    def _poll_queue(self) -> None:
        try:
            while True:
                cmd, payload = self.cmd_queue.get_nowait()
                self._handle_command(cmd, payload)
        except queue.Empty:
            pass

        if not self.stop_event.is_set():
            self.root.after(200, self._poll_queue)

    def _handle_command(self, cmd: str, payload: Any) -> None:
        if cmd == "quit":
            self.stop_event.set()
            try:
                self.icon.stop()
            except Exception:
                pass
            self.root.quit()
            return

        if cmd == "check_manual":
            threading.Thread(
                target=lambda: self._perform_check(interactive=True),
                daemon=True,
            ).start()
            return

        if cmd == "show_popup" and isinstance(payload, ReleaseInfo):
            if self._active_popup is not None:
                try:
                    if self._active_popup.winfo_exists():
                        self._active_popup.lift()
                        self._active_popup.focus_force()
                        return
                except tk.TclError:
                    pass
            self._active_popup = UpdatePopupDialog(
                self.root,
                payload,
                self.data_dir,
                on_finished=lambda _ok: self._on_popup_closed(),
            )
            return

        if cmd == "open_config":
            ConfigEditorDialog(self.root, self.data_dir)
            return

        if cmd == "open_dashboard":
            if self._active_dashboard is not None:
                try:
                    if self._active_dashboard.winfo_exists():
                        self._active_dashboard.lift()
                        self._active_dashboard.focus_force()
                        return
                except tk.TclError:
                    pass
            dash = MainDashboardWindow(
                self.root,
                self.data_dir,
                on_start_tray=lambda: None,
            )
            self._active_dashboard = dash

    def _on_popup_closed(self) -> None:
        self._active_popup = None
        state = load_state(self.data_dir)
        if state.installed_version:
            self._status_text = f"Állapot: {state.installed_version}"


def run_tray_monitor(data_dir: Path) -> None:
    """Starts the system tray monitor loop."""
    app = TrayMonitorApp(data_dir)
    app.run()
