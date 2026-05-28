"""
ui/composer_page.py — Main composer page.
"""

from __future__ import annotations

import os
import webbrowser
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QThread, QObject, QTimer
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QTextEdit, QFrame, QListWidget, QListWidgetItem,
    QFileDialog, QSizePolicy, QProgressBar, QScrollArea,
    QMessageBox, QLineEdit,
)

from core import api_client, config_store

TWO_GB = 2 * 1024 * 1024 * 1024


# ── Workers ───────────────────────────────────────────────────────────────────

class PublishWorker(QObject):
    log      = Signal(str, str)
    finished = Signal(dict)
    error    = Signal(str)

    def __init__(self, file_path, caption, media_type, account_ids):
        super().__init__()
        self._file_path   = file_path
        self._caption     = caption
        self._media_type  = media_type
        self._account_ids = account_ids

    def run(self):
        try:
            self.log.emit("Uploading to backend…", "info")
            result = api_client.publish_upload(
                file_path=self._file_path,
                caption=self._caption,
                media_type=self._media_type,
                account_ids=self._account_ids,
            )
            self.log.emit(f"✅ Job queued: post_id={result['post_id']}", "success")
            self.finished.emit(result)
            for msg in api_client.iter_publish_events(result["post_id"]):
                if msg:
                    self.log.emit(msg, "info")
        except Exception as e:
            self.error.emit(str(e))


class AiWorker(QObject):
    finished = Signal(dict)
    error    = Signal(str)

    def __init__(self, caption, platforms):
        super().__init__()
        self._caption   = caption
        self._platforms = platforms

    def run(self):
        try:
            result = api_client.optimize_caption(self._caption, self._platforms)
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class AccountsWorker(QObject):
    finished = Signal(list)
    error    = Signal(str)

    def __init__(self, platforms):
        super().__init__()
        self._platforms = platforms

    def run(self):
        try:
            all_accounts = []
            for p in self._platforms:
                all_accounts.extend(api_client.list_accounts(p))
            seen, deduped = set(), []
            for a in all_accounts:
                if a["id"] not in seen:
                    seen.add(a["id"])
                    deduped.append(a)
            self.finished.emit(deduped)
        except Exception as e:
            self.error.emit(str(e))


class TokenConnectWorker(QObject):
    finished = Signal(dict)
    error    = Signal(str)

    def __init__(self, platform: str, token: str):
        super().__init__()
        self._platform = platform
        self._token    = token

    def run(self):
        try:
            result = api_client.connect_with_token(self._platform, self._token)
            self.finished.emit(result)
        except Exception as e:
            msg = str(e)
            if hasattr(e, "response") and e.response is not None:
                try:
                    msg = e.response.json().get("detail", msg)
                except Exception:
                    pass
            self.error.emit(msg)


# ── Drop Zone ─────────────────────────────────────────────────────────────────

class DropZone(QFrame):
    file_selected = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("drop_zone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(120)

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(6)

        icon = QLabel("📂")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("font-size: 28px;")
        layout.addWidget(icon)

        self._label = QLabel("Drag & drop video or image here")
        self._label.setObjectName("drop_zone_label")
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._label)

        sub = QLabel("MP4, MOV, JPG, PNG  ·  Max 2 GB")
        sub.setObjectName("drop_zone_sub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(sub)

        browse_btn = QPushButton("Browse file…")
        browse_btn.setFixedWidth(120)
        browse_btn.clicked.connect(self._browse)
        layout.addWidget(browse_btn, alignment=Qt.AlignmentFlag.AlignCenter)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Media File", str(Path.home()),
            "Media Files (*.mp4 *.mov *.avi *.webm *.mkv *.jpg *.jpeg *.png *.gif *.webp)",
        )
        if path:
            self._validate_and_emit(path)

    def _validate_and_emit(self, path: str):
        size = os.path.getsize(path)
        if size > TWO_GB:
            QMessageBox.warning(
                self, "File Too Large",
                f"'{os.path.basename(path)}' is {size / (1024**3):.2f} GB.\nMaximum allowed is 2 GB."
            )
            return
        self.file_selected.emit(path)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            self.setProperty("drag_active", "true")
            self.style().unpolish(self); self.style().polish(self)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.setProperty("drag_active", "false")
        self.style().unpolish(self); self.style().polish(self)

    def dropEvent(self, event: QDropEvent):
        self.setProperty("drag_active", "false")
        self.style().unpolish(self); self.style().polish(self)
        urls = event.mimeData().urls()
        if urls:
            self._validate_and_emit(urls[0].toLocalFile())

    def show_file(self, path: str, size_mb: float):
        self._label.setText(f"✅  {os.path.basename(path)}  ({size_mb:.1f} MB)")

    def clear(self):
        self._label.setText("Drag & drop video or image here")


