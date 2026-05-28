"""
ui/settings_page.py — Settings page: configure all API keys and credentials
                       through the GUI. No .env editing needed ever.
"""

from __future__ import annotations
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTabWidget, QScrollArea, QFrame, QSizePolicy,
    QMessageBox,
)
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon

from core import config_store


# ── Reusable field row ─────────────────────────────────────────────────────────

class FieldRow(QWidget):
    def __init__(self, label: str, key: str, placeholder: str = "",
                 secret: bool = False, hint: str = "", parent=None):
        super().__init__(parent)
        self._key    = key
        self._secret = secret

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(4)

        # Label
        lbl = QLabel(label)
        lbl.setObjectName("label_field")
        layout.addWidget(lbl)

        # Input row
        row = QHBoxLayout()
        row.setSpacing(6)

        self._input = QLineEdit()
        self._input.setPlaceholderText(placeholder)
        if secret:
            self._input.setEchoMode(QLineEdit.EchoMode.Password)
        # Load current value
        val = config_store.get(key)
        if secret and val:
            self._input.setPlaceholderText("••••••••  (saved)")
        else:
            self._input.setText(val)

        row.addWidget(self._input, 1)

        if secret:
            self._toggle_btn = QPushButton("👁")
            self._toggle_btn.setFixedSize(34, 34)
            self._toggle_btn.setToolTip("Show/hide")
            self._toggle_btn.clicked.connect(self._toggle_visibility)
            row.addWidget(self._toggle_btn)

        layout.addLayout(row)

        # Hint
        if hint:
            hint_lbl = QLabel(hint)
            hint_lbl.setStyleSheet("font-size: 10px; color: #3a3f4f;")
            hint_lbl.setWordWrap(True)
            layout.addWidget(hint_lbl)

    def _toggle_visibility(self):
        if self._input.echoMode() == QLineEdit.EchoMode.Password:
            self._input.setEchoMode(QLineEdit.EchoMode.Normal)
        else:
            self._input.setEchoMode(QLineEdit.EchoMode.Password)

    def save(self):
        text = self._input.text().strip()
        if text and not (self._secret and text == ""):
            config_store.set(self._key, text)
        elif not self._secret:
            config_store.set(self._key, text)

    @property
    def value(self) -> str:
        return self._input.text().strip()


# ── Settings group box ────────────────────────────────────────────────────────

class SettingsGroup(QFrame):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setObjectName("settings_group")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(14, 14, 14, 14)
        self._layout.setSpacing(0)
        self._fields: list[FieldRow] = []

        title_lbl = QLabel(title)
        title_lbl.setObjectName("settings_group_title")
        self._layout.addWidget(title_lbl)

    def add_field(self, *args, **kwargs) -> FieldRow:
        field = FieldRow(*args, **kwargs)
        self._layout.addWidget(field)
        self._fields.append(field)
        return field

    def save_all(self):
        for f in self._fields:
            f.save()


# ── Full settings page ────────────────────────────────────────────────────────

