"""Unit tests for WoWs Aslain Auto-Updater v3."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from aslain_updater.config import AppConfig, AppState, load_config, load_state, save_config, save_state
from aslain_updater.scraper import (
    ReleaseInfo,
    extract_version_from_filename,
    is_newer_version,
    parse_forum_html,
    parse_version_tuple,
)
from aslain_updater.wows import build_installer_args
from scripts.check_aslain_release import build_feed_payload, has_release_changed


SAMPLE_FORUM_HTML = """
<html>
  <head><title>Download ★ World of Warships ★ Modpack - Aslain.com</title></head>
  <body>
    <div>
      <a href="https://repo.aslain.com/wows_modmanager/Aslain_WoWs_Mod_Manager_Setup.exe">Mod Manager</a>
      <a href="https://filez.aslain.com/Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe">Download Installer</a>
    </div>
    <div>
      <p>Changelog</p>
      <p>v.15.11.0 #03 (17-12-2026):</p>
      <p>- Updated Achievement Tracker</p>
      <p>- Updated Minimap by TTaro</p>
      <p>- Fixed the uninstaller</p>
      <p>v.15.11.0 #02 (05-12-2026):</p>
      <p>- Older change that should not be included</p>
    </div>
  </body>
</html>
"""


class VersionComparisonTests(unittest.TestCase):
    def test_extract_and_parse_versions(self) -> None:
        self.assertEqual(
            extract_version_from_filename("Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe"),
            "v.15.11.0_03",
        )
        self.assertEqual(parse_version_tuple("v.15.11.0_03"), (15, 11, 0, 3))
        self.assertEqual(parse_version_tuple("v.15.11.0 #03"), (15, 11, 0, 3))

    def test_is_newer_version_numeric(self) -> None:
        self.assertTrue(is_newer_version("v.15.11.0_03", "v.15.7.0_11"))
        self.assertTrue(is_newer_version("v.15.11.0_03", "v.15.11.0_02"))
        self.assertTrue(is_newer_version("v.15.11.0_03", ""))
        self.assertFalse(is_newer_version("v.15.11.0_03", "v.15.11.0_03"))
        self.assertFalse(is_newer_version("v.15.7.0_11", "v.15.11.0_03"))


class ForumScraperTests(unittest.TestCase):
    def test_parse_forum_html_extracts_url_version_date_and_changelog(self) -> None:
        info = parse_forum_html(SAMPLE_FORUM_HTML)
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(
            info.download_url,
            "https://filez.aslain.com/Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe",
        )
        self.assertEqual(info.filename, "Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe")
        self.assertEqual(info.version, "v.15.11.0_03")
        self.assertEqual(info.display_version, "v.15.11.0 #03")
        self.assertEqual(info.release_date, "17-12-2026")
        self.assertEqual(
            info.changelog,
            [
                "Updated Achievement Tracker",
                "Updated Minimap by TTaro",
                "Fixed the uninstaller",
            ],
        )


class ConfigAndStateTests(unittest.TestCase):
    def test_config_and_state_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            cfg = AppConfig(
                wows_dir=r"D:\Games\World_of_Warships",
                inf_file_path=r"D:\Games\World_of_Warships\Aslain_Modpack\_Aslains_Installer_Options.inf",
                check_interval_minutes=30,
                auto_update=False,
                popup_countdown_seconds=15,
            )
            save_config(cfg, data_dir)
            loaded_cfg = load_config(data_dir)
            self.assertEqual(loaded_cfg, cfg)

            state = AppState(
                installed_version="v.15.11.0_02",
                last_seen_version="v.15.11.0_03",
                skipped_version="v.15.11.0_01",
            )
            save_state(state, data_dir)
            loaded_state = load_state(data_dir)
            self.assertEqual(loaded_state, state)


class InstallerArgsTests(unittest.TestCase):
    def test_build_installer_args_silent_and_manual_with_inf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            installer = tmp_path / "Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe"
            space_dir = tmp_path / "Program Files (x86)" / "World of Warships"
            space_dir.mkdir(parents=True)
            inf_file = space_dir / "_Aslains_Installer_Options.inf"
            inf_file.write_text("[Setup]\nDir=Test\n", encoding="utf-8")

            silent_args = build_installer_args(installer, "A", inf_file, space_dir)
            self.assertEqual(
                silent_args,
                [
                    str(installer),
                    "/VERYSILENT",
                    "/SUPPRESSMSGBOXES",
                    "/NORESTART",
                    f"/LOADINF={inf_file}",
                ],
            )
            # Ensure no stray embedded quotes inside /LOADINF= argument
            self.assertFalse(any('"' in arg for arg in silent_args))

            manual_args = build_installer_args(installer, "M", inf_file, space_dir)
            self.assertEqual(manual_args, [str(installer), f"/LOADINF={inf_file}"])

    def test_build_installer_args_dir_fallback_without_inf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            installer = tmp_path / "setup.exe"
            wows_dir = tmp_path / "World_of_Warships"
            wows_dir.mkdir()
            args = build_installer_args(installer, "A", None, wows_dir)
            self.assertIn(f"/DIR={wows_dir}", args)


class FeedCheckScriptTests(unittest.TestCase):
    def test_has_release_changed_and_detected_at_preservation(self) -> None:
        rel = ReleaseInfo(
            version="v.15.11.0_03",
            display_version="v.15.11.0 #03",
            release_date="17-12-2026",
            filename="Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe",
            download_url="https://filez.aslain.com/Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe",
            changelog=["Updated Achievement Tracker"],
        )
        self.assertTrue(has_release_changed({}, rel))

        existing_same = {
            "version": "v.15.11.0_03",
            "download_url": rel.download_url,
            "changelog": ["Updated Achievement Tracker"],
            "detected_at": "2026-12-17T10:00:00+00:00",
        }
        self.assertFalse(has_release_changed(existing_same, rel))
        payload = build_feed_payload(existing_same, rel)
        self.assertEqual(payload["detected_at"], "2026-12-17T10:00:00+00:00")

        existing_old = {
            "version": "v.15.11.0_02",
            "download_url": "https://filez.aslain.com/Aslains_WoWs_Modpack_Installer_v.15.11.0_02.exe",
            "changelog": ["Old item"],
            "detected_at": "2026-12-05T10:00:00+00:00",
        }
        self.assertTrue(has_release_changed(existing_old, rel))
        payload_new = build_feed_payload(existing_old, rel)
        self.assertNotEqual(payload_new["detected_at"], "2026-12-05T10:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
