# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status — Chronicle 0.2

The library interface has been expanded. Current features:

- Dark desktop interface with Home, Library, and Statistics sections.
- Game cards with cover artwork and a details view.
- Manual game import by selecting an `.exe` file.
- Editable game title, category, description, cover, and favorite status.
- Search across game names, categories, and descriptions.
- Category filtering, favorites-only view, and sorting by date added, name, or playtime.
- Game launching and basic session-time tracking.
- Local JSON library stored in `%APPDATA%\\Chronicle\\library.json`.
- Imported cover images stored in `%APPDATA%\\Chronicle\\covers`.

The 0.2 update preserves existing library entries and their fields, adding defaults for the new metadata. Chronicle stores paths and metadata only: it does not move, copy, or delete game files. Cover images selected by the user are copied into Chronicle's own data folder; the original image stays untouched.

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

1. Safe, user-controlled game discovery with folder selection and exclusions.
2. Per-game launch options, arguments, and custom working directories.
3. Improved session tracking and launch history.
4. Settings, themes, localization, and backup/restore.
5. Packaging and testing the Windows release, including a clean-machine test.

## Credits

Developed by **RKC Studio**.