class SettingsPage(QWidget):
    settings_saved = Signal()     # emitted after save → triggers backend restart

    def __init__(self, backend_manager=None, parent=None):
        super().__init__(parent)
        self._backend = backend_manager
        self._groups: list[SettingsGroup] = []
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        # ── Header ────────────────────────────────────────────────────────────
        hdr = QHBoxLayout()
        title = QLabel("Settings")
        title.setObjectName("page_title")
        hdr.addWidget(title)
        hdr.addStretch()

        save_btn = QPushButton("  💾  Save & Apply")
        save_btn.setObjectName("btn_primary")
        save_btn.setFixedWidth(160)
        save_btn.clicked.connect(self._save)
        hdr.addWidget(save_btn)
        root.addLayout(hdr)

        sub = QLabel("All credentials are stored securely in your OS keychain — never in plain text files.")
        sub.setStyleSheet("font-size: 11px; color: #4a5060;")
        sub.setWordWrap(True)
        root.addWidget(sub)

        # ── Tabs ──────────────────────────────────────────────────────────────
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        tabs.addTab(self._build_tab_meta(),      "  Facebook  ")
        tabs.addTab(self._build_tab_youtube(),   "  YouTube  ")
        tabs.addTab(self._build_tab_tiktok(),    "  TikTok  ")
        tabs.addTab(self._build_tab_anthropic(), "  AI (Anthropic)  ")
        tabs.addTab(self._build_tab_app(),       "  App  ")

    # ── Tab builders ─────────────────────────────────────────────────────────

    def _scrollable(self, inner: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(inner)
        return scroll

    def _build_tab_meta(self) -> QScrollArea:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        g = SettingsGroup("Facebook — Page Access Token")
        g.add_field(
            "Page Access Token",
            "FB_PAGE_ACCESS_TOKEN",
            "Paste your Facebook Page token here…",
            secret=True,
            hint="This is your permanent Page Access Token from Graph API Explorer. Never expires.",
        )
        g.add_field(
            "Page ID  (optional)",
            "FB_PAGE_ID",
            "e.g. 123456789",
            hint="Only needed if you want to hardcode a specific page. Leave blank to auto-detect.",
        )
        layout.addWidget(g)
        self._groups.append(g)

        layout.addWidget(self._instructions([
            "How to get your permanent Page Access Token:",
            "",
            "1. Go to https://developers.facebook.com/tools/explorer/",
            "2. Click 'Generate Access Token'",
            "3. Select permissions: pages_show_list, pages_manage_posts",
            "4. Click Generate Token → approve in Facebook",
            "5. In the query box type:  /me/accounts  → click Submit",
            "6. Find your page in the results",
            "7. Copy the access_token value for that page",
            "8. Paste it above — Page tokens never expire ✅",
            "",
            "Then go to Composer → toggle Facebook → paste same token → Connect",
        ]))
        layout.addStretch()
        return self._scrollable(w)

    def _build_tab_youtube(self) -> QScrollArea:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        g = SettingsGroup("Google / YouTube Credentials")
        g.add_field("Client ID",     "GOOGLE_CLIENT_ID",     "xxx.apps.googleusercontent.com",
                    hint="From console.cloud.google.com → APIs & Services → Credentials")
        g.add_field("Client Secret", "GOOGLE_CLIENT_SECRET", "your-client-secret",
                    secret=True)
        g.add_field("OAuth Redirect URI", "GOOGLE_REDIRECT_URI",
                    "http://localhost:8000/auth/google/callback")
        layout.addWidget(g)
        self._groups.append(g)

        layout.addWidget(self._instructions([
            "1. Go to https://console.cloud.google.com",
            "2. Create a project → Enable 'YouTube Data API v3'",
            "3. APIs & Services → Credentials → Create OAuth 2.0 Client ID",
            "4. Application type: Web application",
            "5. Add the Redirect URI to Authorised redirect URIs",
            "6. Required scope: https://www.googleapis.com/auth/youtube.upload",
        ]))
        layout.addStretch()
        return self._scrollable(w)

    def _build_tab_tiktok(self) -> QScrollArea:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        g = SettingsGroup("TikTok Credentials")
        g.add_field("Client Key",    "TIKTOK_CLIENT_KEY",    "your-client-key",
                    hint="From developers.tiktok.com → Manage Apps → your app")
        g.add_field("Client Secret", "TIKTOK_CLIENT_SECRET", "your-client-secret",
                    secret=True)
        g.add_field("OAuth Redirect URI", "TIKTOK_REDIRECT_URI",
                    "http://localhost:8000/auth/tiktok/callback")
        layout.addWidget(g)
        self._groups.append(g)

        layout.addWidget(self._instructions([
            "1. Go to https://developers.tiktok.com",
            "2. Create an app → add 'Login Kit' and 'Content Posting API'",
            "3. Copy Client Key and Client Secret here",
            "4. Add the Redirect URI in your TikTok app settings",
            "5. Required scopes: user.info.basic, video.upload, video.publish",
        ]))
        layout.addStretch()
        return self._scrollable(w)

    def _build_tab_anthropic(self) -> QScrollArea:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        g = SettingsGroup("Anthropic API (AI Caption Optimization)")
        g.add_field("API Key", "ANTHROPIC_API_KEY", "sk-ant-api03-...",
                    secret=True,
                    hint="Powers the '✨ Optimize with AI' button. Optional — app works without it.")
        layout.addWidget(g)
        self._groups.append(g)

        layout.addWidget(self._instructions([
            "1. Go to https://console.anthropic.com",
            "2. API Keys → Create Key",
            "3. Paste it above — stored securely in your OS keychain",
            "",
            "This enables the AI caption optimizer in the Composer tab.",
            "Without it, you can still publish manually written captions.",
        ]))
        layout.addStretch()
        return self._scrollable(w)

    def _build_tab_app(self) -> QScrollArea:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        g1 = SettingsGroup("Backend Server")
        g1.add_field("Port", "BACKEND_PORT", "8000",
                     hint="The FastAPI backend runs on this port. Default: 8000")
        layout.addWidget(g1)
        self._groups.append(g1)

        g2 = SettingsGroup("Production Database (optional)")
        g2.add_field("Postgres Host",     "POSTGRES_HOST",     "",
                     hint="Leave blank to use SQLite locally (recommended for personal use)")
        g2.add_field("Postgres User",     "POSTGRES_USER",     "omnipublish")
        g2.add_field("Postgres Password", "POSTGRES_PASSWORD", "",  secret=True)
        g2.add_field("Postgres DB Name",  "POSTGRES_DB",       "omnipublish")
        g2.add_field("Postgres Port",     "POSTGRES_PORT",     "5432")
        layout.addWidget(g2)
        self._groups.append(g2)

        layout.addStretch()
        return self._scrollable(w)

    # ── Instructions box ──────────────────────────────────────────────────────

    def _instructions(self, lines: list[str]) -> QFrame:
        frame = QFrame()
        frame.setStyleSheet(
            "background-color: #0d1117; border: 1px solid #1e2128;"
            "border-radius: 8px; padding: 12px;"
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(3)

        title = QLabel("Setup Guide")
        title.setStyleSheet("font-size: 10px; font-weight: 700; color: #4a5060; letter-spacing: 1px;")
        layout.addWidget(title)

        for line in lines:
            lbl = QLabel(line)
            lbl.setStyleSheet("font-size: 11px; color: #636878; padding: 1px 0;")
            lbl.setWordWrap(True)
            lbl.setOpenExternalLinks(True)
            # Make URLs clickable
            if "http" in line:
                parts = line.split(" ")
                for i, p in enumerate(parts):
                    if p.startswith("http"):
                        parts[i] = f'<a href="{p}" style="color:#E8FF5A;">{p}</a>'
                lbl.setText(" ".join(parts))
                lbl.setTextFormat(Qt.TextFormat.RichText)
            layout.addWidget(lbl)

        return frame

    # ── Save ──────────────────────────────────────────────────────────────────

    def _save(self):
        for group in self._groups:
            group.save_all()

        # Regenerate .env for the backend
        try:
            env_path = config_store.write_backend_env()
        except Exception as e:
            QMessageBox.warning(self, "Save Error", f"Could not write backend config:\n{e}")
            return

        # Offer to restart backend
        if self._backend and self._backend.is_running:
            reply = QMessageBox.question(
                self,
                "Restart Backend?",
                "Settings saved.\n\nThe backend needs to restart to apply changes.\nRestart now?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply == QMessageBox.StandardButton.Yes:
                self._backend.restart()
        else:
            QMessageBox.information(self, "Saved", "Settings saved successfully.\n\nStart the backend from the Composer tab.")

        self.settings_saved.emit()