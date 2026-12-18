"""Tkinter dark-themed UI: Main Dashboard, Update Popup, and Dual-Tab Config Editor."""

from __future__ import annotations

from collections.abc import Callable
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any

from . import APP_NAME, APP_VERSION
from .autostart import (
    disable_startup,
    enable_startup,
    get_launch_command,
    install_scheduled_task,
    is_scheduled_task_enabled,
    is_startup_enabled,
    remove_scheduled_task,
)
from .config import (
    AppConfig,
    AppState,
    get_config_path,
    get_log_path,
    get_resource_path,
    load_config,
    load_state,
    save_config,
    save_state,
)
from .scraper import ReleaseInfo, fetch_latest_release, is_newer_version, utc_now_iso
from .wows import (
    cleanup_old_installers,
    detect_installed_version,
    download_installer,
    find_wows_directory,
    get_default_inf_path,
    is_wows_running,
    locate_aslain_inf_file,
    run_installer,
)

logger = logging.getLogger("aslain_updater.gui")

# Dark naval color palette
BG = "#0f172a"
CARD = "#1e293b"
CARD_ALT = "#263348"
BORDER = "#334155"
TEXT = "#f8fafc"
MUTED = "#94a3b8"
ACCENT = "#38bdf8"
ACCENT_HOVER = "#0ea5e9"
SUCCESS = "#22c55e"
WARNING = "#f59e0b"
DANGER = "#ef4444"
INPUT_BG = "#0b1220"


def apply_window_icon(win: tk.Misc) -> None:
    """Applies app_icon.ico if available on disk or inside PyInstaller bundle."""
    icon_path = get_resource_path("app_icon.ico")
    if icon_path is not None:
        try:
            win.iconbitmap(str(icon_path))
        except tk.TclError:
            pass


