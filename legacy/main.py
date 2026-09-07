import requests
from bs4 import BeautifulSoup
import os
import subprocess
import sys
import glob
from tqdm import tqdm

# --- BEÁLLÍTÁSOK ---

FORUM_URL = "https://aslain.com/index.php?/topic/2020-download-%E2%98%85-world-of-warships-%E2%98%85-modpack/"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

# 5. FEJLESZTÉS: Csendes telepítés beállításfájlja
# Keresd meg a gépden az "_Aslains_Installer_Options.inf" fájlt (általában a játék mappájában van),
# és írd be ide az útvonalát! Ha üresen hagyod (""), akkor az Inno Setup megpróbálja az
# előző telepítéskor megjegyzett beállításokat használni.
INF_FILE_PATH = r"D:\SteamLibrary\steamapps\common\World of Warships\Aslain_Modpack\_Aslains_Installer_Options.inf"

# -------------------

def get_latest_download_link():
    print("Keresem a legfrissebb Aslain modpack linket a fórumon...")
    try:
        response = requests.get(FORUM_URL, headers=HEADERS)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, 'html.parser')

        for a in soup.find_all('a', href=True):
            href = a['href']
            if 'filez.aslain.com/Aslains_WoWs_Modpack_Installer' in href and href.endswith('.exe'):
                return href
    except Exception as e:
        print(f"Hiba történt az oldal betöltésekor: {e}")
        return None
    return None


def cleanup_old_installers(download_folder, current_filename):
    print("Régi telepítők keresése és takarítása...")
    # Keresünk minden fájlt, ami úgy kezdődik, hogy Aslains_WoWs_Modpack_Installer és .exe a vége
    pattern = os.path.join(download_folder, "Aslains_WoWs_Modpack_Installer_v*.exe")
    old_files = glob.glob(pattern)

    for file in old_files:
        # Ha a fájl neve nem egyezik meg a most letöltendő/legfrissebb fájllal, akkor töröljük
        if not file.endswith(current_filename):
            try:
                os.remove(file)
                print(f" -> Törölve: {os.path.basename(file)}")
            except Exception as e:
                print(f" -> Nem sikerült törölni ezt: {file}. Hiba: {e}")


def download_and_run(url):
    filename = url.split('/')[-1]
    download_folder = os.path.join(os.environ['USERPROFILE'], 'Downloads')
    filepath = os.path.join(download_folder, filename)

    # 4. FEJLESZTÉS: Takarítás futtatása
    cleanup_old_installers(download_folder, filename)

    # 3. FEJLESZTÉS: Felesleges letöltések elkerülése
    if os.path.exists(filepath):
        print(f"\n[OK] Ez a legfrissebb verzió már megvan a Letöltések mappában: {filename}")
        print("Átugorjuk a letöltést.")
    else:
        print(f"\nÚj verzió letöltése: {filename}")
        try:
            response = requests.get(url, stream=True, headers=HEADERS)
            response.raise_for_status()

            # 2. FEJLESZTÉS: Látványos letöltési sáv (tqdm)
            total_size = int(response.headers.get('content-length', 0))
            block_size = 1024  # 1 KB

            with open(filepath, 'wb') as file, tqdm(
                    desc=filename,
                    total=total_size,
                    unit='iB',
                    unit_scale=True,
                    unit_divisor=1024,
            ) as bar:
                for data in response.iter_content(block_size):
                    file.write(data)
                    bar.update(len(data))

            print("Letöltés sikeres!")
        except Exception as e:
            print(f"Hiba történt a letöltés során: {e}")
            return

    # 5. FEJLESZTÉS: Csendes telepítés (Silent Install)
    print("\nTelepítés indítása a háttérben. Kérlek várj, amíg befejeződik (ez eltarthat egy percig)...")

    # Inno Setup parancssori argumentumok a csendes telepítéshez
    install_args = [filepath, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]

    # Ha adtál meg INF fájlt, hozzáadjuk a parancshoz
    if INF_FILE_PATH and os.path.exists(INF_FILE_PATH):
        install_args.append(f'/LOADINF="{INF_FILE_PATH}"')
        print("(Saját mod-beállítások betöltése az .inf fájlból...)")

    try:
        # A subprocess.run megvárja, amíg a telepítő befejezi a dolgát
        subprocess.run(install_args, check=True)
        print("\n>>> TELEPÍTÉS KÉSZ! <<<")
        print("Indíthatod a World of Warships-et!")
    except subprocess.CalledProcessError:
        print("\nA telepítő hibát jelzett futás közben. Lehet, hogy fut a játék, vagy nincs adminisztrátori jogod.")
    except Exception as e:
        print(f"\nHiba történt az indítás során: {e}")


if __name__ == "__main__":
    print("=== Aslain Modpack Auto-Updater ===")
    latest_link = get_latest_download_link()

    if latest_link:
        download_and_run(latest_link)
    else:
        print("Nem találtam meg a letöltési linket. Lehet, hogy megváltozott az oldal struktúrája.")

    input("\nNyomj Entert a kilépéshez...")