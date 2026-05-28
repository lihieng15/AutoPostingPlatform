"""
ui/main_window.py — Main application window.

Layout:
  ┌──────────────┬───────────────────────────────┬──────────────┐
  │   Sidebar    │       Page Content             │  Log Panel   │
  │  (200px)     │    (Composer / Settings)       │  (320px)     │
  └──────────────┴───────────────────────────────┴──────────────┘
"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QLabel, QPushButton, QFrame, QStackedWidget,
    QSizePolicy,
)
from PySide6.QtCore import Qt, Slot, QTimer
from PySide6.QtGui import QFont

from core.backend_manager import BackendManager
from ui.composer_page import ComposerPage
from ui.settings_page import SettingsPage
from ui.log_panel import LogPanel


# ── Sidebar nav button ────────────────────────────────────────────────────────

class NavButton(QPushButton):
    def __init__(self, icon: str, label: str, parent=None):
        super().__init__(f"  {icon}   {label}", parent)
        self.setObjectName("nav_btn")
        self.setProperty("active", "false")
        self.setCheckable(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_active(self, active: bool):
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)


# ── Main Window ───────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OmniPublish Studio")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 820)

        self._nav_buttons: list[NavButton] = []

        # Backend manager — shared across pages
        self._backend = BackendManager(log_fn=self._on_backend_log)

        self._build_ui()
        self._start_backend()

    # ── UI Construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)

        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Step 1: log panel (no deps) ───────────────────────────────────────
        self._log_panel = LogPanel()

        # ── Step 2: topbar (creates _page_title, _page_subtitle) ─────────────
        topbar = self._build_topbar()

        # ── Step 3: pages (creates _stack) ───────────────────────────────────
        pages = self._build_pages()

        # ── Step 4: sidebar (safe to call _navigate now) ─────────────────────
        sidebar = self._build_sidebar()

        # ── Assemble layout ───────────────────────────────────────────────────
        root.addWidget(sidebar)

        main_area = QVBoxLayout()
        main_area.setContentsMargins(0, 0, 0, 0)
        main_area.setSpacing(0)
        main_area.addWidget(topbar)
        main_area.addWidget(pages, 1)

        main_widget = QWidget()
        main_widget.setObjectName("content_area")
        main_widget.setLayout(main_area)
        root.addWidget(main_widget, 1)

        root.addWidget(self._log_panel)

        # ── Step 5: activate first page now that everything exists ────────────
        self._navigate(0)

    # ── Topbar ────────────────────────────────────────────────────────────────

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        bar.setFixedHeight(58)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)

        self._page_title = QLabel("Composer")
        self._page_title.setObjectName("page_title")
        layout.addWidget(self._page_title)

        layout.addStretch()

        self._page_subtitle = QLabel("Publish across all platforms in one click")
        self._page_subtitle.setObjectName("page_subtitle")
        layout.addWidget(self._page_subtitle)

        return bar

    # ── Pages ─────────────────────────────────────────────────────────────────

    def _build_pages(self) -> QStackedWidget:
        self._stack = QStackedWidget()

        # Page 0 — Composer
        self._composer = ComposerPage()
        self._composer.add_log.connect(self._log_panel.append)
        self._stack.addWidget(self._composer)

        # Page 1 — Settings
        self._settings = SettingsPage(backend_manager=self._backend)
        self._settings.settings_saved.connect(
            lambda: self._log_panel.append("Settings saved and applied.", "success")
        )
        self._stack.addWidget(self._settings)

        return self._stack

    # ── Sidebar ───────────────────────────────────────────────────────────────

    def _build_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Logo
        logo_frame = QFrame()
        logo_frame.setObjectName("logo_frame")
        logo_frame.setFixedHeight(68)
        logo_layout = QHBoxLayout(logo_frame)
        logo_layout.setContentsMargins(14, 0, 14, 0)
        logo_layout.setSpacing(10)

        logo_icon = QLabel("⚡")
        logo_icon.setFixedSize(30, 30)
        logo_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_icon.setStyleSheet(
            "background:#E8FF5A; border-radius:8px; font-size:16px;"
        )
        logo_layout.addWidget(logo_icon)

        name_col = QVBoxLayout()
        name_col.setSpacing(0)
        app_lbl = QLabel("OmniPublish")
        app_lbl.setObjectName("app_name")
        name_col.addWidget(app_lbl)
        sub_lbl = QLabel("STUDIO")
        sub_lbl.setObjectName("app_sub")
        name_col.addWidget(sub_lbl)
        logo_layout.addLayout(name_col)
        logo_layout.addStretch()
        layout.addWidget(logo_frame)

        # Nav buttons
        nav_area = QWidget()
        nav_layout = QVBoxLayout(nav_area)
        nav_layout.setContentsMargins(10, 12, 10, 12)
        nav_layout.setSpacing(2)

        nav_items = [
            ("📤", "Composer", 0),
            ("⚙️", "Settings", 1),
        ]
        for icon, label, page_idx in nav_items:
            btn = NavButton(icon, label)
            btn.clicked.connect(lambda _, idx=page_idx: self._navigate(idx))
            nav_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        nav_layout.addStretch()
        layout.addWidget(nav_area, 1)

        # Bottom status area
        bottom = QWidget()
        bottom_layout = QVBoxLayout(bottom)
        bottom_layout.setContentsMargins(10, 10, 10, 14)
        bottom_layout.setSpacing(6)

        self._backend_status_lbl = QLabel("⬤  Backend starting…")
        self._backend_status_lbl.setStyleSheet(
            "font-size:11px; color:#fbbf24; padding:4px 8px;"
        )
        self._backend_status_lbl.setWordWrap(True)
        bottom_layout.addWidget(self._backend_status_lbl)

        self._restart_btn = QPushButton("↺  Restart Backend")
        self._restart_btn.setStyleSheet(
            "background:transparent; border:1px solid #2a2e38; border-radius:6px;"
            "color:#636878; font-size:11px; padding:5px 8px;"
        )
        self._restart_btn.clicked.connect(self._restart_backend)
        bottom_layout.addWidget(self._restart_btn)

        layout.addWidget(bottom)
        return sidebar

    # ── Navigation ────────────────────────────────────────────────────────────

    def _navigate(self, page_idx: int):
        self._stack.setCurrentIndex(page_idx)

        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == page_idx)

        titles = ["Composer", "Settings"]
        subs = [
            "Publish across all platforms in one click",
            "Configure API keys and credentials",
        ]
        self._page_title.setText(titles[page_idx])
        self._page_subtitle.setText(subs[page_idx])

    # ── Backend lifecycle ─────────────────────────────────────────────────────

    def _start_backend(self):
        self._log_panel.append("Starting backend server…", "info")
        self._backend.start(
            on_ready=self._on_backend_ready,
            on_error=self._on_backend_error,
        )

    def _on_backend_ready(self):
        QTimer.singleShot(0, self._update_backend_ready_ui)

    def _update_backend_ready_ui(self):
        self._backend_status_lbl.setText("⬤  Backend running")
        self._backend_status_lbl.setStyleSheet(
            "font-size:11px; color:#4ade80; padding:4px 8px;"
        )
        self._log_panel.set_live(True)
        self._log_panel.append("✅ Backend ready on port 8000", "success")

    def _on_backend_error(self, error: str):
        QTimer.singleShot(0, lambda: self._update_backend_error_ui(error))

    def _update_backend_error_ui(self, error: str):
        self._backend_status_lbl.setText("⬤  Backend error")
        self._backend_status_lbl.setStyleSheet(
            "font-size:11px; color:#f87171; padding:4px 8px;"
        )
        self._log_panel.append(f"❌ Backend error: {error}", "error")

    def _on_backend_log(self, message: str, level: str):
        self._log_panel.append(message, level)

    def _restart_backend(self):
        self._backend_status_lbl.setText("⬤  Restarting…")
        self._backend_status_lbl.setStyleSheet(
            "font-size:11px; color:#fbbf24; padding:4px 8px;"
        )
        self._log_panel.append("Restarting backend…", "warn")
        self._backend.restart(
            on_ready=self._on_backend_ready,
            on_error=self._on_backend_error,
        )

    # ── Close ─────────────────────────────────────────────────────────────────

    def closeEvent(self, event):
        self._log_panel.append("Shutting down…", "warn")
        self._backend.stop()
        event.accept()