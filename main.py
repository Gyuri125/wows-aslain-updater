"""Unified entrypoint for World of Warships Aslain Modpack Auto-Updater v3."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
import time

from tqdm import tqdm

from aslain_updater import APP_NAME, APP_VERSION
from aslain_updater.autostart import (
    SingleInstanceLock,
    disable_startup,
    enable_startup,
    install_scheduled_task,
    remove_scheduled_task,
)
from aslain_updater.config import (
    get_data_dir,
    load_config,
    load_state,
    save_state,
    setup_logging,
)
from aslain_updater.gui import (
    run_config_editor,
    run_main_dashboard,
    run_update_popup,
)
from aslain_updater.scraper import fetch_latest_release, is_newer_version, utc_now_iso
from aslain_updater.tray import run_tray_monitor
from aslain_updater.wows import (
    cleanup_old_installers,
    detect_installed_version,
    download_installer,
    find_wows_directory,
    is_wows_running,
    locate_aslain_inf_file,
    run_installer,
)

if sys.platform == "win32":
    import msvcrt
else:
    msvcrt = None


def _safe_print(msg: str) -> None:
    if sys.stdout is not None:
        print(msg)


def _prompt_countdown_cli(default_mode: str, timeout: int = 10) -> str:
    if not msvcrt:
        return default_mode

    _safe_print("\nSelect installation mode:")
    _safe_print("  [A] Auto Silent Install (using saved .inf config or defaults)")
    _safe_print("  [M] Manual Interactive GUI Setup (for changing mods)")
    _safe_print("  [Q] Cancel")
    _safe_print(f"\nDefaulting to [{default_mode}] in {timeout} seconds...")

    start = time.time()
    while time.time() - start < timeout:
        remaining = int(timeout - (time.time() - start))
        sys.stdout.write(f"\rTime remaining: {remaining:2d}s | Choice [{default_mode}]: ")
        sys.stdout.flush()

        if msvcrt.kbhit():
            key = msvcrt.getch().decode("utf-8", errors="ignore").strip().upper()
            _safe_print("")
            if key in ("A", "M", "Q"):
                return key
            if key in ("\r", ""):
                return default_mode
        time.sleep(0.1)

    _safe_print("")
    return default_mode


def _run_cli_mode(data_dir: Path, logger: logging.Logger) -> int:
    _safe_print("=" * 60)
    _safe_print(f"  {APP_NAME} (v{APP_VERSION}) [CLI]")
    _safe_print("=" * 60)

    cfg = load_config(data_dir)
    state = load_state(data_dir)

    _safe_print("[*] Detecting World of Warships installation...")
    wows_dir = find_wows_directory(cfg.wows_dir)
    if wows_dir:
        _safe_print(f"[+] Found World of Warships directory:\n    {wows_dir}")
    else:
        _safe_print("[!] Could not automatically locate World of Warships.")

    inf_path = locate_aslain_inf_file(wows_dir, cfg.inf_file_path)
    if inf_path:
        _safe_print(f"[+] Found Aslain config:\n    {inf_path}")
        default_mode = "A"
    else:
        _safe_print("[i] No _Aslains_Installer_Options.inf detected. Defaulting to Manual GUI.")
        default_mode = "M"

    release = fetch_latest_release(cfg)
    if not release:
        _safe_print("[!] Could not retrieve latest release info.")
        return 1

    _safe_print(f"[+] Latest release: {release.display_version} ({release.filename})")
    download_dir = cfg.resolved_download_dir()
    target_path = download_dir / release.filename

    if cfg.cleanup_old_installers:
        cleanup_old_installers(download_dir, release.filename)

    if target_path.is_file():
        _safe_print(f"[OK] Installer already cached: {release.filename}")
    else:
        _safe_print(f"[*] Downloading: {release.filename}")
        pbar: tqdm | None = None

        def on_progress(done: int, total: int, _speed: float) -> None:
            nonlocal pbar
            if pbar is None:
                pbar = tqdm(
                    desc=release.filename,
                    total=total if total > 0 else None,
                    unit="iB",
                    unit_scale=True,
                    unit_divisor=1024,
                )
            pbar.n = done
            pbar.refresh()

        try:
            download_installer(release.download_url, target_path, progress_cb=on_progress)
        finally:
            if pbar is not None:
                pbar.close()

    selected = _prompt_countdown_cli(default_mode, timeout=10)
    if selected == "Q":
        _safe_print("[*] Cancelled by user.")
        return 0

    ok, msg = run_installer(target_path, selected, inf_path, wows_dir)
    _safe_print(f"[{'+' if ok else '!'}] {msg}")
    logger.info("CLI install finished (ok=%s): %s", ok, msg)

    if ok:
        state.installed_version = release.version
        state.last_seen_version = release.version
        state.last_checked_at = utc_now_iso()
        state.last_installer_path = str(target_path)
        save_state(state, data_dir)

    return 0 if ok else 1


def _run_one_shot_check(data_dir: Path, force: bool, logger: logging.Logger) -> int:
    cfg = load_config(data_dir)
    state = load_state(data_dir)

    release = fetch_latest_release(cfg)
    if release is None:
        logger.warning("One-shot check failed to fetch latest release.")
        return 1

    state.last_checked_at = utc_now_iso()
    state.last_seen_version = release.version
    save_state(state, data_dir)

    wows_dir = find_wows_directory(cfg.wows_dir)
    installed = detect_installed_version(state, wows_dir, cfg.resolved_download_dir())
    newer = is_newer_version(release.version, installed)

    if not force:
        if not newer:
            logger.info("Up-to-date (%s).", release.version)
            return 0
        if release.version == state.skipped_version:
            logger.info("Version %s is marked skipped.", release.version)
            return 0
        if cfg.skip_if_game_running and is_wows_running():
            logger.info("WoWs is running; deferring update popup for %s.", release.version)
            return 0

    run_update_popup(release, data_dir)
    return 0


def _run_headless_auto(
    data_dir: Path, force: bool, ignore_running: bool, logger: logging.Logger
) -> int:
    cfg = load_config(data_dir)
    state = load_state(data_dir)

    if not ignore_running and cfg.skip_if_game_running and is_wows_running():
        logger.info("WoWs is running; skipping headless auto-update.")
        return 0

    release = fetch_latest_release(cfg)
    if release is None:
        logger.error("Headless auto-update failed to retrieve release info.")
        return 1

    wows_dir = find_wows_directory(cfg.wows_dir)
    installed = detect_installed_version(state, wows_dir, cfg.resolved_download_dir())
    if not force and not is_newer_version(release.version, installed):
        logger.info("Already up to date (%s).", installed or release.version)
        return 0

    inf_path = locate_aslain_inf_file(wows_dir, cfg.inf_file_path)
    download_dir = cfg.resolved_download_dir()
    target_path = download_dir / release.filename

    if cfg.cleanup_old_installers:
        cleanup_old_installers(download_dir, release.filename)

    if not target_path.is_file():
        download_installer(release.download_url, target_path)

    ok, msg = run_installer(target_path, "A", inf_path, wows_dir)
    logger.info("Headless auto-update result (ok=%s): %s", ok, msg)
    if ok:
        state.installed_version = release.version
        state.last_seen_version = release.version
        state.last_checked_at = utc_now_iso()
        state.last_installer_path = str(target_path)
        save_state(state, data_dir)
        return 0
    return 1


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="WoWs_Aslain_Updater",
        description=f"{APP_NAME} v{APP_VERSION}",
    )
    parser.add_argument("--version", action="store_true", help="Print application version and exit.")
    parser.add_argument("--data-dir", help="Custom directory for config.json, state.json, and logs.")
    parser.add_argument("--tray", action="store_true", help="Run background system tray monitor.")
    parser.add_argument("--check", action="store_true", help="Check once and show update popup if newer.")
    parser.add_argument("--force", action="store_true", help="Force popup or install even if up-to-date.")
    parser.add_argument("--auto", action="store_true", help="Headless automatic silent download & install.")
    parser.add_argument("--ignore-running", action="store_true", help="Ignore running WoWs check in --auto mode.")
    parser.add_argument("--config", action="store_true", help="Open configuration editor directly.")
    parser.add_argument("--cli", action="store_true", help="Run classic interactive terminal mode.")
    parser.add_argument("--install-startup", action="store_true", help="Enable Windows Startup (--tray).")
    parser.add_argument("--uninstall-startup", action="store_true", help="Disable Windows Startup.")
    parser.add_argument("--install-task", action="store_true", help="Create Windows Task Scheduler periodic check.")
    parser.add_argument("--uninstall-task", action="store_true", help="Remove Windows Task Scheduler job.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.version:
        _safe_print(f"{APP_NAME} {APP_VERSION}")
        return 0

    data_dir = get_data_dir(args.data_dir)
    logger = setup_logging(data_dir, verbose=args.verbose)

    if args.install_startup:
        ok, msg = enable_startup()
        _safe_print(msg)
        return 0 if ok else 1
    if args.uninstall_startup:
        ok, msg = disable_startup()
        _safe_print(msg)
        return 0 if ok else 1
    if args.install_task:
        cfg = load_config(data_dir)
        ok, msg = install_scheduled_task(cfg.check_interval_minutes)
        _safe_print(msg)
        return 0 if ok else 1
    if args.uninstall_task:
        ok, msg = remove_scheduled_task()
        _safe_print(msg)
        return 0 if ok else 1

    if args.tray:
        lock = SingleInstanceLock()
        if not lock.acquire():
            logger.info("Tray monitor is already running; exiting duplicate instance.")
            return 0
        try:
            run_tray_monitor(data_dir)
        finally:
            lock.release()
        return 0

    if args.check:
        return _run_one_shot_check(data_dir, force=args.force, logger=logger)

    if args.auto:
        return _run_headless_auto(
            data_dir,
            force=args.force,
            ignore_running=args.ignore_running,
            logger=logger,
        )

    if args.config:
        run_config_editor(data_dir)
        return 0

    if args.cli:
        return _run_cli_mode(data_dir, logger=logger)

    run_main_dashboard(data_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