def center_window(win: tk.Toplevel | tk.Tk, width: int, height: int) -> None:
    """Centers a window on the primary screen with safe bounds."""
    win.update_idletasks()
    screen_w = win.winfo_screenwidth()
    screen_h = win.winfo_screenheight()
    x = max(0, (screen_w - width) // 2)
    y = max(0, (screen_h - height) // 2)
    win.geometry(f"{width}x{height}+{x}+{y}")


def configure_dark_styles(root: tk.Misc) -> None:
    """Configures ttk theme and custom dark naval widget styles."""
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=BG, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("TFrame", background=BG)
    style.configure("Card.TFrame", background=CARD)
    style.configure("TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Card.TLabel", background=CARD, foreground=TEXT, font=("Segoe UI", 10))
    style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("Segoe UI", 9))
    style.configure("Title.TLabel", background=BG, foreground=TEXT, font=("Segoe UI", 14, "bold"))
    style.configure("CardTitle.TLabel", background=CARD, foreground=ACCENT, font=("Segoe UI", 11, "bold"))

    style.configure(
        "TNotebook",
        background=BG,
        borderwidth=0,
        tabmargins=[2, 4, 2, 0],
    )
    style.configure(
        "TNotebook.Tab",
        background=CARD,
        foreground=MUTED,
        padding=[14, 7],
        font=("Segoe UI", 10, "bold"),
        borderwidth=0,
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", CARD_ALT), ("active", CARD_ALT)],
        foreground=[("selected", ACCENT), ("active", TEXT)],
    )

    style.configure(
        "Accent.Horizontal.TProgressbar",
        troughcolor=INPUT_BG,
        background=ACCENT,
        bordercolor=BORDER,
        lightcolor=ACCENT,
        darkcolor=ACCENT,
    )
    style.configure(
        "Success.Horizontal.TProgressbar",
        troughcolor=INPUT_BG,
        background=SUCCESS,
        bordercolor=BORDER,
        lightcolor=SUCCESS,
        darkcolor=SUCCESS,
    )


def _make_button(
    parent: tk.Misc,
    text: str,
    command: Callable[[], Any],
    bg: str = CARD_ALT,
    fg: str = TEXT,
    active_bg: str = BORDER,
    bold: bool = False,
) -> tk.Button:
    font = ("Segoe UI", 9, "bold" if bold else "normal")
    return tk.Button(
        parent,
        text=text,
        command=command,
        bg=bg,
        fg=fg,
        activebackground=active_bg,
        activeforeground=fg,
        relief=tk.FLAT,
        bd=0,
        padx=12,
        pady=7,
        cursor="hand2",
        font=font,
        highlightthickness=1,
        highlightbackground=BORDER,
    )


def _open_with_default_app(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _format_bytes(num_bytes: int) -> str:
    if num_bytes <= 0:
        return "0 MB"
    return f"{num_bytes / (1024 * 1024):.1f} MB"


class ConfigEditorDialog(tk.Toplevel):
    """Dual-tab configuration dialog for Aslain .inf and updater config.json."""

    def __init__(
        self,
        parent: tk.Misc,
        data_dir: Path,
        on_saved: Callable[[AppConfig], None] | None = None,
        on_save_and_auto_update: Callable[[], None] | None = None,
        on_launch_aslain_gui: Callable[[], None] | None = None,
        initial_tab: int = 0,
    ) -> None:
        super().__init__(parent)
        self.data_dir = data_dir
        self.on_saved = on_saved
        self.on_save_and_auto_update = on_save_and_auto_update
        self.on_launch_aslain_gui = on_launch_aslain_gui
        self.config_obj = load_config(data_dir)
        self.wows_dir = find_wows_directory(self.config_obj.wows_dir)
        self.inf_path = get_default_inf_path(self.wows_dir, self.config_obj.inf_file_path)

        self.title(f"{APP_NAME} — Konfiguráció szerkesztése")
        self.configure(bg=BG)
        self.minsize(720, 560)
        apply_window_icon(self)
        configure_dark_styles(self)

        self._build_ui(initial_tab)
        center_window(self, 800, 640)
        self.transient(parent if isinstance(parent, (tk.Tk, tk.Toplevel)) else None)
        self.grab_set()
        self.focus_force()

    def _build_ui(self, initial_tab: int) -> None:
        container = tk.Frame(self, bg=BG, padx=16, pady=14)
        container.pack(fill=tk.BOTH, expand=True)

        header = tk.Label(
            container,
            text="Konfiguráció és Beállítások",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 14, "bold"),
            anchor="w",
        )
        header.pack(fill=tk.X, pady=(0, 8))

        self.notebook = ttk.Notebook(container)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.tab_inf = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)
        self.tab_cfg = tk.Frame(self.notebook, bg=CARD, padx=14, pady=12)
        self.notebook.add(self.tab_inf, text="Aslain Mod Config (.inf)")
        self.notebook.add(self.tab_cfg, text="Updater Beállítások (config.json)")

        self._build_inf_tab()
        self._build_settings_tab()

        if 0 <= initial_tab < 2:
            self.notebook.select(initial_tab)

    def _build_inf_tab(self) -> None:
        top_row = tk.Frame(self.tab_inf, bg=CARD)
        top_row.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            top_row,
            text="Aslain telepítő opciók fájl (_Aslains_Installer_Options.inf):",
            bg=CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
        ).pack(side=tk.LEFT)

        self.inf_status_lbl = tk.Label(
            top_row,
            text="",
            bg=CARD,
            fg=ACCENT,
            font=("Segoe UI", 9, "bold"),
        )
        self.inf_status_lbl.pack(side=tk.RIGHT)

        path_row = tk.Frame(self.tab_inf, bg=CARD)
        path_row.pack(fill=tk.X, pady=(0, 8))

        self.inf_path_var = tk.StringVar(
            value=str(self.inf_path) if self.inf_path else ""
        )
        self.inf_entry = tk.Entry(
            path_row,
            textvariable=self.inf_path_var,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Consolas", 9),
        )
        self.inf_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5, padx=(0, 8))

        _make_button(path_row, "Tallózás...", self._browse_inf_file).pack(side=tk.LEFT)

        self.inf_text = scrolledtext.ScrolledText(
            self.tab_inf,
            bg=INPUT_BG,
            fg=TEXT,
            insertbackground=TEXT,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Consolas", 10),
            wrap=tk.NONE,
        )
        self.inf_text.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        self._reload_inf_contents()

        btn_row = tk.Frame(self.tab_inf, bg=CARD)
        btn_row.pack(fill=tk.X)

        _make_button(
            btn_row,
            "Mentés (.inf)",
            self._save_inf_file,
            bg=ACCENT,
            fg="#082f49",
            active_bg=ACCENT_HOVER,
            bold=True,
        ).pack(side=tk.LEFT, padx=(0, 8))

        _make_button(
            btn_row,
            "Megnyitás külső szerkesztőben",
            self._open_inf_external,
        ).pack(side=tk.LEFT, padx=(0, 8))

        if self.on_save_and_auto_update is not None:
            _make_button(
                btn_row,
                "Mentés és Auto frissítés indítása",
                self._save_and_run_auto,
                bg=SUCCESS,
                fg="#052e16",
                active_bg="#16a34a",
                bold=True,
            ).pack(side=tk.LEFT, padx=(0, 8))

        if self.on_launch_aslain_gui is not None:
            _make_button(
                btn_row,
                "Modok módosítása (Aslain GUI)",
                self._launch_gui_from_editor,
                bg=WARNING,
                fg="#451a03",
                active_bg="#d97706",
                bold=True,
            ).pack(side=tk.LEFT, padx=(0, 8))

        _make_button(btn_row, "Bezárás", self.destroy).pack(side=tk.RIGHT)

    def _reload_inf_contents(self) -> None:
        raw_path = self.inf_path_var.get().strip()
        target = Path(raw_path) if raw_path else None
        self.inf_text.delete("1.0", tk.END)

        if target and target.is_file():
            try:
                content = target.read_text(encoding="utf-8", errors="replace")
                self.inf_text.insert("1.0", content)
                self.inf_status_lbl.config(text="Megtalálva", fg=SUCCESS)
            except OSError as exc:
                self.inf_text.insert("1.0", f"# Nem sikerült beolvasni: {exc}\n")
                self.inf_status_lbl.config(text="Olvasási hiba", fg=DANGER)
        else:
            self.inf_status_lbl.config(text="Még nincs létrehozva", fg=WARNING)
            placeholder = (
                "; Még nincs _Aslains_Installer_Options.inf fájl ezen az útvonalon.\n"
                "; Ha szeretnéd vizuálisan kiválasztani a modokat, indítsd el az Aslain GUI varázslót,\n"
                "; amely a telepítés végén automatikusan elmenti ezt a fájlt.\n"
                "; Vagy tallózz be egy meglévő .inf fájlt a fenti 'Tallózás...' gombbal.\n"
            )
            self.inf_text.insert("1.0", placeholder)

    def _browse_inf_file(self) -> None:
        initial_dir = str(self.wows_dir) if self.wows_dir else str(Path.home())
        selected = filedialog.askopenfilename(
            parent=self,
            title="Válaszd ki az _Aslains_Installer_Options.inf fájlt",
            initialdir=initial_dir,
            filetypes=[("Aslain INF config", "*.inf"), ("Minden fájl", "*.*")],
        )
        if selected:
            self.inf_path_var.set(selected)
            self.inf_path_cfg_var.set(selected)
            self._reload_inf_contents()

    def _save_inf_file(self) -> bool:
        raw_path = self.inf_path_var.get().strip()
        if not raw_path:
            messagebox.showwarning(
                "Hiányzó útvonal",
                "Adj meg egy érvényes .inf fájl útvonalat mentés előtt!",
                parent=self,
            )
            return False

        target = Path(raw_path)
        content = self.inf_text.get("1.0", tk.END)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self.config_obj.inf_file_path = str(target)
            save_config(self.config_obj, self.data_dir)
            self.inf_path_cfg_var.set(str(target))
            self.inf_status_lbl.config(text="Elmentve", fg=SUCCESS)
            if self.on_saved:
                self.on_saved(self.config_obj)
            return True
        except OSError as exc:
            messagebox.showerror("Mentési hiba", f"Nem sikerült menteni: {exc}", parent=self)
            return False

    def _open_inf_external(self) -> None:
        raw_path = self.inf_path_var.get().strip()
        if not raw_path:
            return
        target = Path(raw_path)
        if not target.is_file():
            if not self._save_inf_file():
                return
        try:
            _open_with_default_app(target)
        except OSError as exc:
            messagebox.showerror("Megnyitási hiba", str(exc), parent=self)

    def _save_and_run_auto(self) -> None:
        if self._save_inf_file():
            cb = self.on_save_and_auto_update
            self.destroy()
            if cb:
                cb()

    def _launch_gui_from_editor(self) -> None:
        cb = self.on_launch_aslain_gui
        self.destroy()
        if cb:
            cb()

    def _build_settings_tab(self) -> None:
        form = tk.Frame(self.tab_cfg, bg=CARD)
        form.pack(fill=tk.BOTH, expand=True)
        form.columnconfigure(1, weight=1)

        self.wows_dir_var = tk.StringVar(
            value=self.config_obj.wows_dir or (str(self.wows_dir) if self.wows_dir else "")
        )
        self.inf_path_cfg_var = tk.StringVar(value=self.config_obj.inf_file_path)
        self.download_dir_var = tk.StringVar(
            value=self.config_obj.download_dir or str(self.config_obj.resolved_download_dir())
        )
        self.interval_var = tk.IntVar(value=self.config_obj.check_interval_minutes)
        self.countdown_var = tk.IntVar(value=self.config_obj.popup_countdown_seconds)

        self.auto_update_var = tk.BooleanVar(value=self.config_obj.auto_update)
        self.skip_running_var = tk.BooleanVar(value=self.config_obj.skip_if_game_running)
        self.cleanup_var = tk.BooleanVar(value=self.config_obj.cleanup_old_installers)
        self.use_github_var = tk.BooleanVar(value=self.config_obj.use_github_feed)
        self.startup_var = tk.BooleanVar(value=is_startup_enabled())
        self.task_sched_var = tk.BooleanVar(value=is_scheduled_task_enabled())

        def add_path_row(row: int, label: str, var: tk.StringVar, browse_cmd: Callable[[], None], extra_btn: tuple[str, Callable[[], None]] | None = None) -> None:
            tk.Label(form, text=label, bg=CARD, fg=TEXT, anchor="w").grid(
                row=row, column=0, sticky="w", pady=6, padx=(0, 10)
            )
            entry = tk.Entry(
                form,
                textvariable=var,
                bg=INPUT_BG,
                fg=TEXT,
                insertbackground=TEXT,
                relief=tk.FLAT,
                highlightthickness=1,
                highlightbackground=BORDER,
                font=("Consolas", 9),
            )
            entry.grid(row=row, column=1, sticky="ew", ipady=5, pady=6)
            btns = tk.Frame(form, bg=CARD)
            btns.grid(row=row, column=2, sticky="e", padx=(8, 0))
            _make_button(btns, "Tallózás", browse_cmd).pack(side=tk.LEFT)
            if extra_btn:
                _make_button(btns, extra_btn[0], extra_btn[1]).pack(side=tk.LEFT, padx=(6, 0))

        add_path_row(0, "WoWs mappa:", self.wows_dir_var, self._browse_wows_dir, ("Auto", self._autodetect_wows))
        add_path_row(1, "Aslain .inf útvonal:", self.inf_path_cfg_var, self._browse_inf_cfg)
        add_path_row(2, "Letöltési mappa:", self.download_dir_var, self._browse_download_dir)

        num_frame = tk.Frame(form, bg=CARD)
        num_frame.grid(row=3, column=0, columnspan=3, sticky="ew", pady=8)

        tk.Label(num_frame, text="Ellenőrzési időköz (perc):", bg=CARD, fg=TEXT).pack(side=tk.LEFT)
        tk.Spinbox(
            num_frame,
            from_=5,
            to=1440,
            textvariable=self.interval_var,
            width=7,
            bg=INPUT_BG,
            fg=TEXT,
            buttonbackground=CARD_ALT,
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=(8, 24))

        tk.Label(num_frame, text="Popup visszaszámlálás (mp):", bg=CARD, fg=TEXT).pack(side=tk.LEFT)
        tk.Spinbox(
            num_frame,
            from_=0,
            to=300,
            textvariable=self.countdown_var,
            width=7,
            bg=INPUT_BG,
            fg=TEXT,
            buttonbackground=CARD_ALT,
            relief=tk.FLAT,
        ).pack(side=tk.LEFT, padx=(8, 0))

        checks = [
            (self.auto_update_var, "Automatikus csendes telepítés (ha van frissítés és .inf config)"),
            (self.skip_running_var, "Várakozás / halasztás, ha fut a World of Warships"),
            (self.cleanup_var, "Régi letöltött telepítők automatikus törlése"),
            (self.use_github_var, "GitHub Actions gyors verzió-feed használata (fórum fallback-kel)"),
            (self.startup_var, "Automatikus indítás a Windows-zal (Tálca háttérfigyelő)"),
            (self.task_sched_var, "Windows Feladatütemező (periodikus --check háttérben)"),
        ]

        chk_frame = tk.Frame(form, bg=CARD)
        chk_frame.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(4, 10))
        for var, text in checks:
            tk.Checkbutton(
                chk_frame,
                text=text,
                variable=var,
                bg=CARD,
                fg=TEXT,
                selectcolor=INPUT_BG,
                activebackground=CARD,
                activeforeground=TEXT,
                anchor="w",
                font=("Segoe UI", 9),
            ).pack(fill=tk.X, pady=2)

        info_lbl = tk.Label(
            form,
            text=f"Config mappa: {self.data_dir}",
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 8),
            anchor="w",
        )
        info_lbl.grid(row=5, column=0, columnspan=3, sticky="w", pady=(2, 8))

        btn_row = tk.Frame(self.tab_cfg, bg=CARD)
        btn_row.pack(fill=tk.X, pady=(6, 0))

        _make_button(
            btn_row,
            "Beállítások mentése",
            self._save_settings,
            bg=ACCENT,
            fg="#082f49",
            active_bg=ACCENT_HOVER,
            bold=True,
        ).pack(side=tk.LEFT, padx=(0, 8))

        _make_button(
            btn_row,
            "config.json megnyitása",
            self._open_config_json,
        ).pack(side=tk.LEFT, padx=(0, 8))

        _make_button(
            btn_row,
            "Naplófájl megnyitása",
            self._open_log_file,
        ).pack(side=tk.LEFT, padx=(0, 8))

        _make_button(btn_row, "Bezárás", self.destroy).pack(side=tk.RIGHT)

    def _browse_wows_dir(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title="World of Warships mappa kiválasztása")
        if chosen:
            self.wows_dir_var.set(chosen)

    def _autodetect_wows(self) -> None:
        found = find_wows_directory("")
        if found:
            self.wows_dir_var.set(str(found))
            inf = locate_aslain_inf_file(found, "")
            if inf and not self.inf_path_cfg_var.get().strip():
                self.inf_path_cfg_var.set(str(inf))
                self.inf_path_var.set(str(inf))
                self._reload_inf_contents()
            messagebox.showinfo("Felismerve", f"Játékmappa megtalálva:\n{found}", parent=self)
        else:
            messagebox.showwarning("Nem található", "Nem sikerült automatikusan megtalálni a WoWs mappát.", parent=self)

    def _browse_inf_cfg(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self,
            title="_Aslains_Installer_Options.inf kiválasztása",
            filetypes=[("Aslain INF", "*.inf"), ("Minden fájl", "*.*")],
        )
        if chosen:
            self.inf_path_cfg_var.set(chosen)
            self.inf_path_var.set(chosen)
            self._reload_inf_contents()

    def _browse_download_dir(self) -> None:
        chosen = filedialog.askdirectory(parent=self, title="Letöltési mappa kiválasztása")
        if chosen:
            self.download_dir_var.set(chosen)

    def _save_settings(self) -> None:
        try:
            interval = max(5, int(self.interval_var.get()))
        except (ValueError, tk.TclError):
            interval = 60
        try:
            countdown = max(0, int(self.countdown_var.get()))
        except (ValueError, tk.TclError):
            countdown = 20

        self.config_obj.wows_dir = self.wows_dir_var.get().strip()
        self.config_obj.inf_file_path = self.inf_path_cfg_var.get().strip()
        self.config_obj.download_dir = self.download_dir_var.get().strip()
        self.config_obj.check_interval_minutes = interval
        self.config_obj.popup_countdown_seconds = countdown
        self.config_obj.auto_update = bool(self.auto_update_var.get())
        self.config_obj.skip_if_game_running = bool(self.skip_running_var.get())
        self.config_obj.cleanup_old_installers = bool(self.cleanup_var.get())
        self.config_obj.use_github_feed = bool(self.use_github_var.get())

        save_config(self.config_obj, self.data_dir)

        messages: list[str] = ["A config.json elmentve."]

        # Apply Windows Startup toggle
        want_startup = bool(self.startup_var.get())
        if want_startup != is_startup_enabled():
            ok, msg = enable_startup() if want_startup else disable_startup()
            messages.append(msg if ok else f"Figyelem: {msg}")

        # Apply Task Scheduler toggle
        want_task = bool(self.task_sched_var.get())
        if want_task:
            ok, msg = install_scheduled_task(interval)
            messages.append(msg if ok else f"Figyelem: {msg}")
        elif is_scheduled_task_enabled():
            ok, msg = remove_scheduled_task()
            messages.append(msg if ok else f"Figyelem: {msg}")

        if self.on_saved:
            self.on_saved(self.config_obj)

        messagebox.showinfo("Mentve", "\n".join(messages), parent=self)

    def _open_config_json(self) -> None:
        cfg_path = get_config_path(self.data_dir)
        if not cfg_path.is_file():
            save_config(self.config_obj, self.data_dir)
        _open_with_default_app(cfg_path)

    def _open_log_file(self) -> None:
        log_path = get_log_path(self.data_dir)
        if not log_path.is_file():
            log_path.write_text("", encoding="utf-8")
        _open_with_default_app(log_path)


