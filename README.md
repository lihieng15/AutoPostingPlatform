# OmniPublish Studio

Native desktop app for publishing videos and images to Facebook, YouTube,
and TikTok simultaneously — built with PySide6 + FastAPI.

No browser. No web UI. Just open the app and post.

---

## Project structure

```
omnipublish/
├── backend/                      FastAPI backend (auto-started by the desktop app)
│   ├── main.py                   App entry, CORS, lifespan hooks
│   ├── config.py                 Auto DB: SQLite locally, PostgreSQL in production
│   ├── database.py               Async SQLAlchemy engine
│   ├── models.py                 ORM tables: User, SocialAccount, OAuthToken, Post
│   ├── requirements.txt
│   ├── core/
│   │   ├── security.py           JWT, bcrypt, token encryption
│   │   └── deps.py               FastAPI dependencies (get_current_user)
│   ├── routers/
│   │   ├── auth.py               OAuth2 callbacks — Meta, Google, TikTok
│   │   ├── publish.py            Upload pipeline — 2GB guard, chunked stream, SSE log
│   │   ├── accounts.py           Connected accounts CRUD
│   │   └── ai.py                 Claude AI caption optimizer
│   └── services/
│       ├── meta.py               Facebook resumable video upload
│       ├── youtube.py            YouTube chunked resumable upload
│       ├── tiktok.py             TikTok Direct Post API
│       └── token_refresh.py      APScheduler proactive token refresh
│
└── desktop/                      PySide6 native desktop application
    ├── app.py                    Entry point — python app.py
    ├── run.bat                   Windows one-click launcher
    ├── run.sh                    macOS / Linux launcher
    ├── requirements.txt          PySide6, httpx, keyring
    ├── assets/
    │   └── style.qss             Qt6 dark theme stylesheet
    ├── core/
    │   ├── config_store.py       Settings: OS Keychain + ~/.omnipublish/settings.json
    │   ├── backend_manager.py    Spawns/kills uvicorn subprocess
    │   └── api_client.py         HTTP client to FastAPI
    └── ui/
        ├── main_window.py        3-column layout: sidebar, pages, log panel
        ├── composer_page.py      Platform toggles, accounts, media drop, caption, publish
        ├── settings_page.py      All API keys configured via GUI — no .env editing
        ├── log_panel.py          Real-time colored log panel
        └── login_dialog.py       Login / register dialog
```

---

## One-time setup

### 1. Backend

```bash
cd omnipublish/backend
python -m venv venv

# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Desktop app

```bash
cd omnipublish/desktop
python -m venv venv

# Windows
venv\Scripts\activate
# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

---

## Run every day

**Windows** — double-click `desktop/run.bat`

**macOS / Linux**
```bash
cd omnipublish/desktop
./run.sh
```

Or manually:
```bash
cd omnipublish/desktop
source venv/bin/activate   # (or venv\Scripts\activate on Windows)
python app.py
```

### What happens automatically
1. App writes `backend/.env` from your saved settings
2. Backend (uvicorn) starts in the background
3. Login dialog appears
4. Main window opens — you can publish
5. Close the app → backend killed cleanly

---

## Configure API keys (first launch)

You never edit `.env` by hand. Do this instead:

1. Open the app → click **Settings** in the sidebar
2. Fill in your keys under each tab:

| Tab | What you need |
|-----|---------------|
| Facebook | App ID + App Secret from developers.facebook.com |
| YouTube | Client ID + Secret from console.cloud.google.com |
| TikTok | Client Key + Secret from developers.tiktok.com |
| AI (Anthropic) | API Key from console.anthropic.com |

3. Click **Save & Apply**
4. Done — keys stored securely in your OS keychain

---

## Connect social accounts (after setting API keys)

1. Toggle a platform in the Composer (Facebook / YouTube / TikTok)
2. Click **Connect** next to the platform name
3. Browser opens the OAuth login page
4. Approve → account appears in the list
5. Select it and publish

---

## Daily publishing workflow

```
Open app (double-click run.bat)
    ↓
Sign in
    ↓
Toggle platforms (Facebook / YouTube / TikTok)
Select accounts / pages
Drop your video or image file
Write caption  →  optionally click ✨ Optimize with AI
Click 🚀 Publish Now
    ↓
Watch real-time log panel on the right
    ↓
Done — close the app
```

---

## Database

- **Local use** → SQLite, zero setup, file saved at `backend/omnipublish.db`
- **Production** → Set `POSTGRES_HOST` in Settings → PostgreSQL used automatically
# AutoPostingPlatform
# AutoPostingPlatform
