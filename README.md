# Chronicle

**Chronicle** is a desktop game library and launcher for Windows, developed by **RKC Studio**.

> Your games. Your history.

## Current status — Chronicle 1.0 (social foundation in development)

Chronicle 0.8 improves automatic artwork discovery and keeps the Chronicle 0.7 game icons:

- Steam games without a custom cover first check Steam's local `appcache/librarycache` artwork, then try multiple current and legacy Steam CDN hosts and image variants in the background.
- Artwork downloads do not block the interface; downloaded images are stored in Chronicle's own covers folder.
- Existing custom covers are preserved and are never overwritten by automatic artwork.
- For EXE-based games, Chronicle displays the executable's Windows file icon on its library cards when Windows provides one.
- Images are validated from their actual image data before being saved. Failed or unavailable artwork downloads leave the existing placeholder in place; users can still choose a cover manually.


Chronicle 0.9 introduces an optional online account connected to the RKC Studio Chronicle Backend (Supabase):

- Local guest mode remains the default. No account or internet connection is required for the game library, direct game launching, local playtime tracking, backups, or Steam integration.
- Users can register and sign in with email and password.
- If email confirmation is enabled in Supabase Auth, registration asks the user to confirm the email before signing in.
- A Chronicle profile stores a unique username, display name, bio, and status text.
- Users can request a password-reset code by email from the account dialog, enter the six-digit code, and set a new password without knowing the old one.
- The account session is restored on startup. The refresh token is protected with Windows DPAPI for the current Windows user; the password is never stored by Chronicle.
- The app uses only the project's public publishable API key. It never contains a Supabase service-role or secret key.
- Signing out returns to local guest mode and does not delete the local library or play history.
- Account and profile operations require an internet connection; the rest of the launcher remains usable offline.

Chronicle 1.0 development adds the first social features on top of the 0.9 account foundation: username search, incoming and outgoing friend requests, friend lists, removing friends, and blocking/unblocking users. These features require sign-in. The game library, launching, playtime, backups, and Steam integration remain local and continue to work in guest mode. Direct messages, online presence, and cloud synchronization are still planned follow-up milestones.

For the six-digit password recovery flow, set the Supabase Auth **Reset Password** email template to include `{{ .Token }}` (for example: `Your Chronicle recovery code is {{ .Token }}`). The app then verifies this code with Auth and updates the password through the authenticated user endpoint. No service-role key is used.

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

1. Direct messages with realtime delivery and private conversation access.
2. Online presence and notifications.
3. Optional cloud sync for selected Chronicle profile and game metadata.
4. Improved recovery of interrupted game sessions, Steam playtime synchronization, themes, and localization.

## Credits

Developed by **RKC Studio**.
