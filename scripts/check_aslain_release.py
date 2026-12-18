"""Checks the Aslain forum and updates latest.json when a new release is detected."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

# Ensure repo root is importable when executed as `python scripts/check_aslain_release.py`
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from aslain_updater.scraper import ReleaseInfo, scrape_aslain_forum, utc_now_iso


def load_existing_feed(feed_path: Path) -> dict[str, Any]:
    if not feed_path.is_file():
        return {}
    try:
        data = json.loads(feed_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def has_release_changed(existing: dict[str, Any], latest: ReleaseInfo) -> bool:
    """Returns True if version, download_url, or changelog differs from existing feed."""
    if not existing:
        return True
    return (
        existing.get("version") != latest.version
        or existing.get("download_url") != latest.download_url
        or (existing.get("changelog") or []) != (latest.changelog or [])
    )


def build_feed_payload(existing: dict[str, Any], latest: ReleaseInfo) -> dict[str, Any]:
    now_iso = utc_now_iso()
    same_version = existing.get("version") == latest.version and existing.get("detected_at")
    detected_at = str(existing["detected_at"]) if same_version else now_iso

    return {
        "version": latest.version,
        "display_version": latest.display_version,
        "release_date": latest.release_date,
        "filename": latest.filename,
        "download_url": latest.download_url,
        "changelog": latest.changelog,
        "forum_url": latest.forum_url,
        "detected_at": detected_at,
        "checked_at": now_iso,
    }


def write_github_output(changed: bool, version: str) -> None:
    output_file = os.environ.get("GITHUB_OUTPUT")
    if not output_file:
        return
    with open(output_file, "a", encoding="utf-8") as handle:
        handle.write(f"changed={'true' if changed else 'false'}\n")
        handle.write(f"version={version}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Aslain WoWs Modpack release and update latest.json.")
    parser.add_argument(
        "--output",
        default=str(REPO_ROOT / "latest.json"),
        help="Path to latest.json (defaults to repo root).",
    )
    parser.add_argument(
        "--force-write",
        action="store_true",
        help="Write latest.json even if release metadata has not changed.",
    )
    args = parser.parse_args(argv)

    feed_path = Path(args.output)
    existing = load_existing_feed(feed_path)

    latest = scrape_aslain_forum()
    if latest is None:
        print("[!] Failed to scrape Aslain forum release info.", file=sys.stderr)
        return 1

    changed = has_release_changed(existing, latest)
    if changed or args.force_write or not feed_path.is_file():
        payload = build_feed_payload(existing, latest)
        feed_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"[+] Updated {feed_path.name}: {latest.version} (changed={changed})")
    else:
        print(f"[=] No change detected ({latest.version}).")

    write_github_output(changed=changed, version=latest.version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
