# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status

The first prototype is in place. It currently supports:

- A dark desktop interface with Home, Library, and Statistics sections.
- Manually adding Windows games by selecting an `.exe` file.
- Launching a game using its executable and parent folder as the working directory.
- A local JSON library stored in `%APPDATA%\\Chronicle\\library.json`.
- Basic session-time tracking, recorded when a launched process exits.
- An initial scan routine for common game locations (to be exposed in the UI and refined).

The library stores paths and metadata only. Chronicle does not move, copy, or delete game files.

## Run from source

Requires Python 3.10+ and Windows.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

## Build a Windows executable

```powershell
pip install pyinstaller
pyinstaller --noconfirm --windowed --name Chronicle app.py
```

The packaged application will be placed in `dist/Chronicle/`.

## Project direction

Planned development:

1. Improve the library UI with editable metadata, cover art, sorting, and categories.
2. Add a safe, user-controlled game discovery workflow with folder selection and exclusions.
3. Add per-game launch options, arguments, and custom working directories.
4. Improve session tracking and add launch history.
5. Add settings, themes, localization, and backup/restore.
6. Package and test the Windows release.

## Credits

Developed by **RKC Studio**.
