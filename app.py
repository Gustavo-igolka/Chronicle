from __future__ import annotations

import json
import os
import sys
import time
import subprocess
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QListWidget, QListWidgetItem, QFileDialog, QMessageBox,
    QLineEdit, QStackedWidget, QFrame, QGridLayout, QScrollArea
)

APP_NAME = "Chronicle"
STUDIO = "RKC Studio"
DATA_DIR = Path(os.getenv("APPDATA", str(Path.home()))) / "Chronicle"
LIBRARY_FILE = DATA_DIR / "library.json"


def load_library() -> list[dict[str, Any]]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not LIBRARY_FILE.exists():
        return []
    try:
        data = json.loads(LIBRARY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_library(games: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LIBRARY_FILE.write_text(json.dumps(games, ensure_ascii=False, indent=2), encoding="utf-8")


class GameCard(QFrame):
    def __init__(self, game: dict[str, Any], play_callback):
        super().__init__()
        self.setObjectName("GameCard")
        self.setMinimumSize(210, 145)
        layout = QVBoxLayout(self)
        title = QLabel(game.get("name", "Unknown game"))
        title.setObjectName("CardTitle")
        title.setWordWrap(True)
        path = QLabel(Path(game.get("executable", "")).parent.name)
        path.setObjectName("Muted")
        path.setWordWrap(True)
        layout.addStretch()
        layout.addWidget(title)
        layout.addWidget(path)
        play = QPushButton("▶  Играть")
        play.clicked.connect(lambda: play_callback(game))
        layout.addWidget(play)


class ChronicleWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.games = load_library()
        self.current_processes: dict[str, tuple[subprocess.Popen, float]] = {}
        self.setWindowTitle(f"{APP_NAME} — {STUDIO}")
        self.resize(1180, 760)
        self.setMinimumSize(900, 600)
        self._build_ui()
        self.refresh_library()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.collect_finished_sessions)
        self.timer.start(1500)

    def _build_ui(self):
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(220)
        side = QVBoxLayout(sidebar)
        brand = QLabel("CHRONICLE")
        brand.setObjectName("Brand")
        studio = QLabel("RKC STUDIO")
        studio.setObjectName("Muted")
        side.addSpacing(16)
        side.addWidget(brand)
        side.addWidget(studio)
        side.addSpacing(30)
        self.nav_library = QPushButton("▦   Библиотека")
        self.nav_home = QPushButton("⌂   Главная")
        self.nav_stats = QPushButton("◷   Статистика")
        for button in (self.nav_home, self.nav_library, self.nav_stats):
            button.setObjectName("NavButton")
            side.addWidget(button)
        side.addStretch()
        add_button = QPushButton("+   Добавить игру")
        add_button.clicked.connect(self.add_game)
        side.addWidget(add_button)
        side.addSpacing(18)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(30, 26, 30, 24)
        header = QHBoxLayout()
        self.page_title = QLabel("Моя библиотека")
        self.page_title.setObjectName("PageTitle")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск игр…")
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self.refresh_library)
        header.addWidget(self.page_title)
        header.addStretch()
        header.addWidget(self.search)
        content_layout.addLayout(header)

        self.stack = QStackedWidget()
        self.library_page = QWidget()
        lib_layout = QVBoxLayout(self.library_page)
        lib_layout.setContentsMargins(0, 22, 0, 0)
        self.count_label = QLabel()
        self.count_label.setObjectName("Muted")
        lib_layout.addWidget(self.count_label)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        self.cards_host = QWidget()
        self.cards_grid = QGridLayout(self.cards_host)
        self.cards_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.cards_grid.setSpacing(16)
        scroll.setWidget(self.cards_host)
        lib_layout.addWidget(scroll)
        self.stack.addWidget(self.library_page)

        self.home_page = QWidget()
        home_layout = QVBoxLayout(self.home_page)
        welcome = QLabel("Твои игры. Твоя история.")
        welcome.setObjectName("HeroTitle")
        description = QLabel("Единое место для игр, установленных на твоём компьютере.")
        description.setObjectName("Muted")
        home_layout.addSpacing(35)
        home_layout.addWidget(welcome)
        home_layout.addWidget(description)
        home_layout.addSpacing(24)
        home_layout.addWidget(QLabel("Недавно добавленные"))
        self.recent_list = QListWidget()
        home_layout.addWidget(self.recent_list)
        self.stack.addWidget(self.home_page)

        self.stats_page = QWidget()
        stats_layout = QVBoxLayout(self.stats_page)
        stats_layout.addSpacing(24)
        self.stats_text = QLabel()
        self.stats_text.setObjectName("HeroTitle")
        stats_layout.addWidget(self.stats_text)
        self.stats_details = QLabel()
        self.stats_details.setObjectName("Muted")
        stats_layout.addWidget(self.stats_details)
        stats_layout.addStretch()
        self.stack.addWidget(self.stats_page)

        content_layout.addWidget(self.stack)
        root_layout.addWidget(sidebar)
        root_layout.addWidget(content)
        self.setCentralWidget(root)

        self.nav_library.clicked.connect(lambda: self.show_page(0, "Моя библиотека"))
        self.nav_home.clicked.connect(lambda: self.show_page(1, "Главная"))
        self.nav_stats.clicked.connect(lambda: self.show_page(2, "Статистика"))
        self.setStyleSheet("""
            QMainWindow, QWidget { background: #11151d; color: #e8edf7; font-family: Segoe UI; font-size: 14px; }
            #Sidebar { background: #171d28; border-right: 1px solid #252e3d; }
            #Brand { font-size: 25px; font-weight: 800; letter-spacing: 2px; color: #f3f6ff; }
            #PageTitle { font-size: 27px; font-weight: 700; }
            #HeroTitle { font-size: 30px; font-weight: 700; }
            #Muted { color: #8995a8; }
            QPushButton { background: #557ee8; color: white; border: 0; border-radius: 8px; padding: 11px 15px; font-weight: 600; }
            QPushButton:hover { background: #6990f5; }
            #NavButton { text-align: left; background: transparent; color: #b7c1d2; padding: 12px; }
            #NavButton:hover { background: #252e3d; color: white; }
            QLineEdit { background: #1b2330; border: 1px solid #303b4d; border-radius: 8px; padding: 10px; }
            #GameCard { background: #1b2330; border: 1px solid #2b3545; border-radius: 12px; padding: 12px; }
            #GameCard:hover { border: 1px solid #557ee8; }
            #CardTitle { font-size: 17px; font-weight: 700; }
            QListWidget { background: #1b2330; border: 1px solid #2b3545; border-radius: 10px; padding: 8px; }
            QListWidget::item { padding: 9px; }
        """)

    def show_page(self, index: int, title: str):
        self.stack.setCurrentIndex(index)
        self.page_title.setText(title)
        if index == 2:
            total_seconds = sum(int(g.get("play_seconds", 0)) for g in self.games)
            hours, remainder = divmod(total_seconds, 3600)
            minutes = remainder // 60
            self.stats_text.setText(f"{hours} ч {minutes} мин")
            self.stats_details.setText(f"Всего игр в библиотеке: {len(self.games)}")

    def refresh_library(self):
        while self.cards_grid.count():
            item = self.cards_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        query = self.search.text().casefold()
        visible = [g for g in self.games if query in g.get("name", "").casefold()]
        self.count_label.setText(f"{len(visible)} игр")
        for index, game in enumerate(visible):
            card = GameCard(game, self.launch_game)
            self.cards_grid.addWidget(card, index // 3, index % 3)
        self.recent_list.clear()
        for game in reversed(self.games[-8:]):
            self.recent_list.addItem(game.get("name", "Unknown game"))

    def add_game(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выбери исполняемый файл игры", "", "Программы (*.exe)")
        if not path:
            return
        self._register_game(path)

    def _register_game(self, path: str):
        executable = str(Path(path).resolve())
        if any(g.get("executable", "").casefold() == executable.casefold() for g in self.games):
            QMessageBox.information(self, APP_NAME, "Эта игра уже есть в библиотеке.")
            return
        name = Path(executable).parent.name or Path(executable).stem
        self.games.append({"name": name, "executable": executable, "play_seconds": 0, "added_at": int(time.time())})
        save_library(self.games)
        self.refresh_library()

    def scan_games(self):
        roots = []
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            value = os.getenv(env)
            if value:
                roots.append(Path(value))
        roots.extend([Path.home() / "Games", Path.home() / "Desktop"])
        found = []
        ignored = {"uninstall.exe", "unins000.exe", "setup.exe", "crashreporter.exe"}
        known = {g.get("executable", "").casefold() for g in self.games}
        for root in roots:
            if not root.exists():
                continue
            try:
                for file in root.rglob("*.exe"):
                    if file.name.casefold() in ignored or file.stat().st_size < 500_000:
                        continue
                    full = str(file.resolve())
                    if full.casefold() not in known:
                        found.append(full)
            except (OSError, PermissionError):
                continue
        if not found:
            QMessageBox.information(self, APP_NAME, "Новых подходящих EXE-файлов не найдено.")
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Обнаруженные программы")
        dialog.setText(f"Найдено потенциальных игр: {len(found)}. Добавить их в библиотеку?")
        dialog.setInformativeText("Будут добавлены только пути к EXE. Файлы не копируются и не перемещаются.")
        dialog.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        if dialog.exec() == QMessageBox.Yes:
            for path in found:
                self.games.append({"name": Path(path).parent.name or Path(path).stem, "executable": path, "play_seconds": 0, "added_at": int(time.time())})
            save_library(self.games)
            self.refresh_library()

    def launch_game(self, game: dict[str, Any]):
        executable = game.get("executable", "")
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
                    if game.get("executable") == executable:
                        game["play_seconds"] = int(game.get("play_seconds", 0)) + elapsed
                        changed = True
                        break
                del self.current_processes[executable]
        if changed:
            save_library(self.games)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = ChronicleWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
