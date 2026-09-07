# World of Warships - Aslain Modpack Auto-Updater

![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)
![Platform](https://img.shields.io/badge/platform-windows-0078D6.svg)
![Status](https://img.shields.io/badge/status-active-success.svg)

A polished, zero-configuration Python automation utility that detects, downloads, and intelligently installs the latest version of the Aslain Modpack for *World of Warships*.

Eliminates the tedious manual process of finding download links through forum threads, dealing with slow file hosts, and stepping through repetitive 20+ screen installer wizards after every major game patch.

---

## Key Features

* **Dynamic Game Directory Resolution:** Automatically detects the *World of Warships* installation path via the Windows Registry (supporting both Wargaming Game Center and Steam editions) with fallback to standard directory locations.
* **State-Aware Execution Logic:** Inspects the environment to dynamically decide the safest installation flow:
  * **Configured Installs:** Automatically defaults to silent background updating if existing settings (`_Aslains_Installer_Options.inf`) are detected.
  * **Fresh Installs:** Automatically defaults to the full interactive GUI wizard so first-time users can pick their desired mods.
* **Non-Blocking Mode Selector:** 10-second interactive CLI countdown powered by low-level Windows console I/O (`msvcrt`). Automatically executes the optimal default if unattended, or accepts instant keyboard overrides.
* **Automated Forum Scraping:** Parses the official Aslain forum thread via `BeautifulSoup4` to directly extract the latest executable mirror link.
* **Deduplication & Local Cache:** Verifies existing downloads in the local `Downloads` folder to prevent redundant bandwidth consumption.
* **Automated Housekeeping:** Discovers and purges obsolete installer versions matching the version pattern to preserve storage space.

---

## Operating Modes & Controls

During startup, the utility checks your local environment, displays the detected installation status, and presents a 10-second countdown with three distinct choices:

| Key | Mode | When to Use | Execution Behavior |
| :---: | :--- | :--- | :--- |
| **`[A]`** | **Auto Silent Mode** | Routine updates for existing users | Runs `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART` in the background with `/LOADINF` loading your saved mod settings. Zero clicks required. |
| **`[M]`** | **Manual GUI Mode** | First-time setup or modifying mod list | Launches the full Inno Setup graphical wizard, allowing you to manually browse, check, or uncheck individual mods. |
| **`[Q]`** | **Cancel / Abort** | Immediate exit | Safely terminates the script without launching any installer or altering files. |

> **Smart Default Fallback:**
> * If `_Aslains_Installer_Options.inf` is present -> Defaults to **`[A]` Auto**.
> * If no configuration file is found -> Defaults to **`[M]` Manual** to prevent installing an unconfigured modpack.
> * Pressing **Enter** immediately confirms the selected default without waiting for the timer.

---

## Installation & Setup

### Option 1: Running from Source

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/Gyuri125/wows-aslain-updater.git](https://github.com/Gyuri125/wows-aslain-updater.git)
   cd wows-aslain-updater
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Launch the updater:**
   ```bash
   python main.py
   ```

---

### Option 2: Build Standalone Executable (.exe)

You can compile the script into a single, portable `.exe` binary that bundles the Python runtime and all dependencies:

1. **Install PyInstaller:**
   ```bash
   pip install pyinstaller
   ```

2. **Compile the binary:**
   ```bash
   pyinstaller --onefile --name="WoWs_Aslain_Updater" main.py
   ```

3. **Locate the binary:**
   The standalone binary will be generated inside the `dist/` directory:
   ```text
   dist/WoWs_Aslain_Updater.exe
   ```
   This executable is fully self-contained and runs on target Windows machines without Python installed.

---

## Tech Stack

* **Core Runtime:** Python 3.10+
* **System Integration:** Windows Registry (`winreg`), Subprocess API, `pathlib`
* **Console I/O:** `msvcrt` (Non-blocking keyboard event capture)
* **Web Scraping & HTTP:** `requests`, `beautifulsoup4`
* **Progress Visualization:** `tqdm`
* **Packaging:** `pyinstaller`

---

## Project Structure

```text
wows-aslain-updater/
├── .gitignore              # Ignores build artifacts, executables, and venv
├── main.py                 # Active production code with registry scanning
├── README.md               # Project documentation
└── requirements.txt        # Pinned Python package dependencies
```

---

## Disclaimer

This is an independent, open-source utility created for personal convenience. It is not officially affiliated with, endorsed by, or partnered with Wargaming.net or the Aslain Modpack development team.