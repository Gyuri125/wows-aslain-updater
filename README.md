# World of Warships - Aslain Modpack Auto-Updater

A polished, one-click Python automation utility that detects, downloads, and intelligently installs the latest version of the Aslain Modpack for *World of Warships*.

Eliminates the tedious manual process of downloading 200MB+ binaries through ad-laden forums and manually configuring the installer after every major game patch.

## Features

- **Dynamic Game Directory Resolution:** Queries the Windows Registry for *World of Warships* installations (supporting both Wargaming Game Center and Steam paths). Zero manual configuration needed.
- **State-Aware Defaults:**
  - If previous Aslain configuration (`_Aslains_Installer_Options.inf`) exists, it defaults to **Silent Autonomous Update**.
  - If no configuration is found (first-time install), it defaults to **Manual Interactive GUI** mode so mod selections can be configured manually.
- **Non-Blocking Mode Selector:** 10-second interactive CLI timer powered by Windows low-level console I/O (`msvcrt`). Runs automatically if unattended or lets the user toggle between silent/manual mode.
- **Automated Web Scraping:** Parses the official Aslain forums via `BeautifulSoup4` to resolve the latest direct binary CDN link.
- **Deduplication & Housekeeping:** Skips redundant downloads if the latest build is already cached; automatically purges obsolete installer binaries to preserve disk space.

## Installation & Setup

### Running from Source

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/FELHASZNALONEVED/wows-aslain-updater.git](https://github.com/FELHASZNALONEVED/wows-aslain-updater.git)
   cd wows-aslain-updater