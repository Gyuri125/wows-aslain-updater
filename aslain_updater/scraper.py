"""Release discovery via GitHub Actions feed and direct Aslain forum scraping."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import logging
import re
import time
from typing import Any

from bs4 import BeautifulSoup
import requests

from .config import AppConfig

logger = logging.getLogger("aslain_updater.scraper")

FORUM_URL = (
    "https://aslain.com/index.php?/topic/"
    "2020-download-%E2%98%85-world-of-warships-%E2%98%85-modpack/"
)
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    )
}

_VERSION_REGEX = re.compile(r"(v\.\d+(?:\.\d+)*(?:_\d+)?)")
_CHANGELOG_HEADER_REGEX = re.compile(
    r"^(v\.\d+(?:\.\d+)*\s*#\d+)(?:\s*\(([^)]+)\))?\s*:?\s*$",
    re.IGNORECASE,
)


@dataclass
class ReleaseInfo:
    """Normalized metadata for the latest Aslain Modpack release."""

    version: str
    display_version: str
    release_date: str
    filename: str
    download_url: str
    changelog: list[str] = field(default_factory=list)
    forum_url: str = FORUM_URL
    checked_at: str = ""
    detected_at: str = ""
    source: str = "forum"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(
        cls, raw: dict[str, Any], source: str = "github_feed"
    ) -> ReleaseInfo:
        version = str(raw.get("version", "") or "")
        display_version = str(
            raw.get("display_version", "") or format_display_version(version)
        )
        changelog_raw = raw.get("changelog") or []
        changelog = [str(item) for item in changelog_raw if str(item).strip()]
        return cls(
            version=version,
            display_version=display_version,
            release_date=str(raw.get("release_date", "") or ""),
            filename=str(raw.get("filename", "") or ""),
            download_url=str(raw.get("download_url", "") or ""),
            changelog=changelog,
            forum_url=str(raw.get("forum_url", FORUM_URL) or FORUM_URL),
            checked_at=str(raw.get("checked_at", "") or ""),
            detected_at=str(raw.get("detected_at", "") or ""),
            source=source,
        )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def extract_version_from_filename(filename: str) -> str:
    """Extracts canonical version string like 'v.15.11.0_03' from an installer filename."""
    match = _VERSION_REGEX.search(filename)
    if match:
        return match.group(1)
    return Path_stem(filename)


def Path_stem(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if "." in base:
        return base.rsplit(".", 1)[0]
    return base


def format_display_version(version: str) -> str:
    """Converts 'v.15.11.0_03' to 'v.15.11.0 #03' for readable display."""
    if not version:
        return ""
    if "_" in version:
        base, patch = version.rsplit("_", 1)
        return f"{base} #{patch}"
    return version


def parse_version_tuple(version_str: str) -> tuple[int, ...]:
    """Converts version strings like 'v.15.11.0_03' or 'v.15.11.0 #03' to numeric tuples."""
    if not version_str:
        return ()
    cleaned = extract_version_from_filename(version_str) if ".exe" in version_str.lower() else version_str
    parts = re.findall(r"\d+", cleaned)
    return tuple(int(p) for p in parts)


def is_newer_version(latest: str, current: str) -> bool:
    """Returns True if latest represents a strictly newer version than current."""
    if not latest:
        return False
    if not current:
        return True
    latest_tuple = parse_version_tuple(latest)
    current_tuple = parse_version_tuple(current)
    if latest_tuple and current_tuple:
        return latest_tuple > current_tuple
    return latest != current


def _extract_changelog_for_version(
    lines: list[str], display_version: str
) -> tuple[str, list[str]]:
    """Finds the release date and changelog bullets matching display_version."""
    target_norm = re.sub(r"\s+", " ", display_version.strip().lower())
    release_date = ""
    bullets: list[str] = []
    capturing = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        header_match = _CHANGELOG_HEADER_REGEX.match(line)
        if header_match:
            header_ver = re.sub(r"\s+", " ", header_match.group(1).strip().lower())
            if not capturing:
                if header_ver == target_norm or target_norm in header_ver:
                    capturing = True
                    release_date = (header_match.group(2) or "").strip()
                continue
            else:
                break

        if capturing:
            if line.startswith(("-", "*", "•")):
                bullets.append(line.lstrip("-*• ").strip())
            elif bullets:
                # Continuation or non-bullet note inside the section
                bullets.append(line)
            if len(bullets) >= 25:
                break

    # Fallback: if exact header didn't match, capture first version header block
    if not capturing:
        for raw_line in lines:
            line = raw_line.strip()
            header_match = _CHANGELOG_HEADER_REGEX.match(line)
            if header_match:
                if not capturing:
                    capturing = True
                    release_date = (header_match.group(2) or "").strip()
                    continue
                else:
                    break
            if capturing and line.startswith(("-", "*", "•")):
                bullets.append(line.lstrip("-*• ").strip())
                if len(bullets) >= 25:
                    break

    return release_date, bullets


def parse_forum_html(html: str) -> ReleaseInfo | None:
    """Parses Aslain forum thread HTML into a ReleaseInfo object."""
    soup = BeautifulSoup(html, "html.parser")

    download_url: str | None = None
    fallback_url: str | None = None
    for a in soup.find_all("a", href=True):
        href = str(a["href"]).strip()
        lower = href.lower()
        if "filez.aslain.com/aslains_wows_modpack_installer" in lower and lower.endswith(".exe"):
            download_url = href
            break
        if (
            fallback_url is None
            and "aslains_wows_modpack_installer" in lower
            and lower.endswith(".exe")
        ):
            fallback_url = href

    final_url = download_url or fallback_url
    if not final_url:
        return None

    filename = final_url.rstrip("/").split("/")[-1]
    version = extract_version_from_filename(filename)
    display_version = format_display_version(version)

    lines = soup.get_text("\n", strip=True).splitlines()
    release_date, changelog = _extract_changelog_for_version(lines, display_version)
    now_iso = utc_now_iso()

    return ReleaseInfo(
        version=version,
        display_version=display_version,
        release_date=release_date,
        filename=filename,
        download_url=final_url,
        changelog=changelog,
        forum_url=FORUM_URL,
        checked_at=now_iso,
        detected_at=now_iso,
        source="forum",
    )


def scrape_aslain_forum(timeout: int = 20) -> ReleaseInfo | None:
    """Scrapes the official Aslain forum thread for the latest release metadata."""
    logger.info("Checking Aslain forum directly...")
    try:
        response = requests.get(FORUM_URL, headers=HEADERS, timeout=timeout)
        response.raise_for_status()
        info = parse_forum_html(response.text)
        if info:
            logger.info("Forum check found %s (%s)", info.version, info.filename)
        else:
            logger.warning("Forum loaded, but no installer download link was found.")
        return info
    except requests.RequestException as exc:
        logger.warning("Forum request failed: %s", exc)
        return None


def fetch_github_feed(feed_url: str, timeout: int = 10) -> ReleaseInfo | None:
    """Fetches pre-scraped release metadata from the GitHub Actions JSON feed."""
    if not feed_url.strip():
        return None
    sep = "&" if "?" in feed_url else "?"
    busted_url = f"{feed_url.strip()}{sep}t={int(time.time())}"
    logger.info("Checking GitHub Actions feed: %s", feed_url)
    try:
        response = requests.get(
            busted_url,
            headers={**HEADERS, "Cache-Control": "no-cache", "Pragma": "no-cache"},
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or not payload.get("download_url"):
            logger.warning("GitHub feed JSON missing download_url.")
            return None
        info = ReleaseInfo.from_dict(payload, source="github_feed")
        logger.info("GitHub feed returned %s (%s)", info.version, info.filename)
        return info
    except (requests.RequestException, ValueError) as exc:
        logger.warning("GitHub feed unavailable (%s), will fall back to forum.", exc)
        return None


def fetch_latest_release(
    config: AppConfig, force_forum: bool = False
) -> ReleaseInfo | None:
    """Fetches latest release via GitHub feed first, falling back to forum scrape."""
    if config.use_github_feed and not force_forum:
        feed_info = fetch_github_feed(config.github_feed_url)
        if feed_info and feed_info.download_url:
            return feed_info
    return scrape_aslain_forum()
