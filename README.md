# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status — Chronicle 0.8

Chronicle 0.8 improves automatic artwork discovery and keeps the Chronicle 0.7 game icons:

- Steam games without a custom cover first check Steam's local `appcache/librarycache` artwork, then try multiple current and legacy Steam CDN hosts and image variants in the background.
- Artwork downloads do not block the interface; downloaded images are stored in Chronicle's own covers folder.
- Existing custom covers are preserved and are never overwritten by automatic artwork.
- For EXE-based games, Chronicle displays the executable's Windows file icon on its library cards when Windows provides one.
- Images are validated from their actual image data before being saved. Failed or unavailable artwork downloads leave the existing placeholder in place; users can still choose a cover manually.

Chronicle 0.6 Steam library import remains available:

- Finds Steam installations in common Windows locations and reads their `libraryfolders.vdf` files.
- Discovers installed games from Steam `appmanifest_*.acf` manifests across configured Steam libraries.
- Lets the user review and select games before adding them to Chronicle.
- Stores each game's Steam AppID and launches it through `steam://rungameid/APPID`.
- Keeps the existing EXE discovery and direct EXE launch workflow available.
- Steam-launched sessions are recorded in launch history, but Chronicle does not yet synchronize authoritative playtime from Steam.

Chronicle 0.5 user-controlled EXE discovery remains available:

- Scans `D:\\` by default when that drive exists.
- Allows adding specific folders from `C:\\` or other drives; the system drive is never scanned automatically.
- Skips common Windows/system, temporary, cache, and development directories.
- Filters common installer/uninstaller executables and very small EXE files.
- Shows discovered executables in a review list with checkboxes; nothing is added until the user confirms.
- Supports selecting/deselecting all results, duplicate detection, and cancelling a scan.
- Limits one scan to the first 500 candidates to keep the result list manageable.

Chronicle 0.4 launch-control and backup features remain available:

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

1. Improved recovery of interrupted game sessions.
2. Steam playtime synchronization, if a reliable local or authenticated source is available.
3. Themes, localization, and further interface customization.
4. Release packaging and clean-machine testing.

## Credits

Developed by **RKC Studio**.
