from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMainWindow, QMessageBox, QPushButton, QScrollArea, QStackedWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

APP_NAME = "Chronicle"
STUDIO = "RKC Studio"
DATA_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / APP_NAME
LIBRARY_FILE = DATA_DIR / "library.json"
COVERS_DIR = DATA_DIR / "covers"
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
                           "favorite": False, "cover": ""}.items():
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
                "cover_changed": self.cover_changed}


class GameDetailsDialog(QDialog):
    def __init__(self, game, play_callback, edit_callback, parent=None):
        super().__init__(parent)
        self.game = game
        self.play_callback = play_callback
        self.edit_callback = edit_callback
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
        play = QPushButton("▶  Играть")
        edit.clicked.connect(self.edit_game)
        close.clicked.connect(self.accept)
        play.clicked.connect(lambda: self.play_callback(self.game))
        buttons.addWidget(edit)
        buttons.addStretch()
        buttons.addWidget(close)
        buttons.addWidget(play)
        layout.addLayout(buttons)

    def edit_game(self):
        self.edit_callback(self.game)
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


class ChronicleWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.games = load_library()
        self.current_processes: dict[str, tuple[subprocess.Popen, float]] = {}
        self.setWindowTitle(f"{APP_NAME} — {STUDIO}")
        self.resize(1240, 820)
        self.setMinimumSize(980, 650)
        self.build_ui()
        self.refresh_library()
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
        side.addSpacing(34)
        self.nav_home = QPushButton("⌂   Главная")
        self.nav_library = QPushButton("▦   Библиотека")
        self.nav_stats = QPushButton("◷   Статистика")
        for button in (self.nav_home, self.nav_library, self.nav_stats):
            button.setObjectName("NavButton")
            side.addWidget(button)
        side.addStretch()
        add = QPushButton("+   Добавить игру")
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
        self.stack.addWidget(self.home_page)
        self.stack.addWidget(self.library_page)
        self.stack.addWidget(self.stats_page)
        self.stack.setCurrentIndex(1)
        content_layout.addWidget(self.stack)
        root_layout.addWidget(sidebar)
        root_layout.addWidget(content)
        self.setCentralWidget(root)
        self.nav_home.clicked.connect(lambda: self.show_page(0, "Главная"))
        self.nav_library.clicked.connect(lambda: self.show_page(1, "Моя библиотека"))
        self.nav_stats.clicked.connect(lambda: self.show_page(2, "Статистика"))
        self.apply_styles()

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
        layout.setContentsMargins(0, 24, 0, 0)
        hero = QLabel("Твои игры. Твоя история.")
        hero.setObjectName("HeroTitle")
        subtitle = QLabel("Единое место для игр, установленных на твоём компьютере.")
        subtitle.setObjectName("Muted")
        layout.addWidget(hero)
        layout.addWidget(subtitle)
        layout.addSpacing(28)
        layout.addWidget(QLabel("Недавно добавленные"))
        self.recent_list = QListWidget()
        self.recent_list.itemDoubleClicked.connect(lambda _item: self.show_page(1, "Моя библиотека"))
        layout.addWidget(self.recent_list)
        layout.addStretch()
        return page

    def build_stats_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 28, 0, 0)
        layout.addWidget(QLabel("Общее время в играх"))
        self.stats_text = QLabel()
        self.stats_text.setObjectName("HeroTitle")
        self.stats_details = QLabel()
        self.stats_details.setObjectName("Muted")
        layout.addWidget(self.stats_text)
        layout.addWidget(self.stats_details)
        layout.addStretch()
        return page

    def apply_styles(self):
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #11151d; color: #e8edf7; font-family: Segoe UI; font-size: 14px; }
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
        if index == 1:
            self.refresh_library()
        elif index == 0:
            self.refresh_home()
        else:
            self.refresh_stats()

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

    def refresh_home(self):
        if not hasattr(self, "recent_list"):
            return
        self.recent_list.clear()
        recent = sorted(self.games, key=lambda g: int(g.get("added_at", 0) or 0), reverse=True)[:8]
        for game in recent:
            self.recent_list.addItem(f"{game.get('name', 'Unknown game')}   ·   {game.get('category', 'Без категории')}")

    def refresh_stats(self):
        total = sum(int(g.get("play_seconds", 0) or 0) for g in self.games)
        favorites = sum(1 for g in self.games if g.get("favorite", False))
        self.stats_text.setText(playtime(total))
        self.stats_details.setText(f"Игр в библиотеке: {len(self.games)}\nВ избранном: {favorites}")

    def add_game(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбери исполняемый файл игры", "", "Программы (*.exe)")
        if path:
            self.register_game(path)

    def register_game(self, path):
        executable = str(Path(path).resolve())
        if any(str(g.get("executable", "")).casefold() == executable.casefold() for g in self.games):
            QMessageBox.information(self, APP_NAME, "Эта игра уже есть в библиотеке.")
            return
        self.games.append({"name": Path(executable).parent.name or Path(executable).stem,
                           "executable": executable, "play_seconds": 0, "added_at": int(time.time()),
                           "description": "", "category": "Без категории", "favorite": False, "cover": ""})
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
        for key in ("name", "category", "description", "favorite"):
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
        GameDetailsDialog(game, self.launch_game, self.edit_game, self).exec()

    def launch_game(self, game):
        executable = str(game.get("executable", ""))
        if not Path(executable).is_file():
            QMessageBox.warning(self, APP_NAME, "Файл игры не найден. Возможно, игра была перемещена.")
            return
        try:
            process = subprocess.Popen([executable], cwd=str(Path(executable).parent))
            self.current_processes[executable] = (process, time.time())
        except OSError as error:
            QMessageBox.critical(self, APP_NAME, f"Не удалось запустить игру:\n{error}")

    def collect_finished_sessions(self):
        changed = False
        for executable, (process, started) in list(self.current_processes.items()):
            if process.poll() is not None:
                elapsed = max(0, int(time.time() - started))
                for game in self.games:
                    if str(game.get("executable", "")) == executable:
                        game["play_seconds"] = int(game.get("play_seconds", 0) or 0) + elapsed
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
