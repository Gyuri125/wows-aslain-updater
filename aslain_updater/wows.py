"""World of Warships detection, download, process check, and installer execution."""

from __future__ import annotations

from collections.abc import Callable
import ctypes
import glob
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import requests

from .config import AppState
from .scraper import (
    HEADERS,
    extract_version_from_filename,
    parse_version_tuple,
)

if sys.platform == "win32":
    import winreg
else:
    winreg = None

logger = logging.getLogger("aslain_updater.wows")

WOWS_PROCESS_NAMES = (
    "worldofwarships64.exe",
    "worldofwarships32.exe",
    "worldofwarships.exe",
)


def find_wows_directory(configured_dir: str = "") -> Path | None:
    """Locates the World of Warships directory via config, Registry, WGC metadata, and common paths."""
    if configured_dir.strip():
        candidate = Path(configured_dir.strip())
        if candidate.is_dir():
            return candidate

    # 1. Windows Registry (Uninstall keys for WGC and Steam)
    if winreg is not None:
        registry_paths = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for root, subkey in registry_paths:
            try:
                with winreg.OpenKey(root, subkey) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            app_key_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, app_key_name) as app_key:
                                display_name, _ = winreg.QueryValueEx(app_key, "DisplayName")
                                if "World of Warships" in str(display_name):
                                    install_loc, _ = winreg.QueryValueEx(app_key, "InstallLocation")
                                    if install_loc and Path(install_loc).is_dir():
                                        return Path(install_loc)
                        except (OSError, FileNotFoundError):
                            continue
            except OSError:
                continue

    # 2. Wargaming Game Center metadata files
    wgc_apps_dir = Path(r"C:\ProgramData\Wargaming.net\GameCenter\apps")
    if wgc_apps_dir.is_dir():
        for entry in wgc_apps_dir.glob("wows*"):
            if entry.is_file():
                try:
                    content = entry.read_text(encoding="utf-8", errors="ignore").strip()
                    for line in content.splitlines():
                        p = Path(line.strip())
                        if p.is_dir():
                            return p
                except OSError:
                    continue

    # 3. Common WGC and Steam installation paths across drives
    common_subpaths = [
        r"Games\World_of_Warships",
        r"Games\World_of_Warships_EU",
        r"Games\World_of_Warships_NA",
        r"Games\World_of_Warships_ASIA",
        r"SteamLibrary\steamapps\common\World of Warships",
        r"Program Files (x86)\Steam\steamapps\common\World of Warships",
        r"Program Files\Steam\steamapps\common\World of Warships",
    ]
    for drive in ("C:", "D:", "E:", "F:"):
        for sub in common_subpaths:
            candidate = Path(f"{drive}\\{sub}")
            if candidate.is_dir():
                return candidate

    return None


def locate_aslain_inf_file(
    wows_dir: Path | None, configured_inf: str = ""
) -> Path | None:
    """Finds Aslain's saved options (.inf) file from explicit config or game directory."""
    if configured_inf.strip():
        candidate = Path(configured_inf.strip())
        if candidate.is_file():
            return candidate

    if wows_dir is None:
        return None

    candidates = [
        wows_dir / "Aslain_Modpack" / "_Aslains_Installer_Options.inf",
        wows_dir / "_Aslains_Installer_Options.inf",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def get_default_inf_path(wows_dir: Path | None, configured_inf: str = "") -> Path | None:
    """Returns existing .inf path or the expected standard path inside Aslain_Modpack."""
    existing = locate_aslain_inf_file(wows_dir, configured_inf)
    if existing is not None:
        return existing
    if configured_inf.strip():
        return Path(configured_inf.strip())
    if wows_dir is not None:
        return wows_dir / "Aslain_Modpack" / "_Aslains_Installer_Options.inf"
    return None


def _detect_version_from_aslain_logs(wows_dir: Path | None) -> str:
    if wows_dir is None:
        return ""
    candidates = [
        wows_dir / "Aslain_Modpack" / "_Aslains_Installer_CompList.log",
        wows_dir / "Aslain_Modpack" / "_Aslains_Installer.log",
    ]
    pattern = re.compile(r"(v\.\d+(?:\.\d+)*(?:_\d+| #\d+)?)")
    for log_file in candidates:
        if not log_file.is_file():
            continue
        try:
            head = log_file.read_text(encoding="utf-8", errors="ignore")[:4096]
            match = pattern.search(head)
            if match:
                return match.group(1).replace(" #", "_")
        except OSError:
            continue
    return ""


def _detect_version_from_downloads(download_dir: Path) -> str:
    if not download_dir.is_dir():
        return ""
    best_ver = ""
    best_tuple: tuple[int, ...] = ()
    for exe_file in download_dir.glob("Aslains_WoWs_Modpack_Installer_v*.exe"):
        ver = extract_version_from_filename(exe_file.name)
        ver_tuple = parse_version_tuple(ver)
        if ver_tuple > best_tuple:
            best_tuple = ver_tuple
            best_ver = ver
    return best_ver


def detect_installed_version(
    state: AppState, wows_dir: Path | None, download_dir: Path
) -> str:
    """Best-effort detection of currently installed Aslain version."""
    if state.installed_version:
        return state.installed_version
    from_logs = _detect_version_from_aslain_logs(wows_dir)
    if from_logs:
        return from_logs
    return _detect_version_from_downloads(download_dir)


def is_wows_running() -> bool:
    """Returns True if any World of Warships client process is currently running."""
    if sys.platform != "win32":
        return False
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        result = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            timeout=5,
            creationflags=creation_flags,
            check=False,
        )
        raw_out = result.stdout or b""
        output_lower = raw_out.decode("utf-8", errors="ignore").lower()
        return any(proc in output_lower for proc in WOWS_PROCESS_NAMES)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("Process check failed: %s", exc)
        return False


def cleanup_old_installers(download_dir: Path, current_filename: str) -> list[str]:
    """Removes older downloaded Aslain installers from download_dir."""
    removed: list[str] = []
    if not download_dir.is_dir():
        return removed
    pattern = str(download_dir / "Aslains_WoWs_Modpack_Installer_v*.exe")
    for file_path in glob.glob(pattern):
        path_obj = Path(file_path)
        if path_obj.name != current_filename:
            try:
                path_obj.unlink()
                removed.append(path_obj.name)
                logger.info("Removed old installer: %s", path_obj.name)
            except OSError as exc:
                logger.warning("Could not remove %s: %s", path_obj.name, exc)
    return removed


