# OmniPublish Studio — Desktop App Setup

Built with **PySide6** (Qt6). Native Windows / macOS / Linux.  
No Electron. No browser. No Node.js.

---

## Project layout

```
omnipublish/
├── backend/              ← FastAPI server (auto-started by the desktop app)
└── desktop/              ← PySide6 desktop app  ← YOU ARE HERE
    ├── app.py            ← Entry point: python app.py
    ├── run.bat           ← Windows one-click launcher
    ├── run.sh            ← macOS/Linux one-click launcher
    ├── requirements.txt  ← PySide6, httpx, keyring
    ├── assets/
    │   └── style.qss     ← Dark theme stylesheet
    ├── core/
    │   ├── config_store.py   ← Reads/writes all settings (OS keychain + JSON)
    │   ├── backend_manager.py← Spawns/kills the FastAPI backend subprocess
    │   └── api_client.py     ← HTTP calls to the backend
    └── ui/
        ├── main_window.py    ← Main window: sidebar + page stack + log panel
        ├── composer_page.py  ← Composer: platforms, accounts, media, caption, publish
        ├── settings_page.py  ← Settings: all API keys configured via GUI
        ├── log_panel.py      ← Real-time colored log sidebar
        └── login_dialog.py   ← Login / Register dialog
```

---

## One-time setup

```bash
cd omnipublish/desktop

# Windows
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt

# macOS / Linux
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

> The backend venv must also exist. If you haven't done it yet:
> ```bash
> cd omnipublish/backend
> python -m venv venv
> venv\Scripts\activate  (or source venv/bin/activate)
> pip install -r requirements.txt
> ```

---

## Run it

```bash
# Windows — double-click or:
run.bat

# macOS / Linux
./run.sh

# Or manually:
cd desktop
source venv/bin/activate
python app.py
```

---

## What happens when you open the app

```
app.py starts
    ↓
Dark themed window appears
    ↓
BackendManager writes backend/.env from your saved settings
BackendManager spawns uvicorn (FastAPI) in background
    ↓
Login dialog appears  (backend warms up while you type)
    ↓
Sign in / Register
    ↓
Main window opens:
  ┌──────────────┬────────────────────────────┬──────────────┐
  │   Sidebar    │       Composer Page         │  System Log  │
  │  Composer    │  • Platform toggles         │              │
  │  Settings    │  • Account selector         │  Real-time   │
  │              │  • Drag & drop media        │  colored     │
  │  ⬤ Backend  │  • Caption + AI optimize   │  log stream  │
  │  running     │  • 🚀 Publish Now           │              │
  └──────────────┴────────────────────────────┴──────────────┘
    ↓
Close window → backend killed automatically
```

---

## Configuring API keys (no .env editing ever)

1. Open the app
2. Click **Settings** in the sidebar
3. Fill in your keys under each tab:
   - **Facebook** → App ID + App Secret
   - **YouTube** → Google Client ID + Secret
   - **TikTok** → Client Key + Secret
   - **AI (Anthropic)** → API Key
4. Click **Save & Apply**
5. The app writes `backend/.env` automatically and restarts the backend

Sensitive values (secrets, API keys) are stored in:
- **Windows**: Windows Credential Manager
- **macOS**: Keychain
- **Linux**: Secret Service (gnome-keyring / KWallet)

They are **never** written to disk in plain text.

---

## Connecting social accounts

After setting up API keys, connect your accounts via OAuth:

1. In the Composer, toggle **Facebook / YouTube / TikTok**
2. Click **Connect** next to the platform
3. Your browser opens the platform's OAuth login page
4. After approving, the account appears in the account list
5. Select it and start publishing

---

## Build a standalone .exe (Windows)

```bash
pip install pyinstaller
pyinstaller --onefile --windowed --name "OmniPublish Studio" app.py
```

The `.exe` will be in `dist/`. Note: the backend still needs Python + its venv
on the same machine unless you bundle it separately.
