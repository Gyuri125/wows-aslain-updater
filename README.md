<p align="center">
  <img src="docs/banner.svg" alt="WoWs Aslain Modpack Auto-Updater" width="100%">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/platform-Windows-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Windows">
  <a href="https://github.com/Gyuri125/wows-aslain-updater/actions/workflows/check-aslain-update.yml"><img src="https://github.com/Gyuri125/wows-aslain-updater/actions/workflows/check-aslain-update.yml/badge.svg" alt="Check Aslain Modpack Update"></a>
  <a href="https://github.com/Gyuri125/wows-aslain-updater/actions/workflows/build-release.yml"><img src="https://github.com/Gyuri125/wows-aslain-updater/actions/workflows/build-release.yml/badge.svg" alt="Build and Release"></a>
  <a href="https://github.com/Gyuri125/wows-aslain-updater/releases/tag/latest"><img src="https://img.shields.io/badge/release-latest-22c55e?style=flat-square" alt="Latest Release"></a>
</p>

Windows-ra készült frissítésfigyelő és automatikus telepítő a *World of Warships* Aslain Modpackhez. Figyeli az új kiadásokat a GitHub Actions által frissített verzió-feeden (vagy közvetlenül az Aslain fórumon), felugró ablakban mutatja a változásnaplót, lehetőséget ad a konfiguráció előzetes szerkesztésére, majd csendesen vagy interaktív módban telepíti a friss modpacket.

---

## Tartalomjegyzék

- [Gyors kezdés](#gyors-kezdés)
- [Architektúra](#architektúra)
- [Frissítési ablak és működési folyamat](#frissítési-ablak-és-működési-folyamat)
- [Kétfüles konfiguráció-szerkesztő](#kétfüles-konfiguráció-szerkesztő)
- [Háttérben futó automatizálás](#háttérben-futó-automatizálás)
- [Konfiguráció (`config.json` és `state.json`)](#konfiguráció-configjson-és-statejson)
- [Parancssori kapcsolók](#parancssori-kapcsolók)
- [Technikai részletek](#technikai-részletek)
- [GitHub Actions automatizálás](#github-actions-automatizálás)
- [Fejlesztés, tesztelés és fordítás](#fejlesztés-tesztelés-és-fordítás)
- [Projekt struktúra](#projekt-struktúra)
- [Gyakori kérdések és hibaelhárítás](#gyakori-kérdések-és-hibaelhárítás)

---

## Gyors kezdés

### 1. Előre fordított `.exe` (ajánlott)

1. Töltsd le a legfrissebb `WoWs_Aslain_Updater.exe` fájlt a [GitHub Releases](https://github.com/Gyuri125/wows-aslain-updater/releases/tag/latest) oldalról.
2. Indítsd el — megnyílik a főablak (Dashboard), amely automatikusan megkeresi a *World of Warships* mappát, a meglévő `_Aslains_Installer_Options.inf` fájlt és a legfrissebb modpack verziót.
3. Ha automatikus háttérfigyelést szeretnél, nyisd meg a **Config szerkesztése -> Updater Beállítások** fület, és kapcsold be a tálca-indítást és/vagy a Windows Feladatütemezőt.

### 2. Futtatás forráskódból

```powershell
git clone https://github.com/Gyuri125/wows-aslain-updater.git
cd wows-aslain-updater
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

## Architektúra

A rendszer két részből áll: egy publikus repóban futó GitHub Actions adatfeedből (amely leveszi a felesleges terhelést a fórumról és gyors JSON választ ad) és a lokális Windows kliensből. Ha a GitHub feed bármilyen okból nem elérhető, a kliens automatikusan közvetlenül az Aslain fórumot kérdezi le.

```mermaid
flowchart LR
    subgraph Cloud["GitHub Actions (publikus repo)"]
        Forum["Aslain fórum"] -->|"30 percenként"| CheckWF["check-aslain-update.yml"]
        CheckWF -->|"változás esetén commit"| Feed["latest.json"]
        Repo["main / v* tag"] --> BuildWF["build-release.yml"]
        BuildWF --> Release["GitHub Release (.exe)"]
    end

    subgraph Client["Windows kliens (WoWs_Aslain_Updater)"]
        Trigger["Indítási mód:\nDashboard / --tray / --check / --auto"]
        Scraper["scraper.py\n(GitHub feed + fórum fallback)"]
        Guard["wows.py\n(verzió-ellenőrzés + futó WoWs szűrés)"]
        UI["gui.py\n(Popup + Config szerkesztő)"]
        Installer["Inno Setup telepítő\n(/VERYSILENT /LOADINF= vagy GUI)"]
        WoWs["World of Warships mappa"]
    end

    Feed -.->|"elsődleges forrás"| Scraper
    Forum -.->|"fallback"| Scraper
    Trigger --> Scraper --> Guard --> UI --> Installer --> WoWs
```

---

## Frissítési ablak és működési folyamat

Új verzió észlelésekor a kliens megkérdezi, szeretnéd-e módosítani a konfigurációt telepítés előtt. Amennyiben létezik mentett `.inf` beállításfájl, engedélyezve van az `auto_update`, és a játék nem fut, elindul a visszaszámláló, amelynek végén a frissítés automatikusan lezajlik.

<p align="center">
  <img src="docs/popup-wireframe.svg" alt="Frissítési popup ablak illusztráció" width="90%">
</p>

A döntési logika részletesen:

```mermaid
flowchart TD
    Start["Új verzió észlelve"] --> Skipped{"Kihagyott verzió?\n(skipped_version)"}
    Skipped -->|"Igen (nem interaktív)"| ExitSkip["Nincs popup, kilépés"]
    Skipped -->|"Nem"| Running{"Fut a World of Warships?"}

    Running -->|"Igen + skip_if_game_running"| Defer["--check: halasztás\n--tray: értesítés és várakozás bezárásra"]
    Running -->|"Nem (vagy kézi indítás)"| Popup["Frissítési Popup megjelenítése\n(verzió, dátum, changelog)"]

    Popup --> CheckAuto{"auto_update = true\nés van .inf config?"}
    CheckAuto -->|"Igen"| Countdown["Visszaszámláló indítása\n(popup_countdown_seconds)"]
    CheckAuto -->|"Nem"| WaitUser["Várakozás felhasználói döntésre"]

    Countdown -->|"Lejárt"| AutoInstall["Csendes telepítés\n(/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOADINF=...)"]
    Countdown -->|"Szünet / gomb"| WaitUser

    WaitUser -->|"Automatikus frissítés most"| AutoInstall
    WaitUser -->|"Config módosítása"| ConfigDlg["Config szerkesztő\n(.inf fül / Mentés és Auto frissítés)"]
    WaitUser -->|"Modok módosítása (Aslain GUI)"| GuiInstall["Interaktív Inno Setup varázsló\n(/LOADINF=... előtöltéssel)"]
    WaitUser -->|"Verzió kihagyása"| SaveSkip["skipped_version mentése"]
    WaitUser -->|"Később"| CloseLater["Bezárás (következő körben újra szól)"]
```

---

## Kétfüles konfiguráció-szerkesztő

A **Config szerkesztése** gomb vagy a `--config` kapcsoló egy kétfüles ablakot nyit meg:

| Fül | Tartalom | Főbb műveletek |
| :--- | :--- | :--- |
| **Aslain Mod Config (`.inf`)** | A `_Aslains_Installer_Options.inf` fájl közvetlen szerkesztése monospace szerkesztőben | Mentés, Tallózás, Megnyitás külső szerkesztőben, Mentés és Auto frissítés indítása, Modok módosítása (Aslain GUI) |
| **Updater Beállítások (`config.json`)** | WoWs mappa, `.inf` és letöltési útvonal, időzítési és automatizálási opciók | WoWs automatikus felismerése, Beállítások mentése, `config.json` megnyitása, Naplófájl megnyitása, Windows indítás és Feladatütemező kapcsolók |

---

## Háttérben futó automatizálás

Három különböző mód áll rendelkezésre attól függően, mennyire szeretnéd a háttérbe engedni a frissítést:

1. **Rendszertálca-figyelő (`--tray`):**
   * A Windows-zal együtt indulhat (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`).
   * Egyetlen példányban fut (`CreateMutexW` egypéldányos zár).
   * A `check_interval_minutes` időközönként ellenőriz; ha fut a játék, tálcaértesítést küld és 2 percenként újranézi, mikor zárul be a WoWs, majd megjeleníti a popupot.
   * Tálca menü: állapotjelző, *Frissítés keresése most*, *Főablak megnyitása*, *Config fájl szerkesztése*, *Indítás Windows-zal*, *Kilépés*.

2. **Windows Feladatütemező (`--check`):**
   * A `schtasks` segítségével létrehoz egy `WoWsAslainUpdaterCheck` feladatot.
   * Csak az ellenőrzés idejére fut le, nem marad a memóriában. Ha nincs új verzió, hangtalanul kilép (`0` kóddal).

3. **Fej nélküli automatikus frissítés (`--auto`):**
   * Felület nélkül letölti és csendesen telepíti az új modpacket (hasznos saját scriptből vagy egyedi ütemezésből).

---

## Konfiguráció (`config.json` és `state.json`)

### Adatmappa feloldása

A program kétféle módban képes tárolni a beállításait (`config.json`, `state.json`, `updater.log`):

1. **Hordozható mód (portable):** ha a `config.json` közvetlenül az `.exe` (vagy a `main.py`) mellett található, azt a mappát használja.
2. **Alapértelmezett mód:** ellenkező esetben a `%APPDATA%\WoWsAslainUpdater` mappába ment.
3. **Egyedi mappa:** bármikor felülbírálható a `--data-dir <útvonal>` kapcsolóval.

### `config.json` mezők

Példafájl: [config.json.example](config.json.example).

| Kulcs | Típus | Alapérték | Leírás |
| :--- | :--- | :--- | :--- |
| `wows_dir` | string | `""` | A *World of Warships* telepítési mappája. Üresen hagyva automatikus keresés fut. |
| `inf_file_path` | string | `""` | A `_Aslains_Installer_Options.inf` útvonala. Üresen hagyva a játékmappában keres. |
| `download_dir` | string | `""` | Telepítő letöltési mappa. Üresen hagyva a felhasználó `Downloads` mappája. |
| `github_feed_url` | string | `https://raw.githubusercontent.com/.../latest.json` | A GitHub Actions által karbantartott verzió-feed URL-je. |
| `use_github_feed` | bool | `true` | Először a GitHub feedet kérdezi le; hiba esetén fórum-scrapingre vált. |
| `check_interval_minutes` | int | `60` | Ellenőrzési időköz percben (minimum `5`). |
| `auto_update` | bool | `true` | Visszaszámláló után automatikus csendes telepítés (ha van `.inf` config). |
| `popup_countdown_seconds` | int | `20` | Visszaszámlálás hossza másodpercben. `0` esetén azonnal indul a telepítés. |
| `skip_if_game_running` | bool | `true` | Halasztja a popupot/telepítést, amíg a WoWs kliens fut. |
| `cleanup_old_installers` | bool | `true` | Törli a régebbi `Aslains_WoWs_Modpack_Installer_v*.exe` fájlokat a letöltési mappából. |
| `start_minimized_to_tray` | bool | `false` | Fenntartott beállítás a tálcára minimalizált indításhoz. |
| `language` | string | `"hu"` | Felület nyelve. |

### `state.json` mezők

Futás közbeni állapotkövetésre szolgál, nem szükséges kézzel szerkeszteni: `installed_version`, `last_checked_at`, `last_seen_version`, `skipped_version`, `last_installer_path`.

---

## Parancssori kapcsolók

| Kapcsoló | Leírás |
| :--- | :--- |
| *(kapcsoló nélkül)* | Megnyitja a fő vezérlőpultot (Dashboard), amely induláskor automatikusan ellenőriz. |
| `--tray` | Elindítja a rendszertálca háttérfigyelőt. |
| `--check` | Egyszeri ellenőrzés: csak új verzió esetén jeleníti meg a popupot. |
| `--force` | A `--check` vagy `--auto` móddal együtt figyelmen kívül hagyja, hogy már naprakész vagy kihagyott a verzió. |
| `--auto` | Fej nélküli automatikus letöltés és csendes telepítés. |
| `--ignore-running` | A `--auto` módban figyelmen kívül hagyja a futó játék ellenőrzését. |
| `--config` | Közvetlenül megnyitja a kétfüles konfiguráció-szerkesztőt. |
| `--cli` | Klasszikus konzolos mód (`msvcrt` 10 másodperces visszaszámlálóval és `tqdm` folyamatsávval). |
| `--install-startup` | Hozzáadja a `--tray` indítást a `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` alá. |
| `--uninstall-startup` | Eltávolítja az automatikus Windows indítási bejegyzést. |
| `--install-task` | Létrehozza/frissíti a `WoWsAslainUpdaterCheck` időzített feladatot a `config.json` időközzel. |
| `--uninstall-task` | Törli az időzített feladatot. |
| `--data-dir <útvonal>` | Egyedi mappa a `config.json`, `state.json` és `updater.log` számára. |
| `--verbose` | Részletes (`DEBUG`) naplózás engedélyezése. |
| `--version` | Kiírja az alkalmazás verzióját és kilép. |

Teszteléshez a popup ablak bármikor megjeleníthető új kiadás nélkül:

```powershell
.\WoWs_Aslain_Updater.exe --check --force
```

---

## Technikai részletek

* **Játékmappa felismerés (`wows.py`):** prioritási sorrend: (1) `config.json` -> `wows_dir`, (2) Windows Registry (`HKLM`, `WOW6432Node`, `HKCU` Uninstall bejegyzések), (3) Wargaming Game Center metaadatfájlok (`C:\ProgramData\Wargaming.net\GameCenter\apps\wows*`), (4) szabványos WGC/Steam útvonalak a `C:`-`F:` meghajtókon.
* **Telepített verzió meghatározása:** (1) `state.json` -> `installed_version`, (2) az Aslain telepítő naplói (`_Aslains_Installer_CompList.log` / `_Aslains_Installer.log`), (3) a letöltési mappában található legújabb telepítő fájlneve.
* **Numerikus verzió-összehasonlítás:** minden verzió számtuple-re alakul, így pl. a `v.15.11.0_03` helyesen újabbnak számít, mint a `v.15.7.0_11` (a `#03` és `_03` formátumot egyaránt kezeli).
* **Futó játék detektálása:** a `tasklist /FO CSV /NH` kimenetét nyers bájtként olvassa és `utf-8` (`errors="ignore"`) hibakezeléssel dekódolja (a `schtasks` kimenete `mbcs` dekódolással fut), így magyar Windows kódolás alatt sem akad el; a `worldofwarships64.exe`, `worldofwarships32.exe` és `worldofwarships.exe` folyamatokat ellenőrzi.
* **Atomi letöltés:** a letöltés ideiglenes `.part` fájlba történik, megszakítás vagy hiba esetén törlődik, sikeres befejezéskor `os.replace` művelettel kerül a végleges helyére.
* **Inno Setup argumentumkezelés és UAC:** a `/LOADINF=<útvonal>` argumentumot felesleges belső idézőjelek nélkül adja át a `subprocess`-nek (így a szóközt tartalmazó Steam útvonalak is megfelelően működnek). Ha a telepítő rendszergazdai jogot igényel (`WinError 740`), automatikusan UAC-val (`ShellExecuteExW`, `runas`) újraindítja és megvárja a befejezését.
* **Naplózás:** forgatott fájl (`updater.log`, max. 2 MB, 3 mentés, UTF-8). Konzol nélküli (`--noconsole`) PyInstaller futtatásnál csak fájlba ír, így `sys.stdout is None` mellett sem dob hibát.

---

## GitHub Actions automatizálás

| Workflow | Indító | Futókörnyezet | Feladat |
| :--- | :--- | :--- | :--- |
| [check-aslain-update.yml](.github/workflows/check-aslain-update.yml) | 30 percenként (`cron`) vagy kézzel | `ubuntu-latest` | Lefuttatja a `scripts/check_aslain_release.py` szkriptet; csak akkor commitol a `latest.json` fájlba, ha a verzió, URL vagy changelog ténylegesen változott. |
| [build-release.yml](.github/workflows/build-release.yml) | `push` a `main` ágra (kód/workflow változásnál), `v*` tag, vagy kézzel | `windows-latest` | Lefuttatja a `unittest` csomagot, PyInstallerrel lefordítja a `WoWs_Aslain_Updater.exe` fájlt, feltölti artifactként és frissíti a GitHub Release-t. |

### A `latest.json` formátuma

```json
{
  "version": "v.15.11.0_03",
  "display_version": "v.15.11.0 #03",
  "release_date": "17-12-2026",
  "filename": "Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe",
  "download_url": "https://filez.aslain.com/Aslains_WoWs_Modpack_Installer_v.15.11.0_03.exe",
  "changelog": [
    "Updated Achievement Tracker (...)"
  ],
  "forum_url": "https://aslain.com/index.php?/topic/2020-download-%E2%98%85-world-of-warships-%E2%98%85-modpack/",
  "detected_at": "2026-12-18T11:40:32+00:00",
  "checked_at": "2026-12-18T11:40:32+00:00"
}
```

---

## Fejlesztés, tesztelés és fordítás

1. **Tesztek futtatása:**
   ```powershell
   python -m unittest discover -s tests -v
   ```

2. **A feed-frissítő szkript kézi futtatása:**
   ```powershell
   python scripts/check_aslain_release.py
   ```

3. **Önálló Windows `.exe` készítése:**
   ```powershell
   pip install pyinstaller
   pyinstaller --noconfirm --onefile --noconsole --name WoWs_Aslain_Updater main.py
   ```
   Ha van saját `app_icon.ico` a gyökérkönyvtárban (alapból `.gitignore`-olt), add hozzá:
   ```powershell
   pyinstaller --noconfirm --onefile --noconsole --name WoWs_Aslain_Updater --icon app_icon.ico --add-data "app_icon.ico;." main.py
   ```

---

## Projekt struktúra

```text
wows-aslain-updater/
├── .github/workflows/
│   ├── check-aslain-update.yml   # 30 percenkénti Aslain verziófigyelő (latest.json)
│   └── build-release.yml         # Windows teszt, PyInstaller build és Release feltöltés
├── aslain_updater/
│   ├── __init__.py               # Verzió- és alkalmazásmetaadatok
│   ├── autostart.py              # HKCU Run, schtasks, SingleInstanceLock (mutex)
│   ├── config.py                 # config.json, state.json, forgatott naplózás
│   ├── gui.py                    # Dashboard, UpdatePopupDialog, ConfigEditorDialog
│   ├── scraper.py                # GitHub feed kliens, fórum parser, verzió-összehasonlítás
│   ├── tray.py                   # pystray tálca-figyelő, szálbiztos tkinter queue
│   └── wows.py                   # WoWs detektálás, tasklist, .part letöltés, Inno Setup + UAC
├── docs/
│   ├── banner.svg                # Fejléc illusztráció
│   └── popup-wireframe.svg       # Frissítési ablak vázlata
├── scripts/
│   └── check_aslain_release.py   # CI szkript a latest.json frissítéséhez
├── tests/
│   └── test_updater.py           # Egységtesztek
├── config.json.example           # Példa konfiguráció
├── latest.json                   # GitHub Actions által karbantartott verzió-feed
├── main.py                       # Egységes belépési pont (GUI / tray / check / auto / cli)
├── README.md
└── requirements.txt
```

---

## Gyakori kérdések és hibaelhárítás

**Miért nem indul el automatikusan a visszaszámláló a popup ablakban?**
A visszaszámláló csak akkor aktív, ha egyszerre teljesül mindhárom feltétel: az `auto_update` engedélyezve van, létezik mentett `_Aslains_Installer_Options.inf` fájl, és nem fut a *World of Warships*. Első telepítéshez válaszd a **Modok módosítása (Aslain GUI)** gombot, hogy létrejöjjön a beállításfájl.

**Hol találom a naplófájlt hiba esetén?**
Alapértelmezés szerint a `%APPDATA%\WoWsAslainUpdater\updater.log` helyen (hordozható módban a `config.json` mellett). A **Config szerkesztése -> Updater Beállítások -> Naplófájl megnyitása** gombbal közvetlenül is megnyitható.

**Mit tegyek, ha az Aslain fórum elrendezése megváltozik?**
Ha a `latest.json` frissítése vagy a közvetlen fórum-lekérdezés sikertelen lesz, a `scraper.py` `parse_forum_html` függvényét kell igazítani az új HTML struktúrához, és a `tests/test_updater.py` mintájával ellenőrizhető.

**Átkerül a hibaüzenet vagy popup másik ablak alá?**
Az `UpdatePopupDialog` megjelenéskor 1,2 másodpercre előtérbe kerül (`-topmost`), utána felszabadítja ezt a jelzőt, hogy ne takarjon el tartósan más ablakokat.

---

## Megjegyzés

Független, nyílt forráskódú segédprogram saját kényelmi használatra. Nem áll hivatalos kapcsolatban a Wargaming.net-tel vagy az Aslain Modpack fejlesztőivel.
