"""Configuration, state persistence, logging, and resource path helpers."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
from typing import Any

from . import REPO_SLUG

DEFAULT_GITHUB_FEED_URL = (
    f"https://raw.githubusercontent.com/{REPO_SLUG}/main/latest.json"
)
DATA_FOLDER_NAME = "WoWsAslainUpdater"


@dataclass
class AppConfig:
    """User configuration stored in config.json."""

    wows_dir: str = ""
    inf_file_path: str = ""
    download_dir: str = ""
    github_feed_url: str = DEFAULT_GITHUB_FEED_URL
    use_github_feed: bool = True
    check_interval_minutes: int = 60
    auto_update: bool = True
    popup_countdown_seconds: int = 20
    skip_if_game_running: bool = True
    cleanup_old_installers: bool = True
    start_minimized_to_tray: bool = False
    language: str = "hu"

    def resolved_download_dir(self) -> Path:
        if self.download_dir.strip():
            return Path(self.download_dir.strip())
        return Path.home() / "Downloads"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AppConfig:
        defaults = cls()
        return cls(
            wows_dir=str(raw.get("wows_dir", defaults.wows_dir) or ""),
            inf_file_path=str(raw.get("inf_file_path", defaults.inf_file_path) or ""),
            download_dir=str(raw.get("download_dir", defaults.download_dir) or ""),
            github_feed_url=str(
                raw.get("github_feed_url", defaults.github_feed_url)
                or defaults.github_feed_url
            ),
            use_github_feed=bool(raw.get("use_github_feed", defaults.use_github_feed)),
            check_interval_minutes=max(
                5, int(raw.get("check_interval_minutes", defaults.check_interval_minutes))
            ),
            auto_update=bool(raw.get("auto_update", defaults.auto_update)),
            popup_countdown_seconds=max(
                0,
                int(
                    raw.get(
                        "popup_countdown_seconds", defaults.popup_countdown_seconds
                    )
                ),
            ),
            skip_if_game_running=bool(
                raw.get("skip_if_game_running", defaults.skip_if_game_running)
            ),
            cleanup_old_installers=bool(
                raw.get("cleanup_old_installers", defaults.cleanup_old_installers)
            ),
            start_minimized_to_tray=bool(
                raw.get("start_minimized_to_tray", defaults.start_minimized_to_tray)
            ),
            language=str(raw.get("language", defaults.language) or defaults.language),
        )


@dataclass
class AppState:
    """Runtime tracking state stored in state.json."""

    installed_version: str = ""
    last_checked_at: str = ""
    last_seen_version: str = ""
    skipped_version: str = ""
    last_installer_path: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> AppState:
        defaults = cls()
        return cls(
            installed_version=str(
                raw.get("installed_version", defaults.installed_version) or ""
            ),
            last_checked_at=str(
                raw.get("last_checked_at", defaults.last_checked_at) or ""
            ),
            last_seen_version=str(
                raw.get("last_seen_version", defaults.last_seen_version) or ""
            ),
            skipped_version=str(
                raw.get("skipped_version", defaults.skipped_version) or ""
            ),
            last_installer_path=str(
                raw.get("last_installer_path", defaults.last_installer_path) or ""
            ),
        )


def get_app_base_dir() -> Path:
    """Returns directory containing the frozen executable or the project root."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_data_dir(custom_dir: str | Path | None = None) -> Path:
    """
    Resolves where config.json, state.json, and updater.log are stored.

    Supports portable mode if config.json already sits beside the executable/script.
    """
    if custom_dir:
        path = Path(custom_dir).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    portable_dir = get_app_base_dir()
    if (portable_dir / "config.json").is_file():
        return portable_dir

    appdata = Path(os.environ.get("APPDATA", str(Path.home())))
    data_dir = appdata / DATA_FOLDER_NAME
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def get_config_path(data_dir: Path) -> Path:
    return data_dir / "config.json"


def get_state_path(data_dir: Path) -> Path:
    return data_dir / "state.json"


def get_log_path(data_dir: Path) -> Path:
    return data_dir / "updater.log"


def load_config(data_dir: Path) -> AppConfig:
    path = get_config_path(data_dir)
    if not path.is_file():
        return AppConfig()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return AppConfig.from_dict(raw)
    except (OSError, ValueError, TypeError):
        pass
    return AppConfig()


def save_config(cfg: AppConfig, data_dir: Path) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = get_config_path(data_dir)
    path.write_text(
        json.dumps(cfg.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def load_state(data_dir: Path) -> AppState:
    path = get_state_path(data_dir)
    if not path.is_file():
        return AppState()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return AppState.from_dict(raw)
    except (OSError, ValueError, TypeError):
        pass
    return AppState()


def save_state(state: AppState, data_dir: Path) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = get_state_path(data_dir)
    path.write_text(
        json.dumps(state.to_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def setup_logging(data_dir: Path, verbose: bool = False) -> logging.Logger:
    """Configures rotating file logging (and console logging only when stdout exists)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("aslain_updater")
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        get_log_path(data_dir),
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if sys.stdout is not None:
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    return logger


def get_resource_path(relative_name: str) -> Path | None:
    """Finds bundled resources (PyInstaller _MEIPASS, exe dir, or repo root)."""
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / relative_name)
    candidates.append(get_app_base_dir() / relative_name)
    candidates.append(Path(__file__).resolve().parent.parent / relative_name)

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None
