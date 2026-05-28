"""
ui/login_dialog.py — Login / Register dialog.
"""
from __future__ import annotations

import httpx
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTabWidget, QWidget,
    QFrame,
)
from PySide6.QtCore import Qt, Signal, QThread, QObject


class AuthWorker(QObject):
    success = Signal(str)
    error   = Signal(str)

    def __init__(self, mode, email, password, name="", port="8000"):
        super().__init__()
        self.mode     = mode
        self.email    = email
        self.password = password
        self.name     = name
        self.port     = port

    def run(self):
        base = f"http://127.0.0.1:{self.port}"
        try:
            # ── Step 1: Register if needed ────────────────────────────────────
            if self.mode == "register":
                r = httpx.post(
                    f"{base}/auth/register",
                    json={
                        "email":     self.email,
                        "password":  self.password,
                        "full_name": self.name or "",
                    },
                    timeout=15,
                )
                # 201 = created, 400 = already exists (that's fine, just login)
                if r.status_code not in (200, 201, 400):
                    try:
                        detail = r.json().get("detail", r.text)
                    except Exception:
                        detail = r.text or f"HTTP {r.status_code}"
                    self.error.emit(f"Register failed: {detail}")
                    return

                if r.status_code == 400:
                    # Email already registered — just proceed to login
                    pass

            # ── Step 2: Login ─────────────────────────────────────────────────
            r = httpx.post(
                f"{base}/auth/login",
                data={"username": self.email, "password": self.password},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=15,
            )

            if r.status_code != 200:
                try:
                    detail = r.json().get("detail", r.text)
                except Exception:
                    detail = r.text or f"HTTP {r.status_code}"
                self.error.emit(f"Login failed: {detail}")
                return

            try:
                data = r.json()
            except Exception:
                self.error.emit(f"Bad response from server: {r.text[:200]}")
                return

            token = data.get("access_token", "")
            if not token:
                self.error.emit("No token returned from server.")
                return

            self.success.emit(token)

        except httpx.ConnectError:
            self.error.emit(
                "Cannot connect to backend.\n\n"
                "Make sure uvicorn is running in another terminal:\n"
                "  cd /d/onmi/backend\n"
                "  uvicorn main:app --host 0.0.0.0 --port 8000 --reload"
            )
        except httpx.TimeoutException:
            self.error.emit("Request timed out. Is the backend running?")
        except Exception as e:
            self.error.emit(f"Unexpected error: {e}")


class LoginDialog(QDialog):
    authenticated = Signal(str)

    def __init__(self, port="8000", parent=None):
        super().__init__(parent)
        self.port = port
        self.setWindowTitle("OmniPublish Studio")
        self.setFixedSize(420, 520)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self._thread: QThread | None = None
        self._worker: AuthWorker | None = None
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top accent bar
        accent = QFrame()
        accent.setFixedHeight(3)
        accent.setStyleSheet(
            "background: qlineargradient(x1:0,y1:0,x2:1,y2:0,"
            "stop:0 #0d0f12, stop:0.5 #E8FF5A, stop:1 #0d0f12);"
        )
        layout.addWidget(accent)

        # Main content
        inner = QWidget()
        inner.setStyleSheet("background-color: #0d0f12;")
        il = QVBoxLayout(inner)
        il.setContentsMargins(40, 32, 40, 32)
        il.setSpacing(16)

        # Logo row
        logo_row = QHBoxLayout()
        logo = QLabel("⚡")
        logo.setFixedSize(46, 46)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            "background:#E8FF5A; border-radius:10px; font-size:22px;"
        )
        logo_row.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t1 = QLabel("OmniPublish Studio")
        t1.setStyleSheet("font-size:16px; font-weight:700; color:#f0f2f5;")
        title_col.addWidget(t1)
        t2 = QLabel("Sign in to start publishing")
        t2.setStyleSheet("font-size:11px; color:#4a5060;")
        title_col.addWidget(t2)
        logo_row.addLayout(title_col)
        logo_row.addStretch()
        il.addLayout(logo_row)

        # Tabs
        self._tabs = QTabWidget()
        self._tabs.setStyleSheet("""
            QTabWidget::pane {
                border: 1px solid #1e2128;
                border-radius: 8px;
                background: #111318;
            }
            QTabBar::tab {
                background: transparent;
                border: none;
                padding: 9px 24px;
                color: #636878;
                font-size: 13px;
                font-weight: 600;
                border-bottom: 2px solid transparent;
                min-width: 80px;
            }
            QTabBar::tab:selected {
                color: #E8FF5A;
                border-bottom: 2px solid #E8FF5A;
            }
            QTabBar::tab:hover { color: #c8cad4; }
        """)
        self._tabs.addTab(self._build_login_tab(),    "Sign In")
        self._tabs.addTab(self._build_register_tab(), "Register")
        il.addWidget(self._tabs)

        # Status label
        self._status = QLabel("")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setWordWrap(True)
        self._status.setMinimumHeight(40)
        self._status.setStyleSheet("font-size:12px; color:#f87171; padding:4px;")
        il.addWidget(self._status)

        il.addStretch()
        layout.addWidget(inner)

    def _input(self, placeholder: str, secret: bool = False) -> QLineEdit:
        f = QLineEdit()
        f.setPlaceholderText(placeholder)
        f.setMinimumHeight(42)
        f.setStyleSheet("""
            QLineEdit {
                background: #161920;
                border: 1px solid #2a2e38;
                border-radius: 8px;
                padding: 8px 14px;
                color: #e8eaf0;
                font-size: 13px;
            }
            QLineEdit:focus { border-color: rgba(232,255,90,0.6); }
            QLineEdit::placeholder { color: #3a3f50; }
        """)
        if secret:
            f.setEchoMode(QLineEdit.EchoMode.Password)
        return f

    def _button(self, text: str) -> QPushButton:
        b = QPushButton(text)
        b.setMinimumHeight(44)
        b.setStyleSheet("""
            QPushButton {
                background: #E8FF5A;
                color: #0d0f12;
                font-size: 14px;
                font-weight: 700;
                border: none;
                border-radius: 10px;
            }
            QPushButton:hover   { background: #d4eb3e; }
            QPushButton:pressed { background: #c0d830; }
            QPushButton:disabled{ background: #2a2e38; color: #4a5060; }
        """)
        return b

    def _build_login_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: #111318;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        self._login_email    = self._input("Email address")
        self._login_password = self._input("Password", secret=True)
        lay.addWidget(self._login_email)
        lay.addWidget(self._login_password)

        btn = self._button("Sign In")
        btn.clicked.connect(self._do_login)
        self._login_password.returnPressed.connect(self._do_login)
        lay.addWidget(btn)
        lay.addStretch()
        return w

    def _build_register_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: #111318;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        note = QLabel("Create a local app account. No social login needed here —\nyou'll connect Facebook/YouTube/TikTok separately in Settings.")
        note.setStyleSheet("font-size:11px; color:#636878; line-height:1.4;")
        note.setWordWrap(True)
        lay.addWidget(note)

        self._reg_name     = self._input("Your name (optional)")
        self._reg_email    = self._input("Email address")
        self._reg_password = self._input("Password", secret=True)
        lay.addWidget(self._reg_name)
        lay.addWidget(self._reg_email)
        lay.addWidget(self._reg_password)

        btn = self._button("Create Account")
        btn.clicked.connect(self._do_register)
        self._reg_password.returnPressed.connect(self._do_register)
        lay.addWidget(btn)
        lay.addStretch()
        return w

    def _do_login(self):
        self._run("login",
                  self._login_email.text().strip(),
                  self._login_password.text())

    def _do_register(self):
        self._run("register",
                  self._reg_email.text().strip(),
                  self._reg_password.text(),
                  self._reg_name.text().strip())

    def _run(self, mode, email, password, name=""):
        if not email or not password:
            self._set_status("Email and password are required.", "error")
            return

        self._set_status("Connecting to backend…", "warn")

        # Keep references on self so Python doesn't GC them mid-run
        self._worker = AuthWorker(mode, email, password, name, self.port)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)

        self._thread.started.connect(self._worker.run)
        self._worker.success.connect(self._on_success)
        self._worker.error.connect(self._on_error)
        self._worker.success.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.start()

    def _on_success(self, token: str):
        from core import api_client
        api_client.set_token(token)
        self._set_status("✓ Signed in!", "ok")
        self.authenticated.emit(token)
        self.accept()

    def _on_error(self, error: str):
        self._set_status(error, "error")

    def _set_status(self, msg: str, level: str):
        colors = {"ok": "#4ade80", "error": "#f87171", "warn": "#fbbf24"}
        color  = colors.get(level, "#f87171")
        self._status.setStyleSheet(
            f"font-size:11px; color:{color}; padding:4px;"
        )
        self._status.setText(msg)