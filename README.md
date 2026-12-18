# World of Warships - Aslain Modpack Auto-Updater (v3)

![Python Version](https://img.shields.io/badge/python-3.10+-blue.svg)
![Platform](https://img.shields.io/badge/platform-windows-0078D6.svg)
![Status](https://img.shields.io/badge/status-active-success.svg)

Teljes körű, Windowsra optimalizált Aslain Modpack frissítésfigyelő és automatikus telepítő *World of Warships* játékhoz — beépített felugró értesítővel (popup), élő config-szerkesztővel, rendszertálca (System Tray) háttérfigyelővel, Windows Feladatütemező integrációval és GitHub Actions felhő-alapú verziófigyeléssel.

---

## Fő újdonságok (v3)

* **GitHub Actions verzió-feed (`latest.json`) + Fórum fallback:** A publikus GitHub repo 30 percenként automatikusan ellenőrzi az Aslain fórumot (`check-aslain-update.yml`), és csak új kiadás esetén frissíti a `latest.json` fájlt. A kliens gyorsan innen kérdez le, hiba esetén automatikusan visszavált közvetlen fórum-scrapingre.
* **Automatikus Windows `.exe` Release build (`build-release.yml`):** Minden kódfrissítésnél vagy tagnél lefuttatja a teszteket, majd PyInstallerrel elkészíti és feltölti a `WoWs_Aslain_Updater.exe` fájlt a GitHub Releases alá.
* **Felugró frissítési ablak (Popup):** Ha új modpack verzió jelenik meg:
  * Megjeleníti a jelenlegi és új verziót, dátumot és a legfrissebb **Changelog** pontokat.
  * Megkérdezi: *„Szeretnéd módosítani a konfigurációt telepítés előtt?”*
  * **Visszaszámlálóval automatikusan telepít** (ha az `.inf` config már létezik, engedélyezve van az `auto_update`, és nem fut a játék).
  * Egyetlen kattintással választható: **Automatikus frissítés most**, **Config módosítása**, **Modok módosítása (Aslain GUI)**, **Később** vagy **Verzió kihagyása**.
* **Kétfüles Konfiguráció-szerkesztő:**
  1. **Aslain Mod Config (`.inf`)**: Közvetlenül megnyitja és szerkeszthetővé teszi a `_Aslains_Installer_Options.inf` fájlt (vagy megnyitja külső szerkesztőben / elindítja az Aslain GUI varázslót), majd a **Mentés és Auto frissítés indítása** gombbal azonnal frissít.
  2. **Updater Beállítások (`config.json`)**: Játékmappa (auto-felismeréssel), `.inf` útvonal, ellenőrzési időköz, visszaszámlálás, játék-futás védelem, **Indítás a Windows-zal (Tálca)** és **Windows Feladatütemező** kapcsolók.
* **Rendszertálca (System Tray) & Háttérfigyelő (`--tray` / `--check`):**
  * Folyamatosan futhat a tálcán, vagy időzített Windows feladatként (`schtasks`).
  * Ha fut a `WorldOfWarships64.exe`, megvárja a játék bezárását, majd feldobja a frissítési ablakot.
  * Szükség esetén automatikus **UAC (rendszergazdai) emelés** és atomi `.part` letöltés.

---

## Indítási módok és parancssori kapcsolók

| Parancs | Működés |
| :--- | :--- |
| `WoWs_Aslain_Updater.exe` (vagy `python main.py`) | Megnyitja a fő vezérlőpultot (Dashboard), amely rögtön ellenőriz. |
| `--tray` | Elindítja a háttérben futó rendszertálca-figyelőt (egypéldányos mutexszel). |
| `--check` | Egyszeri ellenőrzés (pl. Feladatütemezőből): csak akkor dob fel popupot, ha új verzió van. |
| `--check --force` | Mindenképpen megjeleníti a frissítési popupot teszteléshez vagy újratelepítéshez. |
| `--auto` | Fej nélküli (headless) automatikus letöltés és csendes telepítés. |
| `--config` | Közvetlenül megnyitja a kétfüles Config szerkesztőt. |
| `--cli` | Klasszikus konzolos mód (`msvcrt` visszaszámlálóval és `tqdm` csíkkal). |
| `--install-startup` / `--uninstall-startup` | Be-/kikapcsolja a tálca-figyelő Windows indítást (`HKCU\...\Run`). |
| `--install-task` / `--uninstall-task` | Létrehozza/törli a periodikus `--check` Windows Feladatütemező bejegyzést. |

---

## Fejlesztés és helyi futtatás

1. **Virtuális környezet és függőségek:**
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. **Tesztek futtatása:**
   ```powershell
   python -m unittest discover -s tests -v
   ```
3. **Standalone `.exe` build:**
   ```powershell
   pyinstaller --noconfirm --onefile --noconsole --name WoWs_Aslain_Updater main.py
   ```
   *(Ha van `app_icon.ico` a mappában, add hozzá: `--icon app_icon.ico --add-data "app_icon.ico;."`)*

---

## Projekt struktúra

```text
wows-aslain-updater/
├── .github/workflows/
│   ├── check-aslain-update.yml   # 30 percenkénti Aslain verziófigyelő (latest.json)
│   └── build-release.yml         # Automatikus Windows teszt + PyInstaller Release build
├── aslain_updater/
│   ├── __init__.py
│   ├── autostart.py              # Windows Startup (Run), schtasks, SingleInstanceLock
│   ├── config.py                 # config.json, state.json, naplózás, erőforrás-kezelés
│   ├── gui.py                    # Főablak, Frissítési Popup, Kétfüles Config Szerkesztő
│   ├── scraper.py                # GitHub feed + Aslain fórum scraper & verzió-összehasonlítás
│   ├── tray.py                   # pystray rendszertálca-figyelő + thread-safe tkinter queue
│   └── wows.py                   # WoWs detektálás, tasklist, letöltés, Inno Setup + UAC
├── scripts/
│   └── check_aslain_release.py   # CI script a latest.json frissítéséhez
├── tests/
│   └── test_updater.py           # Egységtesztek
├── config.json.example           # Példa konfiguráció
├── latest.json                   # GitHub Actions által karbantartott verzió-feed
├── main.py                       # Egységes belépési pont
├── README.md
└── requirements.txt
```