def download_installer(
    url: str,
    destination: Path,
    progress_cb: Callable[[int, int, float], None] | None = None,
    cancel_event: threading.Event | None = None,
    timeout: int = 30,
) -> Path:
    """Downloads an installer atomically using a .part temporary file."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    part_path = destination.with_name(destination.name + ".part")

    response = requests.get(url, stream=True, headers=HEADERS, timeout=timeout)
    response.raise_for_status()

    total_size = int(response.headers.get("content-length", 0))
    downloaded = 0
    started = time.monotonic()
    last_report = 0.0

    try:
        with open(part_path, "wb") as handle:
            for chunk in response.iter_content(chunk_size=65536):
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Download cancelled by user.")
                if not chunk:
                    continue
                handle.write(chunk)
                downloaded += len(chunk)
                now = time.monotonic()
                if progress_cb is not None and (now - last_report >= 0.1 or downloaded == total_size):
                    elapsed = max(now - started, 0.001)
                    speed_bps = downloaded / elapsed
                    progress_cb(downloaded, total_size, speed_bps)
                    last_report = now

        if progress_cb is not None:
            elapsed = max(time.monotonic() - started, 0.001)
            progress_cb(downloaded, total_size, downloaded / elapsed)

        os.replace(part_path, destination)
        return destination
    except BaseException:
        if part_path.exists():
            try:
                part_path.unlink()
            except OSError:
                pass
        raise


def build_installer_args(
    installer_path: Path,
    mode: str,
    inf_path: Path | None,
    wows_dir: Path | None = None,
) -> list[str]:
    """
    Constructs Inno Setup command-line arguments cleanly.

    Note: Do not embed extra quotes inside /LOADINF= or /DIR= list elements,
    because subprocess.list2cmdline already quotes arguments containing spaces.
    """
    if mode.upper() == "A":
        args = [str(installer_path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    else:
        args = [str(installer_path)]

    if inf_path is not None and inf_path.is_file():
        args.append(f"/LOADINF={inf_path}")
    elif wows_dir is not None and wows_dir.is_dir():
        args.append(f"/DIR={wows_dir}")

    return args


def _run_elevated_windows(exe_path: Path, params: list[str]) -> tuple[bool, str]:
    """Launches installer via UAC elevation (ShellExecuteExW runas) and waits for completion."""
    if sys.platform != "win32":
        return False, "Elevation is only supported on Windows."

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_uint32),
            ("fMask", ctypes.c_uint32),
            ("hwnd", ctypes.c_void_p),
            ("lpVerb", ctypes.c_wchar_p),
            ("lpFile", ctypes.c_wchar_p),
            ("lpParameters", ctypes.c_wchar_p),
            ("lpDirectory", ctypes.c_wchar_p),
            ("nShow", ctypes.c_int),
            ("hInstApp", ctypes.c_void_p),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", ctypes.c_wchar_p),
            ("hkeyClass", ctypes.c_void_p),
            ("dwHotKey", ctypes.c_uint32),
            ("hIconOrMonitor", ctypes.c_void_p),
            ("hProcess", ctypes.c_void_p),
        ]

    SEE_MASK_NOCLOSEPROCESS = 0x00000040
    SW_SHOWNORMAL = 1
    INFINITE = 0xFFFFFFFF

    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS
    sei.hwnd = None
    sei.lpVerb = "runas"
    sei.lpFile = str(exe_path)
    sei.lpParameters = subprocess.list2cmdline(params)
    sei.lpDirectory = str(exe_path.parent)
    sei.nShow = SW_SHOWNORMAL

    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32

    if not shell32.ShellExecuteExW(ctypes.byref(sei)):
        err_code = ctypes.GetLastError()
        return False, f"UAC jóváhagyás megszakítva vagy sikertelen (hibakód: {err_code})."

    exit_code = ctypes.c_uint32(0)
    if sei.hProcess:
        kernel32.WaitForSingleObject(sei.hProcess, INFINITE)
        kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(exit_code))
        kernel32.CloseHandle(sei.hProcess)

    if exit_code.value == 0:
        return True, "Telepítés sikeresen befejezve (rendszergazdai módban)."
    return False, f"A telepítő hibakóddal lépett ki: {exit_code.value}"


def run_installer(
    installer_path: Path,
    mode: str,
    inf_path: Path | None,
    wows_dir: Path | None = None,
) -> tuple[bool, str]:
    """Executes the Inno Setup installer and returns (success, status_message)."""
    args = build_installer_args(installer_path, mode, inf_path, wows_dir)
    logger.info("Running installer: %s", subprocess.list2cmdline(args))
    try:
        result = subprocess.run(args, check=False)
        if result.returncode == 0:
            return True, "A telepítés sikeresen befejezve!"
        return (
            False,
            f"A telepítő hibával lépett ki (kód: {result.returncode}). "
            "Ellenőrizd, hogy a World of Warships be van-e zárva.",
        )
    except OSError as exc:
        if getattr(exc, "winerror", None) == 740:
            logger.info("Installer requires elevation (WinError 740), requesting UAC...")
            return _run_elevated_windows(installer_path, args[1:])
        logger.exception("Failed to run installer")
        return False, f"Nem sikerült elindítani a telepítőt: {exc}"
