from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
import zipfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, QThread, Signal, QFileInfo
from PySide6.QtGui import QImage, QPixmap
from chronicle_backend import ChronicleBackend

from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFileIconProvider, QFormLayout, QListWidgetItem,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QProgressDialog, QInputDialog, QPushButton, QScrollArea, QStackedWidget,
    QTextEdit, QTabWidget, QVBoxLayout, QWidget,
)

APP_NAME = "Chronicle"
STUDIO = "RKC Studio"
DATA_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / APP_NAME
LIBRARY_FILE = DATA_DIR / "library.json"
COVERS_DIR = DATA_DIR / "covers"
HISTORY_FILE = DATA_DIR / "launch_history.json"
SETTINGS_FILE = DATA_DIR / "settings.json"
CATEGORIES = ["Без категории", "Экшен", "Приключения", "RPG", "Стратегия", "Симулятор", "Хоррор", "Гонки", "Спорт", "Инди", "Другое"]


def load_library() -> list[dict[str, Any]]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not LIBRARY_FILE.exists():
        return []
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, list):
        return []
    games = []
    for item in data:
        if not isinstance(item, dict):
            continue
        game = dict(item)  # Preserve all fields from older library versions.
        for key, value in {"name": "Unknown game", "executable": "", "play_seconds": 0,
                           "added_at": 0, "description": "", "category": "Без категории",
                           "favorite": False, "cover": "", "last_played_at": 0,
                           "launch_count": 0, "launch_args": "", "working_directory": ""}.items():
            game.setdefault(key, value)
        games.append(game)
    return games