# ── Composer Page ─────────────────────────────────────────────────────────────

class ComposerPage(QWidget):
    add_log = Signal(str, str)

    PLATFORMS = ["facebook", "youtube", "tiktok"]

    PLATFORM_OAUTH_PATH = {
        "facebook": "meta",
        "youtube":  "google",
        "tiktok":   "tiktok",
    }

    PLATFORM_LABELS = {
        "facebook": ("🟦", "Facebook"),
        "youtube":  ("▶️", "YouTube"),
        "tiktok":   ("🎵", "TikTok"),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._selected_platforms: list[str] = []
        self._selected_accounts:  list[int] = []
        self._file_path: str | None = None
        self._accounts_data: list[dict] = []
        self._publish_thread: QThread | None = None
        self._ai_thread: QThread | None = None
        self._accounts_thread: QThread | None = None
        self._build_ui()

    def _build_ui(self):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        composer = QWidget()
        composer.setObjectName("content_area")
        cl = QVBoxLayout(composer)
        cl.setContentsMargins(24, 20, 24, 24)
        cl.setSpacing(16)

        # ── Platform toggles ──────────────────────────────────────────────────
        cl.addWidget(self._section_label("Publish To"))
        cl.addWidget(self._build_platform_row())
        cl.addWidget(self._divider())

        # ── Accounts section ──────────────────────────────────────────────────
        accounts_header = QHBoxLayout()
        accounts_header.addWidget(self._section_label("Accounts & Pages"))
        accounts_header.addStretch()

        self._refresh_btn = QPushButton("🔄  Refresh")
        self._refresh_btn.setFixedHeight(26)
        self._refresh_btn.setStyleSheet(
            "background: #1a1d24; border: 1px solid #2a2e38; border-radius: 6px;"
            "color: #8892a4; font-size: 11px; padding: 2px 10px;"
        )
        self._refresh_btn.clicked.connect(self._load_accounts)
        accounts_header.addWidget(self._refresh_btn)
        cl.addLayout(accounts_header)

        # Accounts list
        self._accounts_list = QListWidget()
        self._accounts_list.setSelectionMode(QListWidget.SelectionMode.MultiSelection)
        self._accounts_list.setMinimumHeight(80)
        self._accounts_list.setMaximumHeight(160)
        self._accounts_list.itemSelectionChanged.connect(self._on_account_selection_changed)
        cl.addWidget(self._accounts_list)

        # Hint label
        self._accounts_hint = QLabel("Select platforms above to see connected accounts")
        self._accounts_hint.setStyleSheet("font-size: 11px; color: #4a5060; padding: 4px 0;")
        self._accounts_hint.setWordWrap(True)
        cl.addWidget(self._accounts_hint)

        # ── Connect buttons (shown when no accounts found) ────────────────────
        self._connect_frame = QFrame()
        self._connect_frame.setStyleSheet(
            "background: #0d1117; border: 1px solid #1e2128; border-radius: 8px; padding: 4px;"
        )
        connect_layout = QVBoxLayout(self._connect_frame)
        connect_layout.setContentsMargins(12, 10, 12, 10)
        connect_layout.setSpacing(6)

        connect_title = QLabel("Connect your accounts via OAuth:")
        connect_title.setStyleSheet("font-size: 11px; color: #636878; font-weight: 600;")
        connect_layout.addWidget(connect_title)

        self._connect_btns: dict[str, QPushButton] = {}
        btn_colors = {
            "facebook": ("#1877F2", "rgba(24,119,242,0.15)"),
            "youtube":  ("#FF0000", "rgba(255,0,0,0.12)"),
            "tiktok":   ("#E8FF5A", "rgba(232,255,90,0.10)"),
        }
        for platform, (icon, label) in self.PLATFORM_LABELS.items():
            color, bg = btn_colors[platform]
            btn = QPushButton(f"{icon}  Connect {label}")
            btn.setMinimumHeight(36)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {bg};
                    border: 1px solid {color}55;
                    border-radius: 7px;
                    color: {color};
                    font-size: 12px;
                    font-weight: 600;
                    padding: 6px 14px;
                    text-align: left;
                }}
                QPushButton:hover {{
                    background: {color}30;
                    border-color: {color}99;
                }}
            """)
            btn.clicked.connect(lambda _, p=platform: self._open_oauth(p))
            connect_layout.addWidget(btn)
            self._connect_btns[platform] = btn

        self._connect_frame.hide()
        cl.addWidget(self._connect_frame)

        # ── Paste token manually ──────────────────────────────────────────────
        self._token_frame = QFrame()
        self._token_frame.setStyleSheet(
            "background: #0a0c10; border: 1px solid #1e2128; border-radius: 8px;"
        )
        tl = QVBoxLayout(self._token_frame)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(8)

        token_title = QLabel("Or paste your access token directly:")
        token_title.setStyleSheet("font-size: 11px; color: #636878; font-weight: 600;")
        tl.addWidget(token_title)

        token_hint = QLabel(
            "Get it from: developers.facebook.com/tools/explorer/\n"
            "Click Generate Access Token → run /me/accounts → copy any page token"
        )
        token_hint.setStyleSheet("font-size: 10px; color: #3a3f50; line-height: 1.4;")
        token_hint.setWordWrap(True)
        tl.addWidget(token_hint)

        token_input_row = QHBoxLayout()
        token_input_row.setSpacing(6)

        self._token_input = QLineEdit()
        self._token_input.setPlaceholderText("Paste Facebook access token here…")
        self._token_input.setMinimumHeight(34)
        self._token_input.setStyleSheet(
            "background: #161920; border: 1px solid #2a2e38; border-radius: 6px;"
            "padding: 6px 10px; color: #e8eaf0; font-size: 12px;"
        )
        token_input_row.addWidget(self._token_input, 1)

        self._token_connect_btn = QPushButton("Connect")
        self._token_connect_btn.setMinimumHeight(34)
        self._token_connect_btn.setFixedWidth(80)
        self._token_connect_btn.setStyleSheet(
            "background: #E8FF5A; color: #0d0f12; font-weight: 700;"
            "border: none; border-radius: 6px; font-size: 12px;"
        )
        self._token_connect_btn.clicked.connect(self._connect_with_token)
        token_input_row.addWidget(self._token_connect_btn)
        tl.addLayout(token_input_row)

        self._token_status = QLabel("")
        self._token_status.setStyleSheet("font-size: 11px; color: #4ade80;")
        self._token_status.setWordWrap(True)
        tl.addWidget(self._token_status)

        self._token_frame.hide()
        cl.addWidget(self._token_frame)

        cl.addWidget(self._divider())

        # ── Media drop zone ───────────────────────────────────────────────────
        cl.addWidget(self._section_label("Media File  (optional)"))
        self._drop_zone = DropZone()
        self._drop_zone.file_selected.connect(self._on_file_selected)
        cl.addWidget(self._drop_zone)

        self._file_info = QLabel("")
        self._file_info.setStyleSheet("font-size: 11px; color: #636878;")
        self._file_info.hide()
        cl.addWidget(self._file_info)

        self._clear_file_btn = QPushButton("✕  Remove file")
        self._clear_file_btn.setFixedWidth(130)
        self._clear_file_btn.clicked.connect(self._clear_file)
        self._clear_file_btn.hide()
        cl.addWidget(self._clear_file_btn)

        cl.addWidget(self._divider())

        # ── Caption ───────────────────────────────────────────────────────────
        cl.addWidget(self._section_label("Caption"))
        self._caption = QTextEdit()
        self._caption.setPlaceholderText("Write your caption here… then let AI polish it.")
        self._caption.setMinimumHeight(120)
        self._caption.setMaximumHeight(200)
        self._caption.textChanged.connect(self._on_caption_changed)
        cl.addWidget(self._caption)

        # Char count + AI button
        ai_row = QHBoxLayout()
        self._char_counter = QLabel("0 / 2200")
        self._char_counter.setObjectName("char_counter")
        ai_row.addWidget(self._char_counter)
        ai_row.addStretch()

        self._ai_btn = QPushButton("  ✨  Optimize with AI")
        self._ai_btn.setObjectName("btn_ai")
        self._ai_btn.clicked.connect(self._optimize_ai)
        ai_row.addWidget(self._ai_btn)
        cl.addLayout(ai_row)

        # Hashtag frame
        self._hashtag_frame = QFrame()
        self._hashtag_frame.setStyleSheet(
            "background:rgba(232,255,90,0.05); border:1px solid rgba(232,255,90,0.15);"
            "border-radius:8px; padding:8px;"
        )
        htl = QVBoxLayout(self._hashtag_frame)
        htl.setContentsMargins(10, 8, 10, 8)
        htl.setSpacing(6)
        ht_row = QHBoxLayout()
        ht_title = QLabel("# Suggested Hashtags")
        ht_title.setStyleSheet("color:#E8FF5A; font-size:11px; font-weight:700;")
        ht_row.addWidget(ht_title)
        ht_row.addStretch()
        add_all = QPushButton("Add all")
        add_all.setStyleSheet(
            "background:transparent; color:#E8FF5A; border:none; font-size:11px; text-decoration:underline;"
        )
        add_all.clicked.connect(self._add_all_hashtags)
        ht_row.addWidget(add_all)
        htl.addLayout(ht_row)
        self._hashtag_label = QLabel("")
        self._hashtag_label.setStyleSheet("color:#a0a8b8; font-size:11px;")
        self._hashtag_label.setWordWrap(True)
        htl.addWidget(self._hashtag_label)
        self._hashtag_frame.hide()
        cl.addWidget(self._hashtag_frame)

        cl.addWidget(self._divider())

        # ── Progress + Publish ────────────────────────────────────────────────
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.hide()
        cl.addWidget(self._progress_bar)

        self._publish_btn = QPushButton("  🚀  Publish Now")
        self._publish_btn.setObjectName("btn_primary")
        self._publish_btn.setMinimumHeight(48)
        self._publish_btn.clicked.connect(self._publish)
        cl.addWidget(self._publish_btn)

        self._publish_status = QLabel("")
        self._publish_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._publish_status.setWordWrap(True)
        cl.addWidget(self._publish_status)

        cl.addStretch()
        scroll.setWidget(composer)
        root.addWidget(scroll, 1)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _section_label(self, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("section_label")
        return lbl

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setFixedHeight(1)
        return line

    # ── Platform toggles ──────────────────────────────────────────────────────

    def _build_platform_row(self) -> QWidget:
        w = QWidget()
        layout = QHBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._platform_btns: dict[str, QPushButton] = {}

        for key, (icon, label) in self.PLATFORM_LABELS.items():
            btn = QPushButton(f"{icon}  {label}")
            btn.setObjectName("btn_platform")
            btn.setProperty("platform", key)
            btn.setProperty("active", "false")
            btn.clicked.connect(lambda _, k=key: self._toggle_platform(k))
            layout.addWidget(btn)
            self._platform_btns[key] = btn

        layout.addStretch()
        return w

    def _toggle_platform(self, key: str):
        if key in self._selected_platforms:
            self._selected_platforms.remove(key)
            self._platform_btns[key].setProperty("active", "false")
        else:
            self._selected_platforms.append(key)
            self._platform_btns[key].setProperty("active", "true")

        for btn in self._platform_btns.values():
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self._load_accounts()

    # ── Accounts ─────────────────────────────────────────────────────────────

    def _load_accounts(self):
        self._accounts_list.clear()
        self._selected_accounts = []
        self._connect_frame.hide()

        if not self._selected_platforms:
            self._accounts_hint.setText("Select platforms above to see connected accounts")
            self._accounts_hint.show()
            return

        self._accounts_hint.setText("Loading accounts…")
        self._accounts_hint.show()

        # Safely stop previous thread — wrap in try/except to handle deleted C++ object
        try:
            if self._accounts_thread is not None and self._accounts_thread.isRunning():
                self._accounts_thread.quit()
                self._accounts_thread.wait(2000)
        except RuntimeError:
            pass
        self._accounts_thread = None

        self._accounts_worker = AccountsWorker(self._selected_platforms)
        self._accounts_thread = QThread()  # no parent = Python controls lifetime
        self._accounts_worker.moveToThread(self._accounts_thread)
        self._accounts_thread.started.connect(self._accounts_worker.run)
        self._accounts_worker.finished.connect(self._populate_accounts)
        self._accounts_worker.error.connect(self._on_accounts_error)
        self._accounts_worker.finished.connect(self._accounts_thread.quit)
        self._accounts_worker.error.connect(self._accounts_thread.quit)
        # No deleteLater — keep Python reference alive to avoid C++ object deleted error
        self._accounts_thread.start()

    def _populate_accounts(self, accounts: list[dict]):
        self._accounts_data = accounts
        self._accounts_list.clear()

        if not accounts:
            self._accounts_hint.setText(
                "No accounts connected yet.\n"
                "Click a button below to connect via your browser."
            )
            self._accounts_hint.show()
            # Show connect buttons only for selected platforms
            for platform, btn in self._connect_btns.items():
                if platform in self._selected_platforms:
                    btn.show()
                else:
                    btn.hide()
            self._connect_frame.show()
            # Pre-fill saved token if available
            saved_token = config_store.get("FB_PAGE_ACCESS_TOKEN")
            if saved_token:
                self._token_input.setText(saved_token)
                self._token_status.setStyleSheet("font-size:11px; color:#636878;")
                self._token_status.setText("Token loaded from Settings. Click Connect to use it.")
                self._token_frame.show()
            else:
                self._token_frame.hide()
            return

        self._accounts_hint.hide()
        self._connect_frame.hide()
        self._token_frame.hide()

        PLATFORM_ICONS = {"facebook": "🟦", "youtube": "▶️", "tiktok": "🎵"}
        for acc in accounts:
            icon = PLATFORM_ICONS.get(acc["platform"], "●")
            item = QListWidgetItem(f"{icon}  {acc['display_name']}  ({acc['platform']})")
            item.setData(Qt.ItemDataRole.UserRole, acc["id"])
            self._accounts_list.addItem(item)

    def _connect_with_token(self):
        """Connect Facebook account by pasting token directly — no OAuth needed."""
        token = self._token_input.text().strip()
        if not token:
            self._token_status.setStyleSheet("font-size:11px; color:#f87171;")
            self._token_status.setText("Please paste a token first.")
            return

        self._token_connect_btn.setEnabled(False)
        self._token_connect_btn.setText("…")
        self._token_status.setStyleSheet("font-size:11px; color:#fbbf24;")
        self._token_status.setText("Connecting…")

        # Determine platform from selected platforms
        platform = self._selected_platforms[0] if self._selected_platforms else "facebook"

        self._token_worker = TokenConnectWorker(platform, token)
        self._token_thread = QThread()
        self._token_worker.moveToThread(self._token_thread)
        self._token_thread.started.connect(self._token_worker.run)
        self._token_worker.finished.connect(self._on_token_connect_done)
        self._token_worker.error.connect(self._on_token_connect_error)
        self._token_worker.finished.connect(self._token_thread.quit)
        self._token_worker.error.connect(self._token_thread.quit)
        self._token_thread.start()

    def _on_token_connect_done(self, result: dict):
        self._token_connect_btn.setEnabled(True)
        self._token_connect_btn.setText("Connect")
        self._token_status.setStyleSheet("font-size:11px; color:#4ade80;")
        self._token_status.setText(f"✅ {result.get('message', 'Connected!')}")
        # Save token to settings so it pre-fills next time
        token = self._token_input.text().strip()
        if token:
            config_store.set("FB_PAGE_ACCESS_TOKEN", token)
        self._token_input.clear()
        self.add_log.emit(result.get("message", "Account connected"), "success")
        # Refresh accounts list
        QTimer.singleShot(800, self._load_accounts)

    def _on_token_connect_error(self, error: str):
        self._token_connect_btn.setEnabled(True)
        self._token_connect_btn.setText("Connect")
        self._token_status.setStyleSheet("font-size:11px; color:#f87171;")
        self._token_status.setText(f"❌ {error}")
        self.add_log.emit(f"Token connect error: {error}", "error")

    def _on_accounts_error(self, error: str):
        self._accounts_hint.setText(f"Error loading accounts: {error}")

    def _on_account_selection_changed(self):
        self._selected_accounts = [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self._accounts_list.selectedItems()
        ]

    def _open_oauth(self, platform: str):
        """Open browser for OAuth login. User clicks Refresh when done."""
        port = config_store.get("BACKEND_PORT") or "8000"
        path = self.PLATFORM_OAUTH_PATH.get(platform, platform)
        url  = f"http://127.0.0.1:{port}/auth/{path}/login"

        self.add_log.emit(f"Opening browser → {platform} OAuth login", "info")
        webbrowser.open(url)

        self._accounts_hint.setText(
            f"🌐 Browser opened for {platform} login.\n\n"
            "1. Log in and approve in your browser\n"
            "2. Come back here\n"
            "3. Click  🔄 Refresh  to load your accounts"
        )

    # ── File ──────────────────────────────────────────────────────────────────

    def _on_file_selected(self, path: str):
        self._file_path = path
        size_mb = os.path.getsize(path) / (1024 * 1024)
        self._drop_zone.show_file(path, size_mb)
        self._file_info.setText(f"{os.path.basename(path)}  ·  {size_mb:.1f} MB")
        self._file_info.show()
        self._clear_file_btn.show()
        self.add_log.emit(f"File selected: {os.path.basename(path)} ({size_mb:.1f} MB)", "info")

    def _clear_file(self):
        self._file_path = None
        self._drop_zone.clear()
        self._file_info.hide()
        self._clear_file_btn.hide()

    # ── Caption ───────────────────────────────────────────────────────────────

    def _on_caption_changed(self):
        text  = self._caption.toPlainText()
        count = len(text)
        self._char_counter.setText(f"{count} / 2200")
        self._char_counter.setProperty("warn", str(count > 1760).lower())
        self._char_counter.setProperty("over", str(count > 2200).lower())
        self._char_counter.style().unpolish(self._char_counter)
        self._char_counter.style().polish(self._char_counter)

    # ── AI Optimize ───────────────────────────────────────────────────────────

    def _optimize_ai(self):
        caption = self._caption.toPlainText().strip()
        if not caption:
            self._set_status("Write a caption first.", "warn")
            return
        if not self._selected_platforms:
            self._set_status("Select at least one platform first.", "warn")
            return

        self._ai_btn.setEnabled(False)
        self._ai_btn.setText("  ⏳  Optimizing…")
        self.add_log.emit("Sending caption to Claude AI…", "info")

        self._ai_worker = AiWorker(caption, self._selected_platforms)
        self._ai_thread = QThread(self)
        self._ai_worker.moveToThread(self._ai_thread)
        self._ai_thread.started.connect(self._ai_worker.run)
        self._ai_worker.finished.connect(self._on_ai_done)
        self._ai_worker.error.connect(self._on_ai_error)
        self._ai_worker.finished.connect(self._ai_thread.quit)
        self._ai_worker.error.connect(self._ai_thread.quit)
        # No deleteLater on ai thread
        self._ai_thread.start()

    def _on_ai_done(self, result: dict):
        self._caption.setPlainText(result.get("optimized_caption", ""))
        hashtags = result.get("hashtags", [])
        if hashtags:
            self._hashtag_label.setText("  ".join(f"#{t}" for t in hashtags))
            self._hashtag_frame.show()
        self._ai_btn.setEnabled(True)
        self._ai_btn.setText("  ✨  Optimize with AI")
        self.add_log.emit("✅ Caption optimized by AI", "success")
        self._set_status("Caption optimized! ✨", "ok")

    def _on_ai_error(self, error: str):
        self._ai_btn.setEnabled(True)
        self._ai_btn.setText("  ✨  Optimize with AI")
        self.add_log.emit(f"AI error: {error}", "error")
        self._set_status(f"AI error: {error}", "error")

    def _add_all_hashtags(self):
        tags    = self._hashtag_label.text()
        current = self._caption.toPlainText()
        self._caption.setPlainText(f"{current}\n\n{tags}".strip())
        self._hashtag_frame.hide()

    # ── Publish ───────────────────────────────────────────────────────────────

    def _publish(self):
        if not self._selected_accounts:
            self._set_status("Select at least one account.", "warn")
            return
        caption = self._caption.toPlainText().strip()
        if not caption and not self._file_path:
            self._set_status("Add a caption or media file.", "warn")
            return

        media_type = "text"
        if self._file_path:
            ext = Path(self._file_path).suffix.lower()
            media_type = "video" if ext in {".mp4", ".mov", ".avi", ".webm", ".mkv"} else "image"

        self._publish_btn.setEnabled(False)
        self._publish_btn.setText("  ⏳  Publishing…")
        self._progress_bar.setValue(10)
        self._progress_bar.show()

        self.add_log.emit(
            f"Starting publish → {len(self._selected_accounts)} account(s)…", "info"
        )

        self._publish_worker = PublishWorker(
            file_path=self._file_path,
            caption=caption,
            media_type=media_type,
            account_ids=self._selected_accounts,
        )
        self._publish_thread = QThread(self)
        self._publish_worker.moveToThread(self._publish_thread)
        self._publish_thread.started.connect(self._publish_worker.run)
        self._publish_worker.log.connect(self.add_log)
        self._publish_worker.finished.connect(self._on_publish_done)
        self._publish_worker.error.connect(self._on_publish_error)
        self._publish_worker.finished.connect(self._publish_thread.quit)
        self._publish_worker.error.connect(self._publish_thread.quit)
        # No deleteLater on publish thread
        self._publish_thread.start()

    def _on_publish_done(self, result: dict):
        self._publish_btn.setEnabled(True)
        self._publish_btn.setText("  🚀  Publish Now")
        self._progress_bar.setValue(100)
        QTimer.singleShot(2000, lambda: (
            self._progress_bar.setValue(0),
            self._progress_bar.hide(),
        ))
        self._set_status(f"✅ Published! Job #{result.get('post_id')}", "ok")
        self._clear_file()
        self._caption.clear()

    def _on_publish_error(self, error: str):
        self._publish_btn.setEnabled(True)
        self._publish_btn.setText("  🚀  Publish Now")
        self._progress_bar.hide()
        self._set_status(f"❌ {error}", "error")

    # ── Status ────────────────────────────────────────────────────────────────

    def _set_status(self, msg: str, level: str = "info"):
        colors = {
            "ok":    "#4ade80",
            "error": "#f87171",
            "warn":  "#fbbf24",
            "info":  "#60a5fa",
        }
        color = colors.get(level, "#60a5fa")
        self._publish_status.setStyleSheet(
            f"font-size: 12px; color: {color}; font-weight: 600; padding: 4px;"
        )
        self._publish_status.setText(msg)