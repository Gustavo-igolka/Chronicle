# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status — Chronicle 0.4

Chronicle 0.4 adds launch control and data portability:

- Per-game launch arguments, with quoted arguments supported.
- Per-game working directory, defaulting to the folder containing the game's executable.
- Optional confirmation before launching a game.
- Persistent launch history with timestamps, duration, and session status.
- Clearable launch history.
- ZIP backup and restore for the Chronicle library, covers, settings, and launch history.

The home dashboard includes a featured recent game, library metrics, recent game cards, and a quick relaunch action. Statistics include total playtime, game count, launch count, and a playtime leaderboard.

The library also supports manual EXE import, cover artwork, editable metadata, favorites, search, category filtering, sorting, and session-time tracking.

## Data and safety

Chronicle stores its data in `%APPDATA%\\Chronicle`:

- `library.json` — game paths and metadata.
- `covers\\` — copies of cover images selected by the user.
- `launch_history.json` — recent launch records.
- `settings.json` — application preferences.

Existing library records remain compatible; missing fields are filled with defaults. Chronicle stores paths and metadata only. It does not move, copy, or delete game files. Backup archives contain Chronicle's metadata and cover images, **not installed games or game saves**. Restore replaces Chronicle's library/history/settings with the contents of the selected backup; review the confirmation prompt before proceeding.

## Run from source

Requires Python 3.10+ and Windows.

```powershell
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
python app.py
```

## Build a Windows application

Double-click **`build.bat`** in the project folder. It creates an isolated `.venv` build environment and builds Chronicle using PyInstaller `onedir` mode with UPX disabled.

The executable will be here:

```text
dist\\Chronicle\\Chronicle.exe
```

Unsigned applications can still trigger antivirus heuristics; the current build settings do not guarantee universal antivirus acceptance.

## Planned development

1. Safe, user-controlled game discovery with folder selection and exclusions.
2. Improved recovery of interrupted game sessions.
3. Themes, localization, and further interface customization.
4. Release packaging and clean-machine testing.

## Credits

Developed by **RKC Studio**.
