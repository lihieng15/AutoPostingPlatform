"""
ui/log_panel.py — Real-time system event log panel (right sidebar).
Receives log entries from the composer, backend manager, and SSE stream.
"""

from __future__ import annotations

from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QFrame,
)
from PySide6.QtCore import Qt, Signal, Slot, QMetaObject, Q_ARG
from PySide6.QtGui import QTextCharFormat, QColor, QTextCursor, QFont


LOG_COLORS = {
    "success": "#4ade80",
    "error":   "#f87171",
    "warn":    "#fbbf24",
    "info":    "#8892a4",
}

LOG_PREFIX = {
    "success": "✓",
    "error":   "✗",
    "warn":    "⚠",
    "info":    "›",
}


class LogPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("log_panel")
        self.setMinimumWidth(300)
        self.setMaximumWidth(360)
        self._build_ui()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ── Header ────────────────────────────────────────────────────────────
        header = QFrame()
        header.setObjectName("log_header")
        header.setFixedHeight(44)
        hlayout = QHBoxLayout(header)
        hlayout.setContentsMargins(14, 0, 10, 0)
        hlayout.setSpacing(8)

        # Live indicator dot
        self._dot = QLabel("●")
        self._dot.setStyleSheet("color: #2a2e38; font-size: 10px;")
        hlayout.addWidget(self._dot)

        title = QLabel("SYSTEM LOG")
        title.setObjectName("log_title")
        hlayout.addWidget(title)
        hlayout.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.setStyleSheet(
            "background: transparent; border: none; color: #4a5060;"
            "font-size: 11px; padding: 2px 6px;"
        )
        clear_btn.clicked.connect(self.clear)
        hlayout.addWidget(clear_btn)
        layout.addWidget(header)

        # ── Log view ──────────────────────────────────────────────────────────
        self._log = QPlainTextEdit()
        self._log.setObjectName("log_view")
        self._log.setReadOnly(True)
        self._log.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        font = QFont("JetBrains Mono", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self._log.setFont(font)
        layout.addWidget(self._log, 1)

        # Initial message
        self.append("OmniPublish Studio ready.", "info")

    def set_live(self, live: bool):
        """Toggle the live indicator dot."""
        self._dot.setStyleSheet(
            f"color: {'#4ade80' if live else '#2a2e38'}; font-size: 10px;"
        )

    @Slot(str, str)
    def append(self, message: str, level: str = "info"):
        """Thread-safe log append. Can be called from any thread."""
        # If called from non-GUI thread, marshal to GUI thread
        if not self._is_gui_thread():
            QMetaObject.invokeMethod(
                self, "_append_safe",
                Qt.ConnectionType.QueuedConnection,
                Q_ARG(str, message),
                Q_ARG(str, level),
            )
            return
        self._append_safe(message, level)

    def _is_gui_thread(self) -> bool:
        from PySide6.QtCore import QCoreApplication, QThread
        return QThread.currentThread() is QCoreApplication.instance().thread()

    @Slot(str, str)
    def _append_safe(self, message: str, level: str):
        ts      = datetime.now().strftime("%H:%M:%S")
        prefix  = LOG_PREFIX.get(level, "›")
        color   = LOG_COLORS.get(level, "#8892a4")

        cursor = self._log.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)

        # Timestamp in muted color
        fmt_ts = QTextCharFormat()
        fmt_ts.setForeground(QColor("#3a3f4f"))
        cursor.setCharFormat(fmt_ts)
        cursor.insertText(f"[{ts}] ")

        # Prefix icon
        fmt_prefix = QTextCharFormat()
        fmt_prefix.setForeground(QColor(color))
        cursor.setCharFormat(fmt_prefix)
        cursor.insertText(f"{prefix} ")

        # Message
        fmt_msg = QTextCharFormat()
        fmt_msg.setForeground(QColor(color))
        cursor.setCharFormat(fmt_msg)
        cursor.insertText(message + "\n")

        # Reset format
        cursor.setCharFormat(QTextCharFormat())
        self._log.setTextCursor(cursor)
        self._log.ensureCursorVisible()

    def clear(self):
        self._log.clear()
        self.append("Log cleared.", "info")
