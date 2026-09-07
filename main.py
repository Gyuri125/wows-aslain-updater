import glob
import os
from pathlib import Path
import subprocess
import sys
import time
import winreg
import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

# Built-in Windows keyboard listener for timeout handling
if sys.platform == "win32":
    import msvcrt
else:
    msvcrt = None

FORUM_URL = "https://aslain.com/index.php?/topic/2020-download-%E2%98%85-world-of-warships-%E2%98%85-modpack/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


def find_wows_directory() -> Path | None:
    """Scans the Windows Registry and typical drive paths to detect World of Warships."""
    # 1. Check Windows Registry (Uninstall keys for WGC and Steam)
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

    # 2. Fallback: Check common installation paths
    common_locations = [
        r"C:\Games\World_of_Warships",
        r"D:\Games\World_of_Warships",
        r"C:\Games\World_of_Warships_EU",
        r"D:\Games\World_of_Warships_EU",
        r"C:\SteamLibrary\steamapps\common\World of Warships",
        r"D:\SteamLibrary\steamapps\common\World of Warships",
        r"E:\SteamLibrary\steamapps\common\World of Warships",
        r"C:\Program Files (x86)\Steam\steamapps\common\World of Warships",
    ]

    for loc in common_locations:
        candidate = Path(loc)
        if candidate.is_dir():
            return candidate

    return None


