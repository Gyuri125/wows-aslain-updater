"""Windows Startup Registry, Task Scheduler, and single-instance mutex helpers."""

from __future__ import annotations

import ctypes
import logging
from pathlib import Path
import subprocess
import sys

if sys.platform == "win32":
    import winreg
else:
    winreg = None

logger = logging.getLogger("aslain_updater.autostart")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "WoWsAslainUpdater"
SCHEDULED_TASK_NAME = "WoWsAslainUpdaterCheck"


def get_launch_command(extra_args: list[str]) -> tuple[str, str]:
    """Returns (executable_path, argument_string) for launching this app invisibly."""
    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        return exe, subprocess.list2cmdline(extra_args)

    py_path = Path(sys.executable).resolve()
    pythonw = py_path.with_name("pythonw.exe")
    launcher = str(pythonw if pythonw.is_file() else py_path)
    main_py = str(Path(__file__).resolve().parent.parent / "main.py")
    args_str = subprocess.list2cmdline([main_py, *extra_args])
    return launcher, args_str


def is_startup_enabled() -> bool:
    """Checks whether the HKCU Run entry for tray startup exists."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return bool(value)
    except OSError:
        return False


def enable_startup() -> tuple[bool, str]:
    """Registers the tray monitor to start automatically when Windows signs in."""
    if winreg is None:
        return False, "A Windows indítás csak Windows rendszeren érhető el."
    exe, args_str = get_launch_command(["--tray"])
    cmd = f'"{exe}" {args_str}'.strip()
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
        logger.info("Enabled Windows startup: %s", cmd)
        return True, "Automatikus indítás bekapcsolva (Tálca háttérfigyelő)."
    except OSError as exc:
        logger.error("Failed to enable startup: %s", exc)
        return False, f"Nem sikerült beállítani az indítást: {exc}"


def disable_startup() -> tuple[bool, str]:
    """Removes the HKCU Run entry."""
    if winreg is None:
        return False, "A Windows indítás csak Windows rendszeren érhető el."
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            try:
                winreg.DeleteValue(key, STARTUP_VALUE_NAME)
            except FileNotFoundError:
                pass
        logger.info("Disabled Windows startup.")
        return True, "Automatikus indítás kikapcsolva."
    except OSError as exc:
        logger.error("Failed to disable startup: %s", exc)
        return False, f"Nem sikerült eltávolítani az indítást: {exc}"


def _decode_win_output(data: bytes | None) -> str:
    if not data:
        return ""
    return data.decode("mbcs", errors="replace").strip()


def is_scheduled_task_enabled() -> bool:
    """Checks whether the periodic Windows Task Scheduler job exists."""
    if sys.platform != "win32":
        return False
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["schtasks", "/Query", "/TN", SCHEDULED_TASK_NAME],
            capture_output=True,
            timeout=10,
            creationflags=creation_flags,
            check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_scheduled_task(interval_minutes: int = 60) -> tuple[bool, str]:
    """Creates or updates a Windows Task Scheduler job that runs '--check' periodically."""
    if sys.platform != "win32":
        return False, "A Feladatütemező csak Windows rendszeren érhető el."

    interval = max(5, min(1439, int(interval_minutes)))
    exe, args_str = get_launch_command(["--check"])
    tr_cmd = f'"{exe}" {args_str}'.strip()

    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            [
                "schtasks",
                "/Create",
                "/F",
                "/TN",
                SCHEDULED_TASK_NAME,
                "/SC",
                "MINUTE",
                "/MO",
                str(interval),
                "/TR",
                tr_cmd,
            ],
            capture_output=True,
            timeout=15,
            creationflags=creation_flags,
            check=False,
        )
        if res.returncode == 0:
            logger.info("Installed scheduled task (%s min): %s", interval, tr_cmd)
            return True, f"Időzített ellenőrzés beállítva ({interval} percenként)."
        detail = _decode_win_output(res.stderr) or _decode_win_output(res.stdout)
        return False, f"schtasks hiba: {detail}"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Nem sikerült létrehozni a feladatot: {exc}"


def remove_scheduled_task() -> tuple[bool, str]:
    """Deletes the periodic Windows Task Scheduler job if present."""
    if sys.platform != "win32":
        return False, "A Feladatütemező csak Windows rendszeren érhető el."
    if not is_scheduled_task_enabled():
        return True, "Az időzített feladat már nincs beállítva."
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["schtasks", "/Delete", "/F", "/TN", SCHEDULED_TASK_NAME],
            capture_output=True,
            timeout=15,
            creationflags=creation_flags,
            check=False,
        )
        if res.returncode == 0:
            logger.info("Removed scheduled task %s.", SCHEDULED_TASK_NAME)
            return True, "Időzített feladat eltávolítva."
        detail = _decode_win_output(res.stderr) or _decode_win_output(res.stdout)
        return False, f"schtasks hiba: {detail}"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"Nem sikerült törölni a feladatot: {exc}"


class SingleInstanceLock:
    """Prevents multiple tray monitor processes from running simultaneously."""

    def __init__(self, name: str = "Global\\WoWsAslainUpdaterTrayMutex") -> None:
        self.name = name
        self._handle: int | None = None

    def acquire(self) -> bool:
        if sys.platform != "win32":
            return True
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            return True
        last_error = kernel32.GetLastError()
        ERROR_ALREADY_EXISTS = 183
        if last_error == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        self._handle = handle
        return True

    def release(self) -> None:
        if sys.platform == "win32" and self._handle:
            ctypes.windll.kernel32.CloseHandle(self._handle)
            self._handle = None