def save_library(games: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp = LIBRARY_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(games, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(LIBRARY_FILE)


def playtime(seconds: int) -> str:
    hours, remainder = divmod(max(0, int(seconds or 0)), 3600)
    minutes = remainder // 60
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"


def load_cover(path: str, width: int, height: int) -> QPixmap | None:
    file = Path(path).expanduser() if path else None
    if not file or not file.is_file():
        return None
    pixmap = QPixmap(str(file))
    if pixmap.isNull():
        return None
    return pixmap.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)


class GameArtworkWorker(QThread):
    cover_ready = Signal(str, str)

    def __init__(self, games: list[dict[str, Any]], parent=None):
        super().__init__(parent)
        self.games = [
            (str(game.get("steam_appid", "")).strip(), str(game.get("name", "game")))
            for game in games
            if str(game.get("steam_appid", "")).strip().isdigit()
            and not (game.get("cover") and Path(str(game.get("cover"))).is_file())
        ]

    def run(self):
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        steam_roots = []
        for variable, fallback in (
            ("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            ("PROGRAMFILES", r"C:\Program Files"),
            ("LOCALAPPDATA", str(Path.home() / "AppData/Local")),
        ):
            base = Path(os.environ.get(variable, fallback))
            steam_roots.extend((base / "Steam", base / "Programs" / "Steam"))
        local_cache_dirs = [root / "appcache" / "librarycache" for root in steam_roots]

        for app_id, _name in self.games:
            if self.isInterruptionRequested():
                break
            destination = COVERS_DIR / f"steam_{app_id}.jpg"
            if destination.is_file():
                self.cover_ready.emit(app_id, str(destination))
                continue

            # Prefer Steam's own downloaded artwork cache: no network required.
            cache_names = (
                f"{app_id}_library_600x900.jpg",
                f"{app_id}_library_600x900_2x.jpg",
                f"{app_id}_header.jpg",
                f"{app_id}_library_hero.jpg",
                f"{app_id}_library_capsule.jpg",
            )
            saved = False
            for cache_dir in local_cache_dirs:
                for cache_name in cache_names:
                    cached = cache_dir / cache_name
                    try:
                        if cached.is_file() and not QImage(str(cached)).isNull():
                            shutil.copy2(cached, destination)
                            saved = True
                            break
                    except OSError:
                        continue
                if saved:
                    break
            if saved:
                self.cover_ready.emit(app_id, str(destination))
                continue

            # Try current and legacy public Steam CDN paths.
            urls = (
                f"https://shared.steamstatic.com/store_item_assets/steam/apps/{app_id}/library_600x900.jpg",
                f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
                f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
                f"https://shared.steamstatic.com/store_item_assets/steam/apps/{app_id}/header.jpg",
                f"https://cdn.cloudflare.steamstatic.com/steam/apps/{app_id}/header.jpg",
                f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/header.jpg",
                f"https://shared.steamstatic.com/store_item_assets/steam/apps/{app_id}/capsule_616x353.jpg",
            )
            for url in urls:
                if self.isInterruptionRequested():
                    break
                try:
                    request = urllib.request.Request(
                        url, headers={"User-Agent": "Chronicle/0.8 (RKC Studio)"}
                    )
                    with urllib.request.urlopen(request, timeout=6) as response:
                        data = response.read(8 * 1024 * 1024 + 1)
                    if len(data) > 8 * 1024 * 1024:
                        continue
                    image = QImage.fromData(data)
                    if image.isNull() or image.width() < 80 or image.height() < 60:
                        continue
                    image.save(str(destination), "JPEG", quality=92)
                    self.cover_ready.emit(app_id, str(destination))
                    break
                except (OSError, urllib.error.URLError, TimeoutError):
                    continue



class GameEditDialog(QDialog):
    def __init__(self, game: dict[str, Any], categories: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Редактирование игры")
        self.setMinimumWidth(470)
        self.cover = str(game.get("cover", "") or "")
        self.cover_changed = False
        layout = QVBoxLayout(self)
        title = QLabel("Настройки игры")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)

        form = QFormLayout()
        self.name = QLineEdit(str(game.get("name", "")))
        self.category = QComboBox()
        self.category.setEditable(True)
        self.category.addItems(list(dict.fromkeys(CATEGORIES + categories)))
        self.category.setCurrentText(str(game.get("category", "Без категории")))
        self.description = QTextEdit(str(game.get("description", "")))
        self.description.setPlaceholderText("Краткое описание игры…")
        self.description.setFixedHeight(95)
        form.addRow("Название", self.name)
        form.addRow("Категория", self.category)
        form.addRow("Описание", self.description)
        layout.addLayout(form)

        cover_row = QHBoxLayout()
        self.cover_label = QLabel(Path(self.cover).name if self.cover else "Обложка не выбрана")
        self.cover_label.setObjectName("Muted")
        choose = QPushButton("Выбрать обложку…")
        clear = QPushButton("Убрать")
        choose.clicked.connect(self.choose_cover)
        clear.clicked.connect(self.clear_cover)
        cover_row.addWidget(self.cover_label, 1)
        cover_row.addWidget(choose)
        cover_row.addWidget(clear)
        layout.addLayout(cover_row)

        self.launch_args = QLineEdit(str(game.get("launch_args", "")))
        self.launch_args.setPlaceholderText('Например: -windowed -novid')
        self.working_directory = QLineEdit(str(game.get("working_directory", "")))
        self.working_directory.setPlaceholderText("По умолчанию — папка EXE")
        form.addRow("Аргументы запуска", self.launch_args)
        form.addRow("Рабочая папка", self.working_directory)

        self.favorite = QCheckBox("Добавить в избранное")
        self.favorite.setChecked(bool(game.get("favorite", False)))
        layout.addWidget(self.favorite)
        path_label = QLabel(str(game.get("executable", "")))
        path_label.setObjectName("Muted")
        path_label.setWordWrap(True)
        layout.addWidget(QLabel("Путь к EXE (не изменяется):"))
        layout.addWidget(path_label)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton("Отмена")
        cancel.setObjectName("SecondaryButton")
        save = QPushButton("Сохранить")
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    def choose_cover(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбери обложку", "", "Изображения (*.png *.jpg *.jpeg *.webp *.bmp)")
        if path:
            self.cover = path
            self.cover_changed = True
            self.cover_label.setText(Path(path).name)

    def clear_cover(self):
        self.cover = ""
        self.cover_changed = True
        self.cover_label.setText("Обложка не выбрана")

    def values(self):
        return {"name": self.name.text().strip() or "Unknown game",
                "category": self.category.currentText().strip() or "Без категории",
                "description": self.description.toPlainText().strip(),
                "favorite": self.favorite.isChecked(), "cover": self.cover,
                "launch_args": self.launch_args.text().strip(),
                "working_directory": self.working_directory.text().strip(),
                "cover_changed": self.cover_changed}


class GameDetailsDialog(QDialog):
    def __init__(self, game, play_callback, edit_callback, remove_callback, parent=None):
        super().__init__(parent)
        self.game = game
        self.play_callback = play_callback
        self.edit_callback = edit_callback
        self.remove_callback = remove_callback
        self.setWindowTitle(str(game.get("name", APP_NAME)))
        self.setMinimumWidth(510)
        layout = QVBoxLayout(self)
        cover = QLabel()
        cover.setObjectName("DetailCover")
        cover.setFixedHeight(210)
        cover.setAlignment(Qt.AlignCenter)
        pixmap = load_cover(str(game.get("cover", "")), 490, 210)
        cover.setPixmap(pixmap) if pixmap else cover.setText("CHRONICLE")
        layout.addWidget(cover)
        title = QLabel(str(game.get("name", "Unknown game")))
        title.setObjectName("DialogTitle")
        title.setWordWrap(True)
        layout.addWidget(title)
        category = QLabel(str(game.get("category", "Без категории")))
        category.setObjectName("Muted")
        layout.addWidget(category)
        description = QLabel(str(game.get("description", "")) or "Описание пока не добавлено.")
        description.setWordWrap(True)
        layout.addWidget(description)
        info = QLabel(f"Наиграно: {playtime(game.get('play_seconds', 0))}\nПуть: {game.get('executable', '')}")
        info.setObjectName("Muted")
        info.setWordWrap(True)
        layout.addWidget(info)
        buttons = QHBoxLayout()
        edit = QPushButton("Редактировать")
        edit.setObjectName("SecondaryButton")
        close = QPushButton("Закрыть")
        close.setObjectName("SecondaryButton")
        remove = QPushButton("Убрать из библиотеки")
        remove.setObjectName("SecondaryButton")
        play = QPushButton("▶  Играть")
        edit.clicked.connect(self.edit_game)
        remove.clicked.connect(self.remove_game)
        close.clicked.connect(self.accept)
        play.clicked.connect(lambda: self.play_callback(self.game))
        buttons.addWidget(edit)
        buttons.addWidget(remove)
        buttons.addStretch()
        buttons.addWidget(close)
        buttons.addWidget(play)
        layout.addLayout(buttons)

    def edit_game(self):
        self.edit_callback(self.game)
        self.accept()

    def remove_game(self):
        if self.remove_callback(self.game):
            self.accept()


class GameCard(QFrame):
    def __init__(self, game, play_callback, details_callback, favorite_callback):
        super().__init__()
        self.setObjectName("GameCard")
        self.setFixedWidth(270)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 12)
        layout.setSpacing(8)
        cover = QLabel()
        cover.setObjectName("CardCover")
        cover.setFixedSize(248, 132)
        cover.setAlignment(Qt.AlignCenter)
        pixmap = load_cover(str(game.get("cover", "")), 248, 132)
        if pixmap:
            x, y = max(0, (pixmap.width() - 248) // 2), max(0, (pixmap.height() - 132) // 2)
            cover.setPixmap(pixmap.copy(x, y, 248, 132))
        else:
            cover.setText("CHRONICLE")
        layout.addWidget(cover)
        title_row = QHBoxLayout()
        icon_label = QLabel()
        icon_label.setFixedSize(32, 32)
        executable = str(game.get("executable", "") or "")
        if executable and Path(executable).is_file():
            file_icon = QFileIconProvider().icon(QFileInfo(executable))
            icon_label.setPixmap(file_icon.pixmap(28, 28))
        title_row.addWidget(icon_label)
        title = QLabel(str(game.get("name", "Unknown game")))
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        title.setMinimumHeight(40)
        favorite = QPushButton("★" if game.get("favorite") else "☆")
        favorite.setObjectName("FavoriteButton")
        favorite.setFixedSize(34, 32)
        favorite.setToolTip("Убрать из избранного" if game.get("favorite") else "В избранное")
        favorite.clicked.connect(lambda: favorite_callback(game))
        title_row.addWidget(title, 1)
        title_row.addWidget(favorite)
        layout.addLayout(title_row)
        meta = QLabel(f"{game.get('category', 'Без категории')}  ·  {playtime(game.get('play_seconds', 0))}")
        meta.setObjectName("Muted")
        layout.addWidget(meta)
        actions = QHBoxLayout()
        details = QPushButton("Подробнее")
        details.setObjectName("SecondaryButton")
        play = QPushButton("▶  Играть")
        details.clicked.connect(lambda: details_callback(game))
        play.clicked.connect(lambda: play_callback(game))
        actions.addWidget(details)
        actions.addWidget(play)
        layout.addLayout(actions)



class GameDiscoveryDialog(QDialog):
    SKIP_DIRS = {
        "$recycle.bin", "system volume information", "windows", "program files",
        "program files (x86)", "programdata", "appdata", "temp", "tmp",
        "node_modules", ".git", "__pycache__", "cache", "caches",
        "crashdumps", "recycle.bin"
    }
    SKIP_EXE_NAMES = {
        "unins000.exe", "uninstall.exe", "uninstaller.exe", "setup.exe",
        "install.exe", "vc_redist.x64.exe", "vc_redist.x86.exe",
        "dxsetup.exe", "crashreporter.exe", "reporter.exe"
    }

    def __init__(self, existing_paths: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Поиск игр — Chronicle")
        self.setMinimumSize(720, 560)
        self.existing_paths = {str(Path(p).resolve()).casefold() for p in existing_paths if p}
        self.roots = []
        self.found_paths = []
        layout = QVBoxLayout(self)

        title = QLabel("Обнаружение игр")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        note = QLabel(
            "По умолчанию Chronicle ищет игры на D:. Добавляй отдельные папки с C: "
            "или других дисков вручную. Системные каталоги пропускаются. "
            "Найденные EXE не добавляются автоматически — сначала проверь список."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)

        roots_row = QHBoxLayout()
        roots_row.addWidget(QLabel("Папки для поиска:"))
        roots_row.addStretch()
        add_root = QPushButton("Добавить папку…")
        remove_root = QPushButton("Убрать выбранную")
        remove_root.setObjectName("SecondaryButton")
        roots_row.addWidget(add_root)
        roots_row.addWidget(remove_root)
        layout.addLayout(roots_row)
        self.roots_list = QListWidget()
        self.roots_list.setMaximumHeight(105)
        layout.addWidget(self.roots_list)
        add_root.clicked.connect(self.add_root)
        remove_root.clicked.connect(self.remove_root)

        scan_row = QHBoxLayout()
        self.scan_button = QPushButton("⌕  Сканировать")
        self.scan_status = QLabel("Готов к поиску.")
        self.scan_status.setObjectName("Muted")
        scan_row.addWidget(self.scan_button)
        scan_row.addWidget(self.scan_status, 1)
        layout.addLayout(scan_row)
        self.results = QListWidget()
        layout.addWidget(self.results, 1)
        self.scan_button.clicked.connect(self.scan)

        buttons = QHBoxLayout()
        select_all = QPushButton("Выбрать все")
        select_none = QPushButton("Снять выбор")
        select_all.setObjectName("SecondaryButton")
        select_none.setObjectName("SecondaryButton")
        cancel = QPushButton("Закрыть")
        add_selected = QPushButton("Добавить выбранные")
        buttons.addWidget(select_all)
        buttons.addWidget(select_none)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(add_selected)
        layout.addLayout(buttons)
        select_all.clicked.connect(lambda: self.set_all_checked(True))
        select_none.clicked.connect(lambda: self.set_all_checked(False))
        cancel.clicked.connect(self.reject)
        add_selected.clicked.connect(self.accept_selected)

        default_root = Path("D:/")
        if default_root.is_dir():
            self.add_root_path(default_root)

    def add_root_path(self, path: Path):
        try:
            resolved = path.expanduser().resolve()
        except OSError:
            return
        if not resolved.is_dir():
            return
        key = str(resolved).casefold()
        if any(str(root).casefold() == key for root in self.roots):
            return
        self.roots.append(resolved)
        self.roots_list.addItem(str(resolved))

    def add_root(self):
        path = QFileDialog.getExistingDirectory(self, "Выбери папку для поиска игр", "C:/")
        if path:
            self.add_root_path(Path(path))

    def remove_root(self):
        row = self.roots_list.currentRow()
        if row >= 0:
            self.roots_list.takeItem(row)
            del self.roots[row]

    def scan(self):
        if not self.roots:
            QMessageBox.information(self, APP_NAME, "Сначала добавь папку для поиска.")
            return
        self.scan_button.setEnabled(False)
        self.results.clear()
        self.found_paths = []
        scanned = 0
        skipped = 0
        candidates = []
        cancelled = False
        progress = QProgressDialog("Поиск исполняемых файлов…", "Отмена", 0, 0, self)
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        progress.show()
        self.scan_status.setText("Идёт поиск…")
        QApplication.processEvents()
        try:
            for root in self.roots:
                for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
                    dirs[:] = [
                        name for name in dirs
                        if name.casefold() not in self.SKIP_DIRS
                        and not name.startswith(".")
                    ]
                    scanned += 1
                    if scanned % 25 == 0:
                        self.scan_status.setText(f"Проверено папок: {scanned:,} · найдено EXE: {len(candidates)}")
                        QApplication.processEvents()
                        if progress.wasCanceled():
                            cancelled = True
                            break
                    for filename in files:
                        if not filename.lower().endswith(".exe"):
                            continue
                        if filename.casefold() in self.SKIP_EXE_NAMES:
                            skipped += 1
                            continue
                        full_path = Path(current) / filename
                        try:
                            if full_path.stat().st_size < 256 * 1024:
                                skipped += 1
                                continue
                            resolved = str(full_path.resolve())
                        except OSError:
                            skipped += 1
                            continue
                        if resolved.casefold() in self.existing_paths:
                            skipped += 1
                            continue
                        candidates.append(resolved)
                        if len(candidates) >= 500:
                            break
                    if len(candidates) >= 500:
                        break
                if len(candidates) >= 500 or cancelled:
                    break
        except (OSError, PermissionError) as error:
            self.scan_status.setText(f"Поиск прерван: {error}")
        finally:
            progress.close()
            self.scan_button.setEnabled(True)

        self.found_paths = sorted(set(candidates), key=lambda value: value.casefold())
        for path in self.found_paths:
            item = QListWidgetItem(f"{Path(path).parent.name}  —  {Path(path).name}\n{path}")
            item.setData(Qt.UserRole, path)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.results.addItem(item)
        suffix = " (показаны первые 500)" if len(candidates) >= 500 else ""
        state = "Поиск отменён. " if cancelled else ""
        self.scan_status.setText(
            f"{state}Найдено: {len(self.found_paths)} · пропущено: {skipped} · проверено папок: {scanned}{suffix}"
        )
        if not self.found_paths:
            self.scan_status.setText("Подходящие EXE не найдены. Можно добавить папку на C: или выбрать её вручную.")

    def set_all_checked(self, checked: bool):
        state = Qt.Checked if checked else Qt.Unchecked
        for index in range(self.results.count()):
            self.results.item(index).setCheckState(state)

    def accept_selected(self):
        selected = [
            self.results.item(index).data(Qt.UserRole)
            for index in range(self.results.count())
            if self.results.item(index).checkState() == Qt.Checked
        ]
        self.selected_paths = selected
        self.accept()


def discover_steam_games() -> list[dict[str, str]]:
    """Read installed Steam app manifests without scanning game folders."""
    candidates = []
    program_files = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    program_files_64 = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    local_app_data = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
    candidates.extend([
        program_files / "Steam",
        program_files_64 / "Steam",
        local_app_data / "Programs" / "Steam",
    ])

    steam_roots = []
    seen = set()
    for root in candidates:
        try:
            key = str(root.resolve()).casefold()
        except OSError:
            continue
        if root.is_dir() and key not in seen:
            steam_roots.append(root)
            seen.add(key)

    libraries = []
    for root in steam_roots:
        libraries.append(root)
        vdf = root / "steamapps" / "libraryfolders.vdf"
        try:
            content = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for raw_path in re.findall(r'"path"\s*"([^"]+)"', content, flags=re.IGNORECASE):
            library = Path(raw_path.replace("\\\\", "\\"))
            try:
                key = str(library.resolve()).casefold()
            except OSError:
                continue
            if library.is_dir() and key not in seen:
                libraries.append(library)
                seen.add(key)

    found = []
    app_ids = set()
    for library in libraries:
        manifests = library / "steamapps"
        if not manifests.is_dir():
            continue
        try:
            files = list(manifests.glob("appmanifest_*.acf"))
        except OSError:
            continue
        for manifest in files:
            try:
                content = manifest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            app_id = re.search(r'"appid"\s*"(\d+)"', content, re.IGNORECASE)
            name = re.search(r'"name"\s*"([^"]+)"', content, re.IGNORECASE)
            install_dir = re.search(r'"installdir"\s*"([^"]+)"', content, re.IGNORECASE)
            if not app_id or not name or not install_dir:
                continue
            app_id = app_id.group(1)
            if app_id in app_ids:
                continue
            app_ids.add(app_id)
            game_dir = manifests / "common" / install_dir.group(1)
            found.append({
                "steam_appid": app_id,
                "name": name.group(1),
                "install_dir": str(game_dir),
            })
    return sorted(found, key=lambda item: item["name"].casefold())


class SteamDiscoveryDialog(QDialog):
    def __init__(self, games: list[dict[str, str]], existing_ids: set[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Импорт игр Steam — Chronicle")
        self.setMinimumSize(650, 520)
        self.selected_games = []
        layout = QVBoxLayout(self)
        title = QLabel("Найденные игры Steam")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        note = QLabel(
            "Chronicle читает локальные манифесты Steam. Игры будут запускаться через Steam "
            "по AppID, а не через найденный EXE. Файлы игр не изменяются."
        )
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.results = QListWidget()
        layout.addWidget(self.results, 1)
        available = [game for game in games if game["steam_appid"] not in existing_ids]
        for game in available:
            item = QListWidgetItem(f'{game["name"]}  ·  AppID {game["steam_appid"]}')
            item.setData(Qt.UserRole, game)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked)
            self.results.addItem(item)
        if not available:
            self.results.addItem("Новых установленных игр Steam не найдено.")
        buttons = QHBoxLayout()
        select_all = QPushButton("Выбрать все")
        select_none = QPushButton("Снять выбор")
        close = QPushButton("Закрыть")
        add = QPushButton("Добавить выбранные")
        select_all.setObjectName("SecondaryButton")
        select_none.setObjectName("SecondaryButton")
        buttons.addWidget(select_all)
        buttons.addWidget(select_none)
        buttons.addStretch()
        buttons.addWidget(close)
        buttons.addWidget(add)
        layout.addLayout(buttons)
        select_all.clicked.connect(lambda: self.set_all_checked(True))
        select_none.clicked.connect(lambda: self.set_all_checked(False))
        close.clicked.connect(self.reject)
        add.clicked.connect(self.accept_selected)

    def set_all_checked(self, checked: bool):
        for index in range(self.results.count()):
            item = self.results.item(index)
            if item.flags() & Qt.ItemIsUserCheckable:
                item.setCheckState(Qt.Checked if checked else Qt.Unchecked)

    def accept_selected(self):
        self.selected_games = [
            self.results.item(index).data(Qt.UserRole)
            for index in range(self.results.count())
            if self.results.item(index).flags() & Qt.ItemIsUserCheckable
            and self.results.item(index).checkState() == Qt.Checked
        ]
        self.accept()




class BackendTask(QThread):
    completed = Signal(bool, object)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            self.completed.emit(True, self.operation())
        except Exception as error:
            self.completed.emit(False, str(error))


class AccountDialog(QDialog):
    def __init__(self, backend: ChronicleBackend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.worker = None
        self.setWindowTitle("Аккаунт Chronicle")
        self.setMinimumWidth(470)
        self.setModal(True)

        layout = QVBoxLayout(self)
        title = QLabel("Аккаунт Chronicle")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        self.status = QLabel()
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        form = QFormLayout()
        self.email = QLineEdit()
        self.email.setPlaceholderText("name@example.com")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Не менее 6 символов")
        self.username = QLineEdit()
        self.username.setPlaceholderText("Например, Player_01")
        self.display_name = QLineEdit()
        self.display_name.setPlaceholderText("Как тебя показывать")
        self.bio = QTextEdit()
        self.bio.setPlaceholderText("Немного о себе")
        self.bio.setFixedHeight(72)
        self.status_text = QLineEdit()
        self.status_text.setPlaceholderText("Статус")
        form.addRow("Электронная почта", self.email)
        form.addRow("Пароль", self.password)
        form.addRow("Никнейм", self.username)
        form.addRow("Отображаемое имя", self.display_name)
        form.addRow("О себе", self.bio)
        form.addRow("Статус", self.status_text)
        self.password_label = form.labelForField(self.password)
        self.bio_label = form.labelForField(self.bio)
        self.status_text_label = form.labelForField(self.status_text)
        layout.addLayout(form)

        actions = QHBoxLayout()
        self.login_button = QPushButton("Войти")
        self.signup_button = QPushButton("Создать аккаунт")
        self.reset_button = QPushButton("Забыли пароль?")
        self.reset_button.setObjectName("SecondaryButton")
        self.save_button = QPushButton("Сохранить профиль")
        self.logout_button = QPushButton("Выйти")
        self.logout_button.setObjectName("SecondaryButton")
        self.close_button = QPushButton("Закрыть")
        self.close_button.setObjectName("SecondaryButton")
        actions.addWidget(self.login_button)
        actions.addWidget(self.signup_button)
        actions.addWidget(self.reset_button)
        actions.addWidget(self.save_button)
        actions.addWidget(self.logout_button)
        actions.addStretch()
        actions.addWidget(self.close_button)
        layout.addLayout(actions)

        self.login_button.clicked.connect(self.sign_in)
        self.signup_button.clicked.connect(self.sign_up)
        self.reset_button.clicked.connect(self.request_password_reset)
        self.save_button.clicked.connect(self.save_profile)
        self.logout_button.clicked.connect(self.sign_out)
        self.close_button.clicked.connect(self.accept)
        self._show_account_state()

    def _show_account_state(self):
        authenticated = self.backend.is_authenticated
        profile = self.backend.profile or {}
        self.email.setText(self.backend.email if authenticated else self.email.text())
        self.email.setReadOnly(authenticated)
        self.password.setVisible(not authenticated)
        if self.password_label:
            self.password_label.setVisible(not authenticated)
        self.username.setText(str(profile.get("username", "")))
        self.display_name.setText(str(profile.get("display_name", "")))
        self.bio.setPlainText(str(profile.get("bio", "")))
        self.status_text.setText(str(profile.get("status_text", "")))
        self.username.setVisible(True)
        self.display_name.setVisible(True)
        self.bio.setVisible(authenticated)
        self.status_text.setVisible(authenticated)
        if self.bio_label:
            self.bio_label.setVisible(authenticated)
        if self.status_text_label:
            self.status_text_label.setVisible(authenticated)
        self.login_button.setVisible(not authenticated)
        self.signup_button.setVisible(not authenticated)
        self.reset_button.setVisible(not authenticated)
        self.save_button.setVisible(authenticated)
        self.logout_button.setVisible(authenticated)
        if authenticated:
            self.status.setText(
                f"Выполнен вход: {self.backend.email or 'аккаунт Chronicle'}. "
                "Профиль Chronicle и список друзей уже доступны. Личные сообщения и онлайн-статус появятся в следующих этапах 1.0."
            )
        else:
            self.status.setText(
                "Гостевой режим активен. Вход необязателен: игры, библиотека и статистика "
                "работают локально. Аккаунт сейчас нужен для профиля Chronicle и будущих социальных функций."
            )

    def _start(self, operation, on_success):
        if self.worker is not None and self.worker.isRunning():
            return
        self._set_busy(True)
        self.worker = BackendTask(operation, self)
        self.worker.completed.connect(lambda ok, result: self._finish_task(ok, result, on_success))
        self.worker.start()

    def _set_busy(self, busy: bool):
        for button in (
            self.login_button, self.signup_button, self.reset_button, self.save_button,
            self.logout_button, self.close_button,
        ):
            button.setEnabled(not busy)
        self.status.setText("Связываемся с Chronicle Backend…" if busy else self.status.text())

    def _finish_task(self, ok: bool, result: object, on_success):
        self._set_busy(False)
        if not ok:
            error_text = str(result)
            if "already registered" in error_text.lower() or "already been registered" in error_text.lower():
                QMessageBox.information(
                    self, "Аккаунт уже существует",
                    "Эта почта уже зарегистрирована. Не нужно создавать аккаунт заново. "
                    "Нажми «Забыли пароль?», чтобы получить письмо и задать новый пароль."
                )
            else:
                QMessageBox.warning(self, "Chronicle Backend", error_text)
            self._show_account_state()
            return
        on_success(result)

    def sign_in(self):
        email = self.email.text().strip()
        password = self.password.text()
        if not email or not password:
            QMessageBox.information(self, "Аккаунт Chronicle", "Введи электронную почту и пароль.")
            return

        def done(_result):
            self.password.clear()
            self._show_account_state()
            QMessageBox.information(self, "Chronicle", "Вход выполнен. Сессия сохранена защищённо.")
        self._start(lambda: self.backend.sign_in(email, password), done)

    def request_password_reset(self):
        email = self.email.text().strip()
        if not email:
            QMessageBox.information(
                self, "Восстановление пароля",
                "Сначала введи электронную почту, на которую зарегистрирован аккаунт."
            )
            self.email.setFocus()
            return

        def done(_result):
            QMessageBox.information(
                self, "Проверь почту",
                "Если аккаунт с таким адресом существует, Chronicle отправил письмо "
                "с шестизначным кодом восстановления. Введи этот код в следующем окне. "
                "Если письма нет, проверь папку «Спам»."
            )
            code, accepted = QInputDialog.getText(
                self, "Код восстановления",
                "Введи шестизначный код из письма:"
            )
            if not accepted:
                return
            new_password, accepted = QInputDialog.getText(
                self, "Новый пароль",
                "Придумай новый пароль (не менее 6 символов):",
                QLineEdit.Password,
            )
            if not accepted:
                return
            confirm_password, accepted = QInputDialog.getText(
                self, "Подтверждение пароля",
                "Повтори новый пароль:",
                QLineEdit.Password,
            )
            if not accepted:
                return
            if new_password != confirm_password:
                QMessageBox.warning(self, "Восстановление пароля", "Пароли не совпадают. Запусти восстановление ещё раз.")
                return
            if len(new_password) < 6:
                QMessageBox.warning(self, "Восстановление пароля", "Пароль должен содержать не менее 6 символов.")
                return

            def reset_done(_result):
                self.password.clear()
                self._show_account_state()
                QMessageBox.information(
                    self, "Пароль изменён",
                    "Пароль успешно изменён. Ты уже вошёл в Chronicle; сессия сохранена защищённо."
                )

            self._start(
                lambda: self.backend.complete_password_reset(email, code, new_password),
                reset_done,
            )

        self._start(
            lambda: self.backend.request_password_reset(email),
            done,
        )

    def sign_up(self):
        email = self.email.text().strip()
        password = self.password.text()
        username = self.username.text().strip()
        display_name = self.display_name.text().strip()
        if not email or not password:
            QMessageBox.information(self, "Аккаунт Chronicle", "Введи электронную почту и пароль.")
            return
        if len(password) < 6:
            QMessageBox.information(self, "Аккаунт Chronicle", "Пароль должен содержать не менее 6 символов.")
            return
        if username and not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
            QMessageBox.information(
                self, "Аккаунт Chronicle",
                "Никнейм: 3–24 символа, только латиница, цифры и _."
            )
            return

        def done(result):
            if self.backend.is_authenticated:
                self.password.clear()
                self._show_account_state()
                QMessageBox.information(self, "Chronicle", "Аккаунт создан. Добро пожаловать!")
            else:
                self.status.setText(
                    "Запрос регистрации отправлен. Проверь почту и подтверди адрес, "
                    "затем вернись сюда и войди."
                )
                QMessageBox.information(
                    self, "Chronicle",
                    "Регистрация отправлена. Если подтверждение почты включено, сначала "
                    "подтверди адрес из письма, затем выполни вход."
                )
        self._start(
            lambda: self.backend.sign_up(email, password, username, display_name),
            done,
        )

    def save_profile(self):
        username = self.username.text().strip()
        display_name = self.display_name.text().strip()
        bio = self.bio.toPlainText()
        status_text = self.status_text.text()
        self._start(
            lambda: self.backend.update_profile(username, display_name, bio, status_text),
            lambda _result: (
                self._show_account_state(),
                QMessageBox.information(self, "Chronicle", "Профиль сохранён."),
            ),
        )

    def sign_out(self):
        self._start(
            self.backend.sign_out,
            lambda _result: (
                self._show_account_state(),
                QMessageBox.information(
                    self, "Chronicle", "Выход выполнен. Chronicle продолжает работать в гостевом режиме."
                ),
            ),
        )

    def closeEvent(self, event):
        if self.worker is not None and self.worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)




class FriendsDialog(QDialog):
    def __init__(self, backend: ChronicleBackend, parent=None):
        super().__init__(parent)
        self.backend = backend
        self.worker = None
        self.social_data = {"friends": [], "incoming": [], "outgoing": [], "blocked": []}
        self.setWindowTitle("Друзья — Chronicle")
        self.setMinimumSize(760, 590)
        layout = QVBoxLayout(self)
        title = QLabel("Социальная сеть Chronicle")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        self.status = QLabel("Загружаем список друзей…")
        self.status.setObjectName("Muted")
        layout.addWidget(self.status)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        friends_page = QWidget()
        friends_layout = QVBoxLayout(friends_page)
        self.friends_list = QListWidget()
        friends_layout.addWidget(self.friends_list, 1)
        friend_actions = QHBoxLayout()
        self.remove_button = QPushButton("Удалить из друзей")
        self.remove_button.setObjectName("SecondaryButton")
        self.block_friend_button = QPushButton("Заблокировать")
        self.block_friend_button.setObjectName("SecondaryButton")
        friend_actions.addWidget(self.remove_button)
        friend_actions.addWidget(self.block_friend_button)
        friend_actions.addStretch()
        friends_layout.addLayout(friend_actions)
        self.tabs.addTab(friends_page, "Друзья")

        incoming_page = QWidget()
        incoming_layout = QVBoxLayout(incoming_page)
        self.incoming_list = QListWidget()
        incoming_layout.addWidget(self.incoming_list, 1)
        incoming_actions = QHBoxLayout()
        self.accept_button = QPushButton("Принять")
        self.reject_button = QPushButton("Отклонить")
        self.reject_button.setObjectName("SecondaryButton")
        incoming_actions.addWidget(self.accept_button)
        incoming_actions.addWidget(self.reject_button)
        incoming_actions.addStretch()
        incoming_layout.addLayout(incoming_actions)
        self.tabs.addTab(incoming_page, "Входящие")

        outgoing_page = QWidget()
        outgoing_layout = QVBoxLayout(outgoing_page)
        self.outgoing_list = QListWidget()
        outgoing_layout.addWidget(self.outgoing_list, 1)
        self.cancel_request_button = QPushButton("Отменить заявку")
        self.cancel_request_button.setObjectName("SecondaryButton")
        outgoing_layout.addWidget(self.cancel_request_button, 0, Qt.AlignRight)
        self.tabs.addTab(outgoing_page, "Исходящие")

        search_page = QWidget()
        search_layout = QVBoxLayout(search_page)
        search_row = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Найти по никнейму…")
        self.search_button = QPushButton("Найти")
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(self.search_button)
        search_layout.addLayout(search_row)
        self.search_results = QListWidget()
        search_layout.addWidget(self.search_results, 1)
        self.add_button = QPushButton("Отправить заявку")
        search_layout.addWidget(self.add_button, 0, Qt.AlignRight)
        self.tabs.addTab(search_page, "Поиск")

        blocked_page = QWidget()
        blocked_layout = QVBoxLayout(blocked_page)
        self.blocked_list = QListWidget()
        blocked_layout.addWidget(self.blocked_list, 1)
        self.unblock_button = QPushButton("Разблокировать")
        self.unblock_button.setObjectName("SecondaryButton")
        blocked_layout.addWidget(self.unblock_button, 0, Qt.AlignRight)
        self.tabs.addTab(blocked_page, "Заблокированные")

        footer = QHBoxLayout()
        self.refresh_button = QPushButton("Обновить")
        self.refresh_button.setObjectName("SecondaryButton")
        close_button = QPushButton("Закрыть")
        close_button.setObjectName("SecondaryButton")
        footer.addWidget(self.refresh_button)
        footer.addStretch()
        footer.addWidget(close_button)
        layout.addLayout(footer)

        self.refresh_button.clicked.connect(self.refresh)
        close_button.clicked.connect(self.accept)
        self.search_button.clicked.connect(self.search_users)
        self.search_input.returnPressed.connect(self.search_users)
        self.add_button.clicked.connect(self.add_selected_user)
        self.accept_button.clicked.connect(lambda: self.respond_selected(True))
        self.reject_button.clicked.connect(lambda: self.respond_selected(False))
        self.remove_button.clicked.connect(self.remove_selected_friend)
        self.cancel_request_button.clicked.connect(self.cancel_selected_request)
        self.block_friend_button.clicked.connect(self.block_selected_friend)
        self.unblock_button.clicked.connect(self.unblock_selected_user)
        self.refresh()

    @staticmethod
    def _label(profile):
        name = str(profile.get("display_name") or profile.get("username") or "Игрок")
        username = str(profile.get("username") or "")
        status = str(profile.get("status_text") or "")
        line = f"{name}  ·  @{username}" if username else name
        return f"{line} — {status}" if status else line

    def _fill(self, widget, rows, with_friendship=False):
        widget.clear()
        for row in rows:
            item = QListWidgetItem(self._label(row))
            item.setData(Qt.UserRole, row)
            widget.addItem(item)

    def _set_busy(self, busy, message=""):
        self.tabs.setEnabled(not busy)
        self.refresh_button.setEnabled(not busy)
        if message:
            self.status.setText(message)

    def _run(self, operation, on_success, message="Обращаемся к Chronicle Backend…"):
        if self.worker is not None and self.worker.isRunning():
            return
        self._set_busy(True, message)
        self.worker = BackendTask(operation, self)
        self.worker.completed.connect(
            lambda ok, result: self._finish(ok, result, on_success)
        )
        self.worker.start()

    def _finish(self, ok, result, on_success):
        self._set_busy(False)
        if not ok:
            self.status.setText("Не удалось выполнить действие.")
            QMessageBox.warning(self, "Chronicle", str(result))
            return
        on_success(result)

    def refresh(self):
        self._run(self.backend.get_social_data, self._show_social, "Обновляем друзей и заявки…")

    def _show_social(self, data):
        self.social_data = data
        self._fill(self.friends_list, data.get("friends", []))
        self._fill(self.incoming_list, data.get("incoming", []))
        self._fill(self.outgoing_list, data.get("outgoing", []))
        self._fill(self.blocked_list, data.get("blocked", []))
        self.status.setText(
            f"Друзей: {len(data.get('friends', []))} · "
            f"Входящих заявок: {len(data.get('incoming', []))} · "
            f"Исходящих: {len(data.get('outgoing', []))}"
        )

    def search_users(self):
        term = self.search_input.text().strip()
        if not term:
            QMessageBox.information(self, "Поиск", "Введи никнейм пользователя.")
            return
        def done(rows):
            self._fill(self.search_results, rows)
            self.status.setText(f"Найдено пользователей: {len(rows)}")
        self._run(lambda: self.backend.search_users(term), done, "Ищем пользователей…")

    def add_selected_user(self):
        item = self.search_results.currentItem()
        if item is None:
            QMessageBox.information(self, "Друзья", "Сначала выбери пользователя в результатах поиска.")
            return
        profile = item.data(Qt.UserRole) or {}
        user_id = str(profile.get("id") or "")
        self._run(
            lambda: self.backend.send_friend_request(user_id),
            lambda _result: self.refresh(),
            "Отправляем заявку…",
        )

    def respond_selected(self, accept):
        item = self.incoming_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Заявки", "Выбери входящую заявку.")
            return
        profile = item.data(Qt.UserRole) or {}
        match = next((r for r in self.social_data.get("incoming", [])
                      if r.get("id") == profile.get("id")), None)
        relation = next((r for r in self._raw_relations
                         if r.get("requester_id") == profile.get("id")), None) if hasattr(self, "_raw_relations") else None
        friendship_id = str(profile.get("friendship_id") or (relation or {}).get("id") or "")
        if not friendship_id:
            self.refresh()
            return
        self._run(
            lambda: self.backend.respond_friend_request(friendship_id, accept),
            lambda _result: self.refresh(),
            "Принимаем заявку…" if accept else "Отклоняем заявку…",
        )

    def remove_selected_friend(self):
        item = self.friends_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Друзья", "Выбери друга.")
            return
        profile = item.data(Qt.UserRole) or {}
        if QMessageBox.question(self, "Удалить друга", f"Удалить @{profile.get('username', '')} из друзей?") != QMessageBox.Yes:
            return
        friendship_id = str(profile.get("friendship_id") or "")
        self._run(
            lambda: self.backend.remove_friend(friendship_id),
            lambda _result: self.refresh(),
            "Удаляем из друзей…",
        )

    def cancel_selected_request(self):
        item = self.outgoing_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Заявки", "Выбери исходящую заявку.")
            return
        profile = item.data(Qt.UserRole) or {}
        friendship_id = str(profile.get("friendship_id") or "")
        self._run(
            lambda: self.backend.remove_friend(friendship_id),
            lambda _result: self.refresh(),
            "Отменяем заявку…",
        )

    def block_selected_friend(self):
        item = self.friends_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Блокировка", "Выбери пользователя.")
            return
        profile = item.data(Qt.UserRole) or {}
        user_id = str(profile.get("id") or "")
        if QMessageBox.question(self, "Заблокировать", f"Заблокировать @{profile.get('username', '')}?") != QMessageBox.Yes:
            return
        def action():
            self.backend.block_user(user_id)
            friendship_id = str(profile.get("friendship_id") or "")
            if friendship_id:
                self.backend.remove_friend(friendship_id)
        self._run(action, lambda _result: self.refresh(), "Блокируем пользователя…")

    def unblock_selected_user(self):
        item = self.blocked_list.currentItem()
        if item is None:
            QMessageBox.information(self, "Блокировка", "Выбери пользователя.")
            return
        profile = item.data(Qt.UserRole) or {}
        user_id = str(profile.get("id") or "")
        self._run(
            lambda: self.backend.unblock_user(user_id),
            lambda _result: self.refresh(),
            "Снимаем блокировку…",
        )


class ChronicleWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.games = load_library()
        self.backend = ChronicleBackend()
        self.backend_restore_worker = None
        self._closing_after_backend_restore = False
        self.current_processes: dict[str, tuple[subprocess.Popen, float, str]] = {}
        self.history = self.load_history()
        self.settings = self.load_settings()
        self.setWindowTitle(f"{APP_NAME} — {STUDIO}")
        self.resize(1240, 820)
        self.setMinimumSize(980, 650)
        self.build_ui()
        self.refresh_library()
        self.start_artwork_downloads()
        self.start_backend_session_restore()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.collect_finished_sessions)
        self.timer.start(1500)

    def build_ui(self):
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(225)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 22, 18, 18)
        brand = QLabel("CHRONICLE")
        brand.setObjectName("Brand")
        studio = QLabel("RKC STUDIO")
        studio.setObjectName("Muted")
        side.addWidget(brand)
        side.addWidget(studio)
        self.account_button = QPushButton("◉   Аккаунт · Гость")
        self.account_button.setObjectName("NavButton")
        self.account_button.clicked.connect(self.show_account_dialog)
        side.addWidget(self.account_button)
        self.social_button = QPushButton("♧   Друзья")
        self.social_button.setObjectName("NavButton")
        self.social_button.setEnabled(False)
        self.social_button.clicked.connect(self.show_friends_dialog)
        side.addWidget(self.social_button)
        side.addSpacing(24)
        self.nav_home = QPushButton("⌂   Главная")
        self.nav_library = QPushButton("▦   Библиотека")
        self.nav_stats = QPushButton("◷   Статистика")
        self.nav_history = QPushButton("▤   История запусков")
        for button in (self.nav_home, self.nav_library, self.nav_stats, self.nav_history):
            button.setObjectName("NavButton")
            side.addWidget(button)
        self.nav_history.clicked.connect(lambda: self.show_page(3, "История запусков"))
        side.addWidget(self.nav_history)
        side.addStretch()
        settings_button = QPushButton("⚙   Настройки")
        settings_button.setObjectName("NavButton")
        settings_button.clicked.connect(self.show_settings)
        side.addWidget(settings_button)
        discover = QPushButton("⌕   Найти игры")
        discover.clicked.connect(self.discover_games)
        side.addWidget(discover)
        steam_discover = QPushButton("▣   Найти игры Steam")
        steam_discover.clicked.connect(self.discover_steam_games)
        side.addWidget(steam_discover)
        add = QPushButton("+   Добавить вручную")
        add.clicked.connect(self.add_game)
        side.addWidget(add)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 26, 30, 24)
        header = QHBoxLayout()
        self.page_title = QLabel("Моя библиотека")
        self.page_title.setObjectName("PageTitle")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск игр…")
        self.search.setFixedWidth(245)
        self.search.textChanged.connect(self.refresh_library)
        header.addWidget(self.page_title)
        header.addStretch()
        header.addWidget(self.search)
        content_layout.addLayout(header)

        self.stack = QStackedWidget()
        self.home_page = self.build_home_page()
        self.library_page = self.build_library_page()
        self.stats_page = self.build_stats_page()
        self.history_page = self.build_history_page()
        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.stats_page)
        self.stack.addWidget(self.history_page)
        self.stack.setCurrentIndex(0)
        content_layout.addWidget(self.stack)
        root_layout.addWidget(sidebar)
        root_layout.addWidget(content)
        self.setCentralWidget(root)
        self.nav_home.clicked.connect(lambda: self.show_page(0, "Главная"))
        self.nav_library.clicked.connect(lambda: self.show_page(1, "Моя библиотека"))
        self.nav_stats.clicked.connect(lambda: self.show_page(2, "Статистика"))
        self.apply_styles()
        self.show_page(0, "Главная")

    def start_backend_session_restore(self):
        self.account_button.setEnabled(False)
        self.backend_restore_worker = BackendTask(self.backend.restore_session, self)
        self.backend_restore_worker.completed.connect(self.on_backend_session_restored)
        self.backend_restore_worker.start()

    def on_backend_session_restored(self, ok: bool, result: object):
        self.account_button.setEnabled(True)
        if ok and result:
            self.refresh_account_button()
        elif not ok:
            self.account_button.setToolTip(
                "Не удалось восстановить онлайн-сессию. Локальный гостевой режим доступен."
            )

    def finish_close_after_backend_restore(self, *_args):
        worker = self.backend_restore_worker
        if worker is not None and worker.isRunning():
            worker.wait()
        self.setEnabled(True)
        self.close()

    def refresh_account_button(self):
        if self.backend.is_authenticated:
            profile = self.backend.profile or {}
            label = str(profile.get("display_name") or profile.get("username") or self.backend.email)
            self.account_button.setText(f"◉   {label[:18]}")
            self.account_button.setToolTip(self.backend.email)
            self.social_button.setEnabled(True)
        else:
            self.account_button.setText("◉   Аккаунт · Гость")
            self.account_button.setToolTip("Вход необязателен. Локальная библиотека работает без аккаунта.")
            self.social_button.setEnabled(False)

    def show_friends_dialog(self):
        if not self.backend.is_authenticated:
            QMessageBox.information(self, "Друзья Chronicle", "Войди в аккаунт Chronicle, чтобы пользоваться друзьями.")
            self.show_account_dialog()
            return
        dialog = FriendsDialog(self.backend, self)
        dialog.exec()

    def show_account_dialog(self):
        dialog = AccountDialog(self.backend, self)
        dialog.exec()
        self.refresh_account_button()

    def build_library_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        filters = QHBoxLayout()
        self.count_label = QLabel()
        self.count_label.setObjectName("Muted")
        self.category_filter = QComboBox()
        self.category_filter.setMinimumWidth(170)
        self.category_filter.currentTextChanged.connect(self.refresh_library)
        self.sort_filter = QComboBox()
        self.sort_filter.addItem("Недавно добавленные", "added")
        self.sort_filter.addItem("По названию", "name")
        self.sort_filter.addItem("По времени игры", "playtime")
        self.sort_filter.currentIndexChanged.connect(self.refresh_library)
        self.favorites_only = QCheckBox("Только избранное")
        self.favorites_only.stateChanged.connect(self.refresh_library)
        filters.addWidget(self.count_label)
        filters.addStretch()
        filters.addWidget(QLabel("Категория"))
        filters.addWidget(self.category_filter)
        filters.addWidget(self.sort_filter)
        filters.addWidget(self.favorites_only)
        layout.addLayout(filters)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.cards_host = QWidget()
        self.cards_grid = QGridLayout(self.cards_host)
        self.cards_grid.setContentsMargins(0, 6, 8, 8)
        self.cards_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.cards_grid.setHorizontalSpacing(16)
        self.cards_grid.setVerticalSpacing(18)
        scroll.setWidget(self.cards_host)
        layout.addWidget(scroll)
        return page

    def build_home_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(18)

        hero = QFrame()
        hero.setObjectName("HeroPanel")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(26, 22, 26, 22)
        hero_layout.setSpacing(22)

        intro = QVBoxLayout()
        intro.setSpacing(10)
        eyebrow = QLabel("RKC STUDIO  /  GAME LIBRARY")
        eyebrow.setObjectName("Eyebrow")
        title = QLabel("Твои игры.\nТвоя история.")
        title.setObjectName("HeroTitle")
        subtitle = QLabel("Собери свою игровую коллекцию в одном месте.\nЗапускай игры и следи за своей историей.")
        subtitle.setObjectName("HeroSubtitle")
        subtitle.setWordWrap(True)
        intro.addWidget(eyebrow)
        intro.addWidget(title)
        intro.addWidget(subtitle)
        intro.addStretch()

        actions = QHBoxLayout()
        self.home_library_button = QPushButton("Открыть библиотеку")
        self.home_library_button.setObjectName("SecondaryButton")
        self.home_library_button.clicked.connect(lambda: self.show_page(1, "Моя библиотека"))
        self.home_play_button = QPushButton("▶  Играть снова")
        self.home_play_button.setEnabled(False)
        self.home_play_button.clicked.connect(self.launch_last_played)
        actions.addWidget(self.home_library_button)
        actions.addWidget(self.home_play_button)
        actions.addStretch()
        intro.addLayout(actions)
        hero_layout.addLayout(intro, 1)

        feature = QFrame()
        feature.setObjectName("FeaturedGame")
        feature.setFixedWidth(300)
        feature_layout = QVBoxLayout(feature)
        feature_layout.setContentsMargins(14, 12, 14, 14)
        feature_layout.setSpacing(7)
        feature_caption = QLabel("ТВОЯ ПОСЛЕДНЯЯ ИГРА")
        feature_caption.setObjectName("Eyebrow")
        self.home_feature_title = QLabel("Библиотека пока пуста")
        self.home_feature_title.setObjectName("FeaturedTitle")
        self.home_feature_title.setWordWrap(True)
        self.home_cover = QLabel("CHRONICLE")
        self.home_cover.setObjectName("HomeCover")
        self.home_cover.setFixedSize(270, 125)
        self.home_cover.setAlignment(Qt.AlignCenter)
        feature_layout.addWidget(feature_caption)
        feature_layout.addWidget(self.home_feature_title)
        feature_layout.addWidget(self.home_cover)
        hero_layout.addWidget(feature)
        layout.addWidget(hero)

        metrics = QHBoxLayout()
        metrics.setSpacing(12)

        def make_metric(caption):
            frame = QFrame()
            frame.setObjectName("MetricCard")
            metric_layout = QVBoxLayout(frame)
            metric_layout.setContentsMargins(16, 12, 16, 12)
            metric_layout.setSpacing(4)
            caption_label = QLabel(caption.upper())
            caption_label.setObjectName("Eyebrow")
            value_label = QLabel("0")
            value_label.setObjectName("MetricValue")
            metric_layout.addWidget(caption_label)
            metric_layout.addWidget(value_label)
            return frame, value_label

        card, self.home_games_value = make_metric("Игр в библиотеке")
        metrics.addWidget(card)
        card, self.home_time_value = make_metric("Общее время")
        metrics.addWidget(card)
        card, self.home_favorites_value = make_metric("Избранное")
        metrics.addWidget(card)
        layout.addLayout(metrics)

        section = QHBoxLayout()
        self.home_recent_title = QLabel("Недавно добавленные")
        self.home_recent_title.setObjectName("SectionTitle")
        self.home_recent_note = QLabel("")
        self.home_recent_note.setObjectName("Muted")
        section.addWidget(self.home_recent_title)
        section.addStretch()
        section.addWidget(self.home_recent_note)
        layout.addLayout(section)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.home_cards_host = QWidget()
        self.home_cards_grid = QGridLayout(self.home_cards_host)
        self.home_cards_grid.setContentsMargins(0, 2, 8, 8)
        self.home_cards_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.home_cards_grid.setHorizontalSpacing(14)
        self.home_cards_grid.setVerticalSpacing(14)
        scroll.setWidget(self.home_cards_host)
        layout.addWidget(scroll, 1)
        return page

    def build_stats_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 24, 0, 0)
        layout.setSpacing(18)

        intro = QLabel("Твоя игровая статистика")
        intro.setObjectName("SectionTitle")
        layout.addWidget(intro)

        cards = QHBoxLayout()
        cards.setSpacing(12)

        def make_stat(caption):
            frame = QFrame()
            frame.setObjectName("MetricCard")
            box = QVBoxLayout(frame)
            box.setContentsMargins(18, 15, 18, 15)
            box.setSpacing(5)
            name = QLabel(caption.upper())
            name.setObjectName("Eyebrow")
            value = QLabel("0")
            value.setObjectName("MetricValue")
            box.addWidget(name)
            box.addWidget(value)
            cards.addWidget(frame)
            return value

        self.stats_text = make_stat("Общее время")
        self.stats_games_value = make_stat("Игр в библиотеке")
        self.stats_launches_value = make_stat("Всего запусков")
        layout.addLayout(cards)

        self.stats_details = QLabel()
        self.stats_details.setObjectName("Muted")
        layout.addWidget(self.stats_details)

        top_title = QLabel("Больше всего времени")
        top_title.setObjectName("SectionTitle")
        layout.addWidget(top_title)
        self.stats_top_games = QListWidget()
        self.stats_top_games.setMinimumHeight(260)
        layout.addWidget(self.stats_top_games)
        layout.addStretch()
        return page

    def apply_styles(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #11151d; color: #e8edf7; font-family: Segoe UI; font-size: 14px; }
            #HeroPanel { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #202d43, stop:1 #182231); border: 1px solid #30415b; border-radius: 17px; }
            #FeaturedGame { background: #151d2a; border: 1px solid #34445d; border-radius: 12px; }
            #Eyebrow { color: #91a5c5; font-size: 10px; font-weight: 800; letter-spacing: 1.5px; }
            #HeroSubtitle { color: #aab8cd; font-size: 14px; }
            #FeaturedTitle { color: #f0f4fc; font-size: 16px; font-weight: 700; }
            #HomeCover { background: #26354b; color: #8193b0; border-radius: 8px; font-size: 18px; font-weight: 800; letter-spacing: 2px; }
            #MetricCard { background: #1b2330; border: 1px solid #2b3545; border-radius: 12px; }
            #MetricValue { color: #f2f5fc; font-size: 23px; font-weight: 750; }
            #SectionTitle { font-size: 19px; font-weight: 700; color: #edf2fb; }
            #NavButton[active="true"] { background: #293a59; color: #ffffff; border-left: 3px solid #6f96f8; padding-left: 9px; }
            #Sidebar { background: #171d28; border-right: 1px solid #252e3d; }
            #Brand { font-size: 25px; font-weight: 800; letter-spacing: 2px; color: #f3f6ff; }
            #PageTitle { font-size: 27px; font-weight: 700; }
            #HeroTitle { font-size: 30px; font-weight: 700; }
            #DialogTitle { font-size: 22px; font-weight: 700; }
            #Muted { color: #8995a8; }
            QPushButton { background: #557ee8; color: white; border: 0; border-radius: 8px; padding: 10px 13px; font-weight: 600; }
            QPushButton:hover { background: #6990f5; }
            QPushButton#SecondaryButton { background: #293447; color: #dce5f5; }
            QPushButton#SecondaryButton:hover { background: #35445c; }
            #NavButton { text-align: left; background: transparent; color: #b7c1d2; padding: 12px; }
            #NavButton:hover { background: #252e3d; color: white; }
            QLineEdit, QTextEdit, QComboBox { background: #1b2330; border: 1px solid #303b4d; border-radius: 8px; padding: 9px; color: #e8edf7; }
            QComboBox QAbstractItemView { background: #1b2330; selection-background-color: #354b75; }
            QCheckBox { spacing: 7px; color: #b7c1d2; }
            #GameCard { background: #1b2330; border: 1px solid #2b3545; border-radius: 12px; }
            #GameCard:hover { border: 1px solid #557ee8; }
            #CardCover { background: #252f40; color: #71809a; border-radius: 7px; font-size: 16px; font-weight: 800; letter-spacing: 2px; }
            #DetailCover { background: #252f40; color: #71809a; border-radius: 8px; font-size: 20px; font-weight: 800; }
            #CardTitle { font-size: 16px; font-weight: 700; }
            #FavoriteButton { background: #293447; color: #ffd166; padding: 0; font-size: 19px; }
            #FavoriteButton:hover { background: #35445c; }
            QListWidget { background: #1b2330; border: 1px solid #2b3545; border-radius: 10px; padding: 8px; }
            QListWidget::item { padding: 9px; }
        """)

    def show_page(self, index, title):
        self.stack.setCurrentIndex(index)
        self.page_title.setText(title)
        self.search.setVisible(index == 1)
        for page_index, button in enumerate((self.nav_home, self.nav_library, self.nav_stats, self.nav_history)):
            button.setProperty("active", page_index == index)
            button.style().unpolish(button)
            button.style().polish(button)
        if index == 1:
            self.refresh_library()
        elif index == 0:
            self.refresh_home()
        elif index == 2:
            self.refresh_stats()
        else:
            self.refresh_history()

    def refresh_library(self, *_args):
        if not hasattr(self, "cards_grid"):
            return
        while self.cards_grid.count():
            item = self.cards_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        current = self.category_filter.currentText() or "Все категории"
        categories = sorted({str(g.get("category", "Без категории") or "Без категории") for g in self.games}, key=str.casefold)
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("Все категории")
        self.category_filter.addItems(categories)
        index = self.category_filter.findText(current)
        self.category_filter.setCurrentIndex(index if index >= 0 else 0)
        self.category_filter.blockSignals(False)
        current = self.category_filter.currentText()

        query = self.search.text().casefold().strip()
        visible = []
        for game in self.games:
            searchable = " ".join(str(game.get(k, "")) for k in ("name", "category", "description")).casefold()
            if query and query not in searchable:
                continue
            if current != "Все категории" and game.get("category", "Без категории") != current:
                continue
            if self.favorites_only.isChecked() and not game.get("favorite", False):
                continue
            visible.append(game)
        mode = self.sort_filter.currentData()
        if mode == "name":
            visible.sort(key=lambda g: str(g.get("name", "")).casefold())
        elif mode == "playtime":
            visible.sort(key=lambda g: int(g.get("play_seconds", 0) or 0), reverse=True)
        else:
            visible.sort(key=lambda g: int(g.get("added_at", 0) or 0), reverse=True)
        self.count_label.setText(f"Показано {len(visible)} из {len(self.games)} игр")
        if not visible:
            empty = QLabel("Здесь пока пусто. Добавь игру или измени фильтры.")
            empty.setObjectName("Muted")
            empty.setMinimumWidth(560)
            empty.setAlignment(Qt.AlignCenter)
            self.cards_grid.addWidget(empty, 0, 0, 1, 3)
        else:
            for i, game in enumerate(visible):
                card = GameCard(game, self.launch_game, self.show_game_details, self.toggle_favorite)
                self.cards_grid.addWidget(card, i // 3, i % 3)
        self.refresh_home()
        self.refresh_stats()

    def refresh_home(self):
        if not hasattr(self, "home_cards_grid"):
            return

        while self.home_cards_grid.count():
            item = self.home_cards_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        total_seconds = sum(int(g.get("play_seconds", 0) or 0) for g in self.games)
        favorites = sum(1 for g in self.games if g.get("favorite", False))
        self.home_games_value.setText(str(len(self.games)))
        self.home_time_value.setText(playtime(total_seconds))
        self.home_favorites_value.setText(str(favorites))

        played = [g for g in self.games if int(g.get("last_played_at", 0) or 0) > 0]
        if played:
            featured = max(played, key=lambda g: int(g.get("last_played_at", 0) or 0))
            self.home_recent_title.setText("Недавно запускались")
        elif self.games:
            featured = max(self.games, key=lambda g: int(g.get("added_at", 0) or 0))
            self.home_recent_title.setText("Недавно добавленные")
        else:
            featured = None
            self.home_recent_title.setText("Твоя библиотека")

        if featured:
            self.home_feature_title.setText(str(featured.get("name", "Unknown game")))
            cover = load_cover(str(featured.get("cover", "")), 270, 125)
            if cover:
                self.home_cover.setPixmap(cover)
                self.home_cover.setText("")
            else:
                self.home_cover.setPixmap(QPixmap())
                self.home_cover.setText("CHRONICLE")
            self.home_play_button.setEnabled(True)
            self.home_recent_note.setText(f"{len(self.games)} игр в коллекции")
        else:
            self.home_feature_title.setText("Добавь первую игру")
            self.home_cover.setPixmap(QPixmap())
            self.home_cover.setText("CHRONICLE")
            self.home_play_button.setEnabled(False)
            self.home_recent_note.setText("Начни собирать коллекцию")

        recent = sorted(
            self.games,
            key=lambda g: int(g.get("last_played_at", 0) or g.get("added_at", 0) or 0),
            reverse=True
        )[:6]
        if not recent:
            empty = QLabel("Пока здесь пусто. Нажми «Добавить игру», чтобы создать свою библиотеку.")
            empty.setObjectName("Muted")
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignCenter)
            empty.setMinimumHeight(150)
            self.home_cards_grid.addWidget(empty, 0, 0, 1, 3)
        else:
            for index, game in enumerate(recent):
                card = GameCard(game, self.launch_game, self.show_game_details, self.toggle_favorite)
                self.home_cards_grid.addWidget(card, index // 3, index % 3)

    def build_history_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(12)
        intro = QLabel("Недавние игровые сессии")
        intro.setObjectName("SectionTitle")
        layout.addWidget(intro)
        self.history_list = QListWidget()
        layout.addWidget(self.history_list, 1)
        clear = QPushButton("Очистить историю")
        clear.setObjectName("SecondaryButton")
        clear.clicked.connect(self.clear_history)
        layout.addWidget(clear, 0, Qt.AlignRight)
        return page

    def load_history(self):
        try:
            data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
            return data[:500] if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def save_history(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps(self.history[:500], ensure_ascii=False, indent=2), encoding="utf-8")

    def load_settings(self):
        defaults = {"confirm_launch": False}
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                defaults.update(data)
        except (OSError, json.JSONDecodeError):
            pass
        return defaults

    def save_settings(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")

    def show_settings(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Настройки Chronicle")
        dialog.setMinimumWidth(440)
        layout = QVBoxLayout(dialog)
        title = QLabel("Настройки Chronicle")
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        confirm = QCheckBox("Спрашивать подтверждение перед запуском игры")
        confirm.setChecked(bool(self.settings.get("confirm_launch", False)))
        layout.addWidget(confirm)
        note = QLabel("Резервная копия включает библиотеку, статистику, историю запусков и обложки. Файлы самих игр не копируются.")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QHBoxLayout()
        export_button = QPushButton("Создать копию…")
        import_button = QPushButton("Восстановить…")
        close_button = QPushButton("Сохранить")
        export_button.setObjectName("SecondaryButton")
        import_button.setObjectName("SecondaryButton")
        buttons.addWidget(export_button)
        buttons.addWidget(import_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        export_button.clicked.connect(self.export_backup)
        import_button.clicked.connect(self.import_backup)
        close_button.clicked.connect(dialog.accept)
        if dialog.exec() == QDialog.Accepted:
            self.settings["confirm_launch"] = confirm.isChecked()
            self.save_settings()

    def export_backup(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить резервную копию", "Chronicle-backup.zip", "Архив ZIP (*.zip)")
        if not path:
            return
        try:
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                if LIBRARY_FILE.is_file():
                    archive.write(LIBRARY_FILE, "library.json")
                if HISTORY_FILE.is_file():
                    archive.write(HISTORY_FILE, "launch_history.json")
                if SETTINGS_FILE.is_file():
                    archive.write(SETTINGS_FILE, "settings.json")
                if COVERS_DIR.is_dir():
                    for cover in COVERS_DIR.rglob("*"):
                        if cover.is_file():
                            archive.write(cover, str(Path("covers") / cover.relative_to(COVERS_DIR)))
            QMessageBox.information(self, APP_NAME, "Резервная копия создана.")
        except (OSError, zipfile.BadZipFile) as error:
            QMessageBox.critical(self, APP_NAME, f"Не удалось создать копию:\\n{error}")

    def import_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбери резервную копию", "", "Архив ZIP (*.zip)")
        if not path:
            return
        answer = QMessageBox.question(self, APP_NAME, "Текущая библиотека, история и настройки будут заменены данными из копии. Продолжить?")
        if answer != QMessageBox.Yes:
            return
        allowed = {"library.json", "launch_history.json", "settings.json"}
        try:
            with zipfile.ZipFile(path, "r") as archive:
                names = archive.namelist()
                if not any(name in names for name in allowed):
                    raise ValueError("В архиве не найдены данные Chronicle.")
                for name in names:
                    normalized = Path(name)
                    if normalized.is_absolute() or ".." in normalized.parts:
                        raise ValueError("Архив содержит недопустимый путь.")
                    if name in allowed:
                        destination = DATA_DIR / name
                    elif normalized.parts and normalized.parts[0] == "covers" and len(normalized.parts) > 1:
                        destination = COVERS_DIR.joinpath(*normalized.parts[1:])
                    else:
                        continue
                    if name.endswith("/"):
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.read(name))
            self.games = load_library()
            self.history = self.load_history()
            self.settings = self.load_settings()
            self.refresh_library()
            self.refresh_history()
            QMessageBox.information(self, APP_NAME, "Данные Chronicle восстановлены.")
        except (OSError, ValueError, zipfile.BadZipFile, KeyError) as error:
            QMessageBox.critical(self, APP_NAME, f"Не удалось восстановить копию:\\n{error}")

    def refresh_history(self):
        if not hasattr(self, "history_list"):
            return
        self.history_list.clear()
        if not self.history:
            self.history_list.addItem("История появится после запуска игр.")
            return
        for entry in self.history[:200]:
            stamp = time.strftime("%d.%m.%Y %H:%M", time.localtime(int(entry.get("started_at", 0) or 0)))
            duration = playtime(entry.get("duration_seconds", 0)) if entry.get("duration_seconds") else "Сессия ещё не завершена"
            status = " · " + str(entry.get("status", "запущена"))
            self.history_list.addItem(f"{stamp}  ·  {entry.get('name', 'Unknown game')}  ·  {duration}{status}")

    def clear_history(self):
        answer = QMessageBox.question(self, APP_NAME, "Удалить всю историю запусков?")
        if answer == QMessageBox.Yes:
            self.history = []
            self.save_history()
            self.refresh_history()

    def refresh_stats(self):
        total = sum(int(g.get("play_seconds", 0) or 0) for g in self.games)
        favorites = sum(1 for g in self.games if g.get("favorite", False))
        launches = sum(int(g.get("launch_count", 0) or 0) for g in self.games)
        self.stats_text.setText(playtime(total))
        self.stats_games_value.setText(str(len(self.games)))
        self.stats_launches_value.setText(str(launches))
        self.stats_details.setText(f"В избранном: {favorites}  ·  Среднее время на игру: {playtime(total // len(self.games)) if self.games else '0 мин'}")
        self.stats_top_games.clear()
        ranking = sorted(self.games, key=lambda g: int(g.get("play_seconds", 0) or 0), reverse=True)[:8]
        if not ranking:
            self.stats_top_games.addItem("Статистика появится после добавления игр.")
        else:
            for index, game in enumerate(ranking, start=1):
                self.stats_top_games.addItem(
                    f"{index}.  {game.get('name', 'Unknown game')}   ·   {playtime(game.get('play_seconds', 0))}"
                )

    def launch_last_played(self):
        if not self.games:
            return
        played = [g for g in self.games if int(g.get("last_played_at", 0) or 0) > 0]
        candidates = played or self.games
        game = max(
            candidates,
            key=lambda g: int(g.get("last_played_at", 0) or g.get("added_at", 0) or 0)
        )
        self.launch_game(game)

    def discover_games(self):
        existing = {str(game.get("executable", "")) for game in self.games}
        dialog = GameDiscoveryDialog(existing, self)
        if dialog.exec() != QDialog.Accepted:
            return
        added = 0
        for path in getattr(dialog, "selected_paths", []):
            before = len(self.games)
            self.register_game(path, show_duplicate_message=False)
            if len(self.games) > before:
                added += 1
        self.refresh_library()
        QMessageBox.information(self, APP_NAME, f"Добавлено игр: {added}.")

    def start_artwork_downloads(self):
        worker = getattr(self, "artwork_worker", None)
        if worker is not None and worker.isRunning():
            return
        pending = [
            game for game in self.games
            if str(game.get("steam_appid", "")).strip().isdigit()
            and not (game.get("cover") and Path(str(game.get("cover"))).is_file())
        ]
        if not pending:
            return
        self.artwork_worker = GameArtworkWorker(pending, self)
        self.artwork_worker.cover_ready.connect(self.on_artwork_ready)
        self.artwork_worker.start()

    def on_artwork_ready(self, app_id: str, cover_path: str):
        for game in self.games:
            if str(game.get("steam_appid", "")) == app_id:
                if not game.get("cover") or not Path(str(game.get("cover"))).is_file():
                    game["cover"] = cover_path
                    save_library(self.games)
                    self.refresh_library()
                break

    def discover_steam_games(self):
        try:
            discovered = discover_steam_games()
        except Exception as error:
            QMessageBox.warning(self, APP_NAME, f"Не удалось прочитать библиотеки Steam:\\n{error}")
            return
        existing_ids = {str(game.get("steam_appid", "")) for game in self.games if game.get("steam_appid")}
        dialog = SteamDiscoveryDialog(discovered, existing_ids, self)
        if dialog.exec() != QDialog.Accepted:
            return
        added = 0
        for game in dialog.selected_games:
            if any(str(entry.get("steam_appid", "")) == game["steam_appid"] for entry in self.games):
                continue
            self.games.append({
                "name": game["name"],
                "executable": "",
                "steam_appid": game["steam_appid"],
                "steam_install_dir": game["install_dir"],
                "play_seconds": 0,
                "added_at": int(time.time()),
                "description": "Игра из библиотеки Steam.",
                "category": "Без категории",
                "favorite": False,
                "cover": "",
                "launch_args": "",
                "working_directory": "",
                "last_played_at": 0,
                "launch_count": 0,
            })
            added += 1
        if added:
            save_library(self.games)
            self.refresh_library()
            self.start_artwork_downloads()
        QMessageBox.information(self, APP_NAME, f"Добавлено игр Steam: {added}. Обложки будут загружаться в фоне.")

    def add_game(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбери исполняемый файл игры", "", "Программы (*.exe)")
        if path:
            self.register_game(path)

    def register_game(self, path, show_duplicate_message=True):
        executable = str(Path(path).resolve())
        if any(str(g.get("executable", "")).casefold() == executable.casefold() for g in self.games):
            if show_duplicate_message:
                QMessageBox.information(self, APP_NAME, "Эта игра уже есть в библиотеке.")
            return
        self.games.append({"name": Path(executable).parent.name or Path(executable).stem,
                           "executable": executable, "play_seconds": 0, "added_at": int(time.time()),
                           "description": "", "category": "Без категории", "favorite": False, "cover": "",
                           "launch_args": "", "working_directory": "", "last_played_at": 0, "launch_count": 0})
        save_library(self.games)
        self.refresh_library()

    def import_cover(self, source):
        source_path = Path(source).expanduser()
        if not source_path.is_file():
            return ""
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        destination = COVERS_DIR / f"{uuid.uuid4().hex}{source_path.suffix.lower() or '.png'}"
        shutil.copy2(source_path, destination)
        return str(destination)

    def edit_game(self, game):
        categories = [str(g.get("category", "")) for g in self.games if g.get("category")]
        dialog = GameEditDialog(game, categories, self)
        if dialog.exec() != QDialog.Accepted:
            return
        values = dialog.values()
        for key in ("name", "category", "description", "favorite", "launch_args", "working_directory"):
            game[key] = values[key]
        if values["cover_changed"]:
            game["cover"] = self.import_cover(values["cover"]) if values["cover"] else ""
        save_library(self.games)
        self.refresh_library()

    def toggle_favorite(self, game):
        game["favorite"] = not bool(game.get("favorite", False))
        save_library(self.games)
        self.refresh_library()

    def show_game_details(self, game):
        GameDetailsDialog(
            game, self.launch_game, self.edit_game, self.remove_game_from_library, self
        ).exec()

    def remove_game_from_library(self, game):
        answer = QMessageBox.question(
            self,
            APP_NAME,
            f"Убрать «{game.get('name', 'Unknown game')}» из библиотеки Chronicle?\n\n"
            "Будет удалена только запись из библиотеки. Файлы игры, папка установки "
            "и сохранения на компьютере останутся нетронутыми.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return False
        self.games = [entry for entry in self.games if entry is not game]
        save_library(self.games)
        self.refresh_library()
        return True

    def launch_game(self, game):
        steam_appid = str(game.get("steam_appid", "") or "").strip()
        if steam_appid.isdigit():
            if self.settings.get("confirm_launch", False):
                answer = QMessageBox.question(
                    self, APP_NAME,
                    f"Передать запуск игры «{game.get('name', 'Unknown game')}» клиенту Steam?"
                )
                if answer != QMessageBox.Yes:
                    return
            try:
                os.startfile(f"steam://rungameid/{steam_appid}")
                started = int(time.time())
                game["last_played_at"] = started
                game["launch_count"] = int(game.get("launch_count", 0) or 0) + 1
                self.history.insert(0, {
                    "id": uuid.uuid4().hex,
                    "name": game.get("name", "Unknown game"),
                    "executable": "",
                    "steam_appid": steam_appid,
                    "started_at": started,
                    "duration_seconds": 0,
                    "status": "передано Steam; время игры не отслеживается",
                })
                self.history = self.history[:500]
                self.save_history()
                save_library(self.games)
                self.refresh_history()
                self.refresh_home()
                self.refresh_stats()
            except OSError as error:
                QMessageBox.critical(
                    self, APP_NAME,
                    f"Не удалось передать запуск Steam. Проверь, установлен ли клиент Steam и зарегистрирована ли ссылка steam://.\\n{error}"
                )
            return

        executable = str(game.get("executable", ""))
        if self.settings.get("confirm_launch", False):
            answer = QMessageBox.question(self, APP_NAME, f"Запустить игру «{game.get('name', 'Unknown game')}»?")
            if answer != QMessageBox.Yes:
                return
        if not Path(executable).is_file():
            QMessageBox.warning(self, APP_NAME, "Файл игры не найден. Возможно, игра была перемещена.")
            return
        try:
            arguments = shlex.split(str(game.get("launch_args", "") or "").replace("\\\\", "\\\\\\\\"), posix=True)
            working_directory = str(game.get("working_directory", "") or "").strip()
            cwd = Path(working_directory).expanduser() if working_directory else Path(executable).parent
            if not cwd.is_dir():
                QMessageBox.warning(self, APP_NAME, "Указанная рабочая папка не найдена. Проверь настройки запуска игры.")
                return
            process = subprocess.Popen([executable, *arguments], cwd=str(cwd))
            started = time.time()
            session_id = uuid.uuid4().hex
            self.current_processes[executable] = (process, started, session_id)
            game["last_played_at"] = int(started)
            game["launch_count"] = int(game.get("launch_count", 0) or 0) + 1
            self.history.insert(0, {"id": session_id, "name": game.get("name", "Unknown game"),
                                    "executable": executable, "started_at": int(started),
                                    "duration_seconds": 0, "status": "запущена"})
            self.history = self.history[:500]
            self.save_history()
            self.refresh_history()
            save_library(self.games)
            self.refresh_home()
            self.refresh_stats()
        except OSError as error:
            QMessageBox.critical(self, APP_NAME, f"Не удалось запустить игру:\n{error}")

    def closeEvent(self, event):
        auth_worker = getattr(self, "backend_restore_worker", None)
        if auth_worker is not None and auth_worker.isRunning():
            if not self._closing_after_backend_restore:
                self._closing_after_backend_restore = True
                self.setEnabled(False)
                auth_worker.completed.connect(self.finish_close_after_backend_restore)
            event.ignore()
            return
        worker = getattr(self, "artwork_worker", None)
        if worker is not None and worker.isRunning():
            worker.requestInterruption()
            worker.wait(3500)
        for executable, (process, started, session_id) in list(self.current_processes.items()):
            for entry in self.history:
                if entry.get("id") == session_id:
                    entry["status"] = "Chronicle закрыт во время сессии"
                    break
        if self.current_processes:
            self.save_history()
        super().closeEvent(event)

    def collect_finished_sessions(self):
        changed = False
        for executable, (process, started, session_id) in list(self.current_processes.items()):
            if process.poll() is not None:
                elapsed = max(0, int(time.time() - started))
                for game in self.games:
                    if str(game.get("executable", "")) == executable:
                        game["play_seconds"] = int(game.get("play_seconds", 0) or 0) + elapsed
                        for entry in self.history:
                            if entry.get("id") == session_id:
                                entry["duration_seconds"] = elapsed
                                entry["status"] = "завершена"
                                break
                        self.save_history()
                        self.refresh_history()
                        changed = True
                        break
                del self.current_processes[executable]
        if changed:
            save_library(self.games)
            self.refresh_library()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = ChronicleWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