def locate_aslain_inf_file(wows_dir: Path) -> Path | None:
    """Checks if a previously exported Aslain options (.inf) file exists."""
    candidates = [
        wows_dir / "Aslain_Modpack" / "_Aslains_Installer_Options.inf",
        wows_dir / "_Aslains_Installer_Options.inf",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def get_latest_download_link() -> str | None:
    """Scrapes the Aslain forum thread for the latest direct binary CDN link."""
    print("[*] Checking Aslain forum for the latest release...")
    try:
        response = requests.get(FORUM_URL, headers=HEADERS, timeout=15)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")

        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "filez.aslain.com/Aslains_WoWs_Modpack_Installer" in href and href.endswith(".exe"):
                return href
    except requests.RequestException as e:
        print(f"[!] Network error while checking forum: {e}")
    return None


def cleanup_old_installers(download_folder: Path, current_filename: str):
    """Deletes older installer versions from the Downloads folder."""
    print("[*] Cleaning up outdated installers...")
    pattern = str(download_folder / "Aslains_WoWs_Modpack_Installer_v*.exe")
    for file_path in glob.glob(pattern):
        path_obj = Path(file_path)
        if path_obj.name != current_filename:
            try:
                path_obj.unlink()
                print(f" -> Removed old installer: {path_obj.name}")
            except OSError as e:
                print(f" -> Could not remove {path_obj.name}: {e}")


def download_file(url: str, destination: Path):
    """Downloads the installer with a real-time progress bar."""
    response = requests.get(url, stream=True, headers=HEADERS, timeout=30)
    response.raise_for_status()

    total_size = int(response.headers.get("content-length", 0))
    block_size = 1024

    with open(destination, "wb") as file, tqdm(
        desc=destination.name,
        total=total_size,
        unit="iB",
        unit_scale=True,
        unit_divisor=1024,
    ) as bar:
        for data in response.iter_content(block_size):
            file.write(data)
            bar.update(len(data))


def prompt_countdown(default_mode: str, timeout: int = 10) -> str:
    """
    Displays a countdown and captures keypresses without blocking execution.
    Modes:
      [A] = Silent Automatic Install
      [M] = Manual Interactive GUI Setup
      [Q] = Quit / Cancel
    """
    if not msvcrt:
        return default_mode

    print(f"\nSelect installation mode:")
    print("  [A] Auto Silent Install (using saved config or defaults)")
    print("  [M] Manual Interactive GUI Setup (recommended for first-time or mod changes)")
    print("  [Q] Cancel")
    print(f"\nDefaulting to [{default_mode}] in {timeout} seconds...")

    start = time.time()
    while time.time() - start < timeout:
        remaining = int(timeout - (time.time() - start))
        sys.stdout.write(f"\rTime remaining: {remaining:2d}s | Choice [{default_mode}]: ")
        sys.stdout.flush()

        if msvcrt.kbhit():
            key = msvcrt.getch().decode("utf-8", errors="ignore").strip().upper()
            print()
            if key in ["A", "M", "Q"]:
                return key
            if key == "\r" or key == "":  # Enter key
                return default_mode
        time.sleep(0.1)

    print()
    return default_mode


def run_installer(installer_path: Path, mode: str, inf_path: Path | None):
    """Executes the Inno Setup binary in either silent or interactive GUI mode."""
    if mode == "A":
        print("\n[*] Launching Silent Background Installation...")
        args = [str(installer_path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
        if inf_path and inf_path.exists():
            args.append(f'/LOADINF="{inf_path}"')
            print(f"[*] Applying saved configuration: {inf_path.name}")
        else:
            print("[*] No custom .inf provided. Using default installation parameters.")
    else:
        print("\n[*] Launching Interactive GUI Setup...")
        # Running without /VERYSILENT displays the full Inno Setup wizard
        args = [str(installer_path)]
        if inf_path and inf_path.exists():
            args.append(f'/LOADINF="{inf_path}"')

    try:
        subprocess.run(args, check=True)
        print("\n[+] SUCCESS: Installation completed successfully!")
        print("[+] You can now launch World of Warships.")
    except subprocess.CalledProcessError:
        print("\n[!] The installer exited with an error.")
        print("    Ensure the game is closed and run with Administrator privileges if necessary.")
    except Exception as e:
        print(f"\n[!] Failed to execute installer: {e}")


def main():
    print("=" * 60)
    print("  World of Warships: Aslain Modpack Auto-Updater (v2)")
    print("=" * 60)

    # 1. Detect Game Directory
    print("[*] Detecting World of Warships installation...")
    wows_dir = find_wows_directory()

    if wows_dir:
        print(f"[+] Found World of Warships directory:\n    {wows_dir}")
    else:
        print("[!] Could not automatically locate the World of Warships directory.")
        print("    The installer will ask for the game directory manually.")

    # 3-second delay as requested
    print("[*] Proceeding in 3 seconds...")
    time.sleep(3)

    # 2. Check for existing Aslain configuration (.inf)
    inf_path = locate_aslain_inf_file(wows_dir) if wows_dir else None
    if inf_path:
        print(f"[+] Found previous Aslain settings file:\n    {inf_path}")
        default_mode = "A"  # Has config -> Default to Auto Silent
    else:
        print("\n[i] Notice: No existing Aslain config (_Aslains_Installer_Options.inf) detected.")
        print("    If this is your first time using Aslain, Manual GUI mode is recommended.")
        default_mode = "M"  # Clean install -> Default to Manual GUI

    # 3. Resolve Download URL
    latest_url = get_latest_download_link()
    if not latest_url:
        print("[!] Could not retrieve download URL. Forum layout may have changed.")
        return

    filename = latest_url.split("/")[-1]
    download_dir = Path.home() / "Downloads"
    target_path = download_dir / filename

    # 4. Clean up older installers
    cleanup_old_installers(download_dir, filename)

    # 5. Download binary (or verify cached)
    if target_path.exists():
        print(f"\n[OK] The latest installer is already cached: {filename}")
    else:
        print(f"\n[*] Downloading: {filename}")
        try:
            download_file(latest_url, target_path)
            print("[+] Download finished.")
        except requests.RequestException as e:
            print(f"[!] Download failed: {e}")
            return

    # 6. User Mode Selection with 10s Countdown
    selected_mode = prompt_countdown(default_mode=default_mode, timeout=10)

    if selected_mode == "Q":
        print("\n[*] Installation cancelled by user.")
        return

    # 7. Run Installer
    run_installer(target_path, selected_mode, inf_path)


if __name__ == "__main__":
    main()
    input("\nPress Enter to exit...")