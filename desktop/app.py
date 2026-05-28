"""
app.py — OmniPublish Studio entry point.
Run: python app.py
"""
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from core.config_store import get


def load_stylesheet(app: QApplication) -> None:
    qss_path = Path(__file__).parent / "assets" / "style.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))
        print(f"[ok] Stylesheet loaded from {qss_path}")
    else:
        print(f"[warn] No stylesheet at {qss_path} — using fallback")
        # Minimal fallback so text is visible
        app.setStyleSheet("""
            * { color: #e8eaf0; }
            QMainWindow, QDialog, QWidget { background-color: #0d0f12; }
            QLabel { color: #e8eaf0; background: transparent; }
            QPushButton {
                background: #1a1d24; border: 1px solid #2a2e38;
                border-radius: 6px; padding: 7px 14px; color: #e8eaf0;
            }
            QPushButton:hover { background: #22262f; }
            QLineEdit, QTextEdit, QPlainTextEdit {
                background: #161920; border: 1px solid #2a2e38;
                border-radius: 6px; padding: 6px 10px; color: #e8eaf0;
            }
            QListWidget {
                background: #111318; border: 1px solid #1e2128;
                color: #e8eaf0;
            }
            QListWidget::item:selected { background: rgba(232,255,90,0.15); }
            QTabWidget::pane { background: #111318; border: 1px solid #1e2128; }
            QTabBar::tab { background: transparent; color: #636878; padding: 8px 16px; }
            QTabBar::tab:selected { color: #E8FF5A; }
            QScrollBar:vertical { background: #0d0f12; width: 6px; }
            QScrollBar::handle:vertical { background: #2a2e38; border-radius: 3px; }
            QProgressBar { background: #1e2128; border: none; border-radius: 3px; height: 4px; }
            QProgressBar::chunk { background: #E8FF5A; border-radius: 3px; }
            QComboBox {
                background: #161920; border: 1px solid #2a2e38;
                border-radius: 6px; padding: 6px 10px; color: #e8eaf0;
            }
        """)


def main():
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")

    app = QApplication(sys.argv)
    app.setApplicationName("OmniPublish Studio")
    app.setApplicationVersion("1.0.0")

    # Set default font
    font = QFont("Segoe UI", 10)
    app.setFont(font)

    # Load stylesheet
    load_stylesheet(app)

    # Check backend folder exists
    backend_dir = Path(__file__).parent.parent / "backend"
    if not backend_dir.exists():
        QMessageBox.critical(
            None, "Backend Not Found",
            f"Cannot find backend at:\n{backend_dir}\n\n"
            "Make sure the folder structure is:\n"
            "  onmi/\n  ├── backend/\n  └── desktop/"
        )
        sys.exit(1)

    # Get backend port from config
    port = get("BACKEND_PORT") or "8000"

    # Import here after path is set
    from ui.login_dialog import LoginDialog
    from ui.main_window import MainWindow

    # Build main window first (starts backend detection in background)
    main_win = MainWindow()

    # Show login dialog
    login = LoginDialog(port=port)

    def on_authenticated(token: str):
        main_win.show()

    login.authenticated.connect(on_authenticated)

    result = login.exec()
    if result != QDialog.DialogCode.Accepted:
        main_win._backend.stop()
        sys.exit(0)

    sys.exit(app.exec())


if __name__ == "__main__":
    # Fix imports
    from PySide6.QtWidgets import QDialog
    main()