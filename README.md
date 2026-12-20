# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status — Chronicle 0.3

Chronicle now opens on a redesigned home dashboard with:

- A welcome panel and a featured recently played game.
- Quick library metrics: game count, total playtime, and favorites.
- A home-page selection of recently played or recently added games.
- A shortcut to relaunch the most recently played game.
- Navigation with a clearly highlighted active section.
- A statistics page with total playtime, game count, launch count, and a playtime leaderboard.

The library also includes:

- Manual game import by selecting an `.exe` file.
- Game cards with cover artwork and a details view.
- Editable game title, category, description, cover, and favorite status.
- Search across game names, categories, and descriptions.
- Category filtering, favorites-only view, and sorting by date added, name, or playtime.
- Game launching and session-time tracking.
- Per-game last-launch timestamp and launch counter.

Chronicle stores its library in `%APPDATA%\\Chronicle\\library.json` and imported cover images in `%APPDATA%\\Chronicle\\covers`. Existing library records remain compatible: missing metadata fields are filled with defaults. Chronicle stores paths and metadata only; it does not move, copy, or delete game files. Cover images selected by the user are copied into Chronicle's own data folder; the original image stays untouched.

## Run from source

Requires Python 3.10+ and Windows.

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
python app.py
```

## Build a Windows application

Double-click **`build.bat`** in the project folder. It creates an isolated `.venv` build environment, installs the project dependencies, and builds Chronicle.

The build uses PyInstaller's `onedir` mode and disables UPX compression. This avoids UPX packing and keeps build dependencies separate from your global Python installation. It does **not** guarantee that every antivirus will accept an unsigned executable; false positives can still happen.

The executable will be here:

```text
dist\\Chronicle\\Chronicle.exe
```

You can pin this executable to Start or create a desktop shortcut. Python is required to build the application, but not to run the packaged build.

Manual build:

```powershell
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --clean --windowed --name Chronicle app.py
```

## Project direction

Planned development:

1. Per-game launch options, arguments, and custom working directories.
2. Improved session tracking, including more resilient handling of interrupted sessions.
3. Settings, themes, localization, and backup/restore.
4. Safe, user-controlled game discovery with folder selection and exclusions.
5. Packaging and testing the Windows release, including a clean-machine test.

## Credits

Developed by **RKC Studio**.