class UpdatePopupDialog(tk.Toplevel):
    """Notification popup shown when a new Aslain Modpack release is detected."""

    def __init__(
        self,
        parent: tk.Misc,
        release: ReleaseInfo,
        data_dir: Path,
        on_finished: Callable[[bool], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.release = release
        self.data_dir = data_dir
        self.on_finished = on_finished

        self.config_obj = load_config(data_dir)
        self.state_obj = load_state(data_dir)
        self.wows_dir = find_wows_directory(self.config_obj.wows_dir)
        self.inf_path = locate_aslain_inf_file(self.wows_dir, self.config_obj.inf_file_path)
        self.current_version = detect_installed_version(
            self.state_obj, self.wows_dir, self.config_obj.resolved_download_dir()
        )
        self.game_running = is_wows_running()

        self._countdown_active = False
        self._countdown_remaining = int(self.config_obj.popup_countdown_seconds)
        self._countdown_after_id: str | None = None
        self._installing = False
        self._cancel_event = threading.Event()

        self.title(f"{APP_NAME} — Új frissítés!")
        self.configure(bg=BG)
        self.minsize(620, 500)
        apply_window_icon(self)
        configure_dark_styles(self)

        self._build_ui()
        center_window(self, 680, 560)
        self.protocol("WM_DELETE_WINDOW", self._on_later)

        # Surface briefly on top without trapping other windows permanently
        try:
            self.attributes("-topmost", True)
            self.after(1200, lambda: self._safe_set_topmost(False))
        except tk.TclError:
            pass
        self.lift()
        self.focus_force()

        self._maybe_start_countdown()

    def _safe_set_topmost(self, flag: bool) -> None:
        try:
            if self.winfo_exists():
                self.attributes("-topmost", flag)
        except tk.TclError:
            pass

    def _build_ui(self) -> None:
        root = tk.Frame(self, bg=BG, padx=18, pady=16)
        root.pack(fill=tk.BOTH, expand=True)

        # Header
        top_card = tk.Frame(root, bg=CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        top_card.pack(fill=tk.X, pady=(0, 10))

        title_row = tk.Frame(top_card, bg=CARD)
        title_row.pack(fill=tk.X)

        tk.Label(
            title_row,
            text="Új Aslain Modpack frissítés érhető el!",
            bg=CARD,
            fg=ACCENT,
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT)

        src_text = "GitHub Feed" if self.release.source == "github_feed" else "Aslain Fórum"
        tk.Label(
            title_row,
            text=src_text,
            bg=CARD_ALT,
            fg=MUTED,
            padx=8,
            pady=2,
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT)

        cur_disp = self.current_version or "Ismeretlen"
        date_part = f" ({self.release.release_date})" if self.release.release_date else ""
        ver_text = f"Jelenlegi: {cur_disp}   →   Új verzió: {self.release.display_version}{date_part}"
        tk.Label(
            top_card,
            text=ver_text,
            bg=CARD,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(6, 2))

        inf_status = (
            f"Config (.inf): {self.inf_path}"
            if self.inf_path
            else "Config (.inf): Nem található (első telepítéshez vagy manuális módosításhoz ajánlott a GUI)"
        )
        tk.Label(
            top_card,
            text=inf_status,
            bg=CARD,
            fg=SUCCESS if self.inf_path else WARNING,
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X)

        # Warning if WoWs is currently running
        if self.game_running:
            warn_card = tk.Frame(root, bg="#451a03", padx=12, pady=8, highlightthickness=1, highlightbackground=WARNING)
            warn_card.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                warn_card,
                text="Figyelem: A World of Warships jelenleg fut! Zárd be a játékot a telepítés előtt.",
                bg="#451a03",
                fg="#fde68a",
                font=("Segoe UI", 9, "bold"),
                anchor="w",
            ).pack(fill=tk.X)

        # Changelog
        tk.Label(
            root,
            text="Változásnapló (Changelog):",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self.changelog_box = scrolledtext.ScrolledText(
            root,
            height=9,
            bg=INPUT_BG,
            fg=TEXT,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Segoe UI", 9),
            wrap=tk.WORD,
        )
        self.changelog_box.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        if self.release.changelog:
            self.changelog_box.insert("1.0", "\n".join(f"• {line}" for line in self.release.changelog))
        else:
            self.changelog_box.insert("1.0", f"Fájlnév: {self.release.filename}\nForrás: {self.release.forum_url}")
        self.changelog_box.configure(state=tk.DISABLED)

        # Question prompt
        tk.Label(
            root,
            text="Szeretnéd módosítani a konfigurációt telepítés előtt?",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        # Countdown / Progress panel
        self.status_card = tk.Frame(root, bg=CARD, padx=12, pady=10, highlightthickness=1, highlightbackground=BORDER)
        self.status_card.pack(fill=tk.X, pady=(0, 10))

        status_top = tk.Frame(self.status_card, bg=CARD)
        status_top.pack(fill=tk.X, pady=(0, 6))

        self.status_lbl = tk.Label(
            status_top,
            text="Válassz műveletet a folytatáshoz.",
            bg=CARD,
            fg=TEXT,
            font=("Segoe UI", 9),
            anchor="w",
        )
        self.status_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.pause_btn = _make_button(status_top, "Szünet", self._pause_countdown)
        self.cancel_dl_btn = _make_button(status_top, "Mégse", self._cancel_download, bg=DANGER, fg=TEXT)

        self.progress = ttk.Progressbar(
            self.status_card,
            mode="determinate",
            style="Accent.Horizontal.TProgressbar",
        )
        self.progress.pack(fill=tk.X)

        # Action buttons
        btn_row = tk.Frame(root, bg=BG)
        btn_row.pack(fill=tk.X)

        self.auto_btn = _make_button(
            btn_row,
            "Automatikus frissítés most",
            lambda: self._start_install("A"),
            bg=SUCCESS,
            fg="#052e16",
            active_bg="#16a34a",
            bold=True,
        )
        self.auto_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.config_btn = _make_button(
            btn_row,
            "Config módosítása",
            self._open_config_editor,
            bg=ACCENT,
            fg="#082f49",
            active_bg=ACCENT_HOVER,
            bold=True,
        )
        self.config_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.gui_btn = _make_button(
            btn_row,
            "Modok módosítása (Aslain GUI)",
            lambda: self._start_install("M"),
            bg=WARNING,
            fg="#451a03",
            active_bg="#d97706",
            bold=True,
        )
        self.gui_btn.pack(side=tk.LEFT, padx=(0, 8))

        self.later_btn = _make_button(btn_row, "Később", self._on_later)
        self.later_btn.pack(side=tk.RIGHT)

        self.skip_btn = _make_button(btn_row, "Verzió kihagyása", self._on_skip_version)
        self.skip_btn.pack(side=tk.RIGHT, padx=(0, 8))

    def _maybe_start_countdown(self) -> None:
        if not self.config_obj.auto_update:
            self.status_lbl.config(text="Automatikus frissítés kikapcsolva — válassz műveletet.")
            return
        if self.inf_path is None:
            self.status_lbl.config(
                text="Nincs mentett .inf config — ajánlott a Config módosítása vagy az Aslain GUI."
            )
            return
        if self.game_running and self.config_obj.skip_if_game_running:
            self.status_lbl.config(text="Automatikus telepítés szüneteltetve, mert fut a játék.")
            return

        if self._countdown_remaining <= 0:
            self._start_install("A")
            return

        self._countdown_active = True
        self.pause_btn.pack(side=tk.RIGHT)
        self.progress.configure(maximum=max(1, self._countdown_remaining), value=self._countdown_remaining)
        self._tick_countdown()

    def _tick_countdown(self) -> None:
        if not self._countdown_active or self._installing:
            return
        if self._countdown_remaining <= 0:
            self._countdown_active = False
            self.pause_btn.pack_forget()
            self._start_install("A")
            return

        self.status_lbl.config(
            text=f"Automatikus csendes frissítés indul {self._countdown_remaining} mp múlva...",
            fg=ACCENT,
        )
        self.progress.configure(value=self._countdown_remaining)
        self._countdown_remaining -= 1
        self._countdown_after_id = self.after(1000, self._tick_countdown)

    def _pause_countdown(self) -> None:
        self._countdown_active = False
        if self._countdown_after_id is not None:
            try:
                self.after_cancel(self._countdown_after_id)
            except tk.TclError:
                pass
            self._countdown_after_id = None
        self.pause_btn.pack_forget()
        self.progress.configure(value=0)
        self.status_lbl.config(text="Visszaszámlálás megállítva.", fg=MUTED)

    def _open_config_editor(self) -> None:
        self._pause_countdown()
        ConfigEditorDialog(
            self,
            self.data_dir,
            on_saved=self._on_config_updated,
            on_save_and_auto_update=lambda: self._start_install("A"),
            on_launch_aslain_gui=lambda: self._start_install("M"),
            initial_tab=0,
        )

    def _on_config_updated(self, new_cfg: AppConfig) -> None:
        self.config_obj = new_cfg
        self.wows_dir = find_wows_directory(new_cfg.wows_dir)
        self.inf_path = locate_aslain_inf_file(self.wows_dir, new_cfg.inf_file_path)

    def _set_buttons_enabled(self, enabled: bool) -> None:
        state = tk.NORMAL if enabled else tk.DISABLED
        for btn in (self.auto_btn, self.config_btn, self.gui_btn, self.skip_btn):
            btn.configure(state=state)

    def _cancel_download(self) -> None:
        self._cancel_event.set()
        self.status_lbl.config(text="Letöltés megszakítása...", fg=WARNING)

    def _start_install(self, mode: str) -> None:
        if self._installing:
            return
        self._pause_countdown()

        if is_wows_running():
            proceed = messagebox.askyesno(
                "Fut a játék",
                "A World of Warships jelenleg fut. A telepítő hibázhat, ha a játék nyitva van.\n"
                "Biztosan elindítod most?",
                parent=self,
            )
            if not proceed:
                return

        self._installing = True
        self._cancel_event.clear()
        self._set_buttons_enabled(False)
        self.later_btn.configure(text="Bezárás", state=tk.DISABLED)
        self.cancel_dl_btn.pack(side=tk.RIGHT)
        self.progress.configure(style="Accent.Horizontal.TProgressbar", maximum=100, value=0)
        self.status_lbl.config(text=f"Előkészítés: {self.release.filename}...", fg=ACCENT)

        worker = threading.Thread(
            target=self._install_worker,
            args=(mode,),
            daemon=True,
        )
        worker.start()

    def _install_worker(self, mode: str) -> None:
        download_dir = self.config_obj.resolved_download_dir()
        target_path = download_dir / self.release.filename

        try:
            if self.config_obj.cleanup_old_installers:
                cleanup_old_installers(download_dir, self.release.filename)

            if not target_path.is_file():
                def on_progress(done: int, total: int, speed_bps: float) -> None:
                    self._post(lambda: self._update_download_ui(done, total, speed_bps))

                download_installer(
                    self.release.download_url,
                    target_path,
                    progress_cb=on_progress,
                    cancel_event=self._cancel_event,
                )

            self._post(self._switch_to_installing_ui)

            inf_path = locate_aslain_inf_file(self.wows_dir, self.config_obj.inf_file_path)
            ok, msg = run_installer(target_path, mode, inf_path, self.wows_dir)

            if ok:
                state = load_state(self.data_dir)
                state.installed_version = self.release.version
                state.last_seen_version = self.release.version
                state.last_checked_at = utc_now_iso()
                state.last_installer_path = str(target_path)
                save_state(state, self.data_dir)

            self._post(lambda: self._on_install_complete(ok, msg))
        except InterruptedError:
            self._post(lambda: self._on_install_complete(False, "A letöltés megszakítva."))
        except Exception as exc:
            logger.exception("Installation failed")
            self._post(lambda: self._on_install_complete(False, f"Hiba történt: {exc}"))

    def _post(self, fn: Callable[[], None]) -> None:
        try:
            if self.winfo_exists():
                self.after(0, fn)
        except tk.TclError:
            pass

    def _update_download_ui(self, done: int, total: int, speed_bps: float) -> None:
        if total > 0:
            pct = min(100.0, (done / total) * 100.0)
            self.progress.configure(mode="determinate", maximum=100, value=pct)
            speed_mb = speed_bps / (1024 * 1024)
            self.status_lbl.config(
                text=f"Letöltés: {_format_bytes(done)} / {_format_bytes(total)} ({pct:.0f}% • {speed_mb:.1f} MB/s)",
                fg=ACCENT,
            )
        else:
            self.progress.configure(mode="indeterminate")
            self.status_lbl.config(text=f"Letöltés: {_format_bytes(done)}...", fg=ACCENT)

    def _switch_to_installing_ui(self) -> None:
        self.cancel_dl_btn.pack_forget()
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.status_lbl.config(text="Aslain Modpack telepítése folyamatban...", fg=ACCENT)

    def _on_install_complete(self, success: bool, message: str) -> None:
        self._installing = False
        self.cancel_dl_btn.pack_forget()
        try:
            self.progress.stop()
        except tk.TclError:
            pass
        self.progress.configure(
            mode="determinate",
            maximum=100,
            value=100 if success else 0,
            style="Success.Horizontal.TProgressbar" if success else "Accent.Horizontal.TProgressbar",
        )
        self.status_lbl.config(text=message, fg=SUCCESS if success else DANGER)
        self.later_btn.configure(text="Bezárás", state=tk.NORMAL)
        if not success:
            self._set_buttons_enabled(True)
        if self.on_finished:
            self.on_finished(success)

    def _on_skip_version(self) -> None:
        self._pause_countdown()
        state = load_state(self.data_dir)
        state.skipped_version = self.release.version
        save_state(state, self.data_dir)
        if self.on_finished:
            self.on_finished(False)
        self.destroy()

    def _on_later(self) -> None:
        if self._installing:
            return
        self._pause_countdown()
        if self.on_finished:
            self.on_finished(False)
        self.destroy()


class MainDashboardWindow(tk.Toplevel):
    """Primary desktop window for checking, configuring, and launching background monitoring."""

    def __init__(
        self,
        parent: tk.Misc,
        data_dir: Path,
        on_start_tray: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.data_dir = data_dir
        self.on_start_tray = on_start_tray
        self.config_obj = load_config(data_dir)
        self.state_obj = load_state(data_dir)
        self.latest_release: ReleaseInfo | None = None
        self._busy = False

        self.title(f"{APP_NAME} v{APP_VERSION}")
        self.configure(bg=BG)
        self.minsize(720, 520)
        apply_window_icon(self)
        configure_dark_styles(self)

        self._build_ui()
        center_window(self, 780, 580)
        self._refresh_environment_labels()
        self.after(300, self.check_for_updates_async)

    def _build_ui(self) -> None:
        root = tk.Frame(self, bg=BG, padx=18, pady=16)
        root.pack(fill=tk.BOTH, expand=True)

        # Header
        hdr = tk.Frame(root, bg=BG)
        hdr.pack(fill=tk.X, pady=(0, 12))
        tk.Label(
            hdr,
            text=f"{APP_NAME}",
            bg=BG,
            fg=TEXT,
            font=("Segoe UI", 16, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            hdr,
            text=f"v{APP_VERSION}",
            bg=CARD,
            fg=ACCENT,
            padx=8,
            pady=3,
            font=("Segoe UI", 9, "bold"),
        ).pack(side=tk.RIGHT)

        # Status Grid Card
        card = tk.Frame(root, bg=CARD, padx=14, pady=12, highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill=tk.X, pady=(0, 12))
        card.columnconfigure(1, weight=1)

        self.lbl_wows = self._add_status_row(card, 0, "World of Warships:")
        self.lbl_inf = self._add_status_row(card, 1, "Aslain .inf config:")
        self.lbl_installed = self._add_status_row(card, 2, "Telepített verzió:")
        self.lbl_latest = self._add_status_row(card, 3, "Legfrissebb verzió:")
        self.lbl_automation = self._add_status_row(card, 4, "Háttér-automatizálás:")

        # Action Buttons
        btn_row = tk.Frame(root, bg=BG)
        btn_row.pack(fill=tk.X, pady=(0, 12))

        self.btn_check = _make_button(
            btn_row,
            "Frissítés keresése",
            self.check_for_updates_async,
            bg=ACCENT,
            fg="#082f49",
            active_bg=ACCENT_HOVER,
            bold=True,
        )
        self.btn_check.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_auto = _make_button(
            btn_row,
            "Frissítés most (Auto)",
            lambda: self._run_install_mode("A"),
            bg=SUCCESS,
            fg="#052e16",
            active_bg="#16a34a",
            bold=True,
        )
        self.btn_auto.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_gui = _make_button(
            btn_row,
            "Modok módosítása (Aslain GUI)",
            lambda: self._run_install_mode("M"),
            bg=WARNING,
            fg="#451a03",
            active_bg="#d97706",
            bold=True,
        )
        self.btn_gui.pack(side=tk.LEFT, padx=(0, 8))

        _make_button(btn_row, "Config szerkesztése", self._open_config).pack(side=tk.LEFT, padx=(0, 8))
        _make_button(btn_row, "Háttérfigyelő (Tálca)", self._launch_tray).pack(side=tk.RIGHT)

        # Progress bar
        self.progress = ttk.Progressbar(
            root,
            mode="determinate",
            style="Accent.Horizontal.TProgressbar",
        )
        self.progress.pack(fill=tk.X, pady=(0, 10))

        # Activity log
        tk.Label(
            root,
            text="Napló:",
            bg=BG,
            fg=MUTED,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self.log_box = scrolledtext.ScrolledText(
            root,
            bg=INPUT_BG,
            fg=TEXT,
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=BORDER,
            font=("Consolas", 9),
            wrap=tk.WORD,
            state=tk.DISABLED,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True)

    def _add_status_row(self, parent: tk.Frame, row: int, label: str) -> tk.Label:
        tk.Label(
            parent,
            text=label,
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
        val_lbl = tk.Label(
            parent,
            text="...",
            bg=CARD,
            fg=TEXT,
            font=("Segoe UI", 9),
            anchor="w",
        )
        val_lbl.grid(row=row, column=1, sticky="ew", pady=3)
        return val_lbl

    def _log(self, msg: str) -> None:
        logger.info(msg)
        self.log_box.configure(state=tk.NORMAL)
        self.log_box.insert(tk.END, f"{msg}\n")
        self.log_box.see(tk.END)
        self.log_box.configure(state=tk.DISABLED)

    def _refresh_environment_labels(self) -> None:
        self.config_obj = load_config(self.data_dir)
        self.state_obj = load_state(self.data_dir)
        wows_dir = find_wows_directory(self.config_obj.wows_dir)
        inf_path = locate_aslain_inf_file(wows_dir, self.config_obj.inf_file_path)
        installed = detect_installed_version(
            self.state_obj, wows_dir, self.config_obj.resolved_download_dir()
        )

        self.lbl_wows.config(
            text=str(wows_dir) if wows_dir else "Nem található (állítsd be a Configban)",
            fg=TEXT if wows_dir else WARNING,
        )
        self.lbl_inf.config(
            text=str(inf_path) if inf_path else "Nincs mentett .inf (első telepítéshez használd a GUI-t)",
            fg=SUCCESS if inf_path else WARNING,
        )
        self.lbl_installed.config(text=installed or "Ismeretlen / Még nincs telepítve")

        startup_txt = "Bekapcsolva" if is_startup_enabled() else "Kikapcsolva"
        task_txt = "Bekapcsolva" if is_scheduled_task_enabled() else "Kikapcsolva"
        self.lbl_automation.config(
            text=f"Windows indítás (Tálca): {startup_txt}   |   Feladatütemező: {task_txt}"
        )

    def check_for_updates_async(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.lbl_latest.config(text="Ellenőrzés...", fg=ACCENT)
        self._log("Legfrissebb Aslain verzió lekérdezése...")

        def worker() -> None:
            rel = fetch_latest_release(self.config_obj)
            self.after(0, lambda: self._on_check_done(rel))

        threading.Thread(target=worker, daemon=True).start()

    def _on_check_done(self, rel: ReleaseInfo | None) -> None:
        self._busy = False
        if rel is None:
            self.lbl_latest.config(text="Lekérdezés sikertelen", fg=DANGER)
            self._log("[!] Nem sikerült elérni sem a GitHub feedet, sem az Aslain fórumot.")
            return

        self.latest_release = rel
        self.state_obj.last_checked_at = utc_now_iso()
        self.state_obj.last_seen_version = rel.version
        save_state(self.state_obj, self.data_dir)

        wows_dir = find_wows_directory(self.config_obj.wows_dir)
        installed = detect_installed_version(
            self.state_obj, wows_dir, self.config_obj.resolved_download_dir()
        )
        newer = is_newer_version(rel.version, installed)

        date_str = f" ({rel.release_date})" if rel.release_date else ""
        src_str = "GitHub Feed" if rel.source == "github_feed" else "Aslain Fórum"
        status_str = "ÚJ FRISSÍTÉS!" if newer else "Naprakész"

        self.lbl_latest.config(
            text=f"{rel.display_version}{date_str} [{src_str}] — {status_str}",
            fg=WARNING if newer else SUCCESS,
        )
        self._log(f"Talált verzió: {rel.display_version}{date_str} (forrás: {src_str}) -> {status_str}")

        if newer and rel.version != self.state_obj.skipped_version:
            UpdatePopupDialog(
                self,
                rel,
                self.data_dir,
                on_finished=lambda _ok: self._refresh_environment_labels(),
            )

    def _run_install_mode(self, mode: str) -> None:
        if self._busy:
            return
        if self.latest_release is not None:
            UpdatePopupDialog(
                self,
                self.latest_release,
                self.data_dir,
                on_finished=lambda _ok: self._refresh_environment_labels(),
            )._start_install(mode)
            return

        self._busy = True
        self._log("Release link lekérése a telepítéshez...")

        def worker() -> None:
            rel = fetch_latest_release(self.config_obj)
            self.after(0, lambda: self._after_fetch_for_install(rel, mode))

        threading.Thread(target=worker, daemon=True).start()

    def _after_fetch_for_install(self, rel: ReleaseInfo | None, mode: str) -> None:
        self._busy = False
        if rel is None:
            messagebox.showerror("Hiba", "Nem sikerült lekérni a legfrissebb telepítő linkjét.", parent=self)
            return
        self.latest_release = rel
        popup = UpdatePopupDialog(
            self,
            rel,
            self.data_dir,
            on_finished=lambda _ok: self._refresh_environment_labels(),
        )
        popup._start_install(mode)

    def _open_config(self) -> None:
        ConfigEditorDialog(
            self,
            self.data_dir,
            on_saved=lambda _cfg: self._refresh_environment_labels(),
            initial_tab=0,
        )

    def _launch_tray(self) -> None:
        if self.on_start_tray is not None:
            self.destroy()
            self.on_start_tray()
            return
        exe, args_str = get_launch_command(["--tray", "--data-dir", str(self.data_dir)])
        cmd = f'"{exe}" {args_str}'.strip()
        try:
            creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            )
            subprocess.Popen(cmd, creationflags=creation_flags)
            self.destroy()
        except OSError as exc:
            messagebox.showerror("Hiba", f"Nem sikerült elindítani a tálca figyelőt: {exc}", parent=self)


def run_main_dashboard(data_dir: Path) -> None:
    root = tk.Tk()
    root.withdraw()
    apply_window_icon(root)
    app = MainDashboardWindow(root, data_dir)
    app.wait_window()
    try:
        root.destroy()
    except tk.TclError:
        pass


def run_config_editor(data_dir: Path) -> None:
    root = tk.Tk()
    root.withdraw()
    apply_window_icon(root)
    dlg = ConfigEditorDialog(root, data_dir)
    dlg.wait_window()
    root.destroy()


def run_update_popup(release: ReleaseInfo, data_dir: Path) -> None:
    root = tk.Tk()
    root.withdraw()
    apply_window_icon(root)
    dlg = UpdatePopupDialog(root, release, data_dir)
    dlg.wait_window()
    root.destroy()
