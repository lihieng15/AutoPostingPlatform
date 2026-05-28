"""
core/backend_manager.py — Backend connection manager.

Two modes:
  MANUAL (default) — backend is already running (you started it yourself).
                     This just checks /health and marks it ready.
  AUTO             — spawns uvicorn as a subprocess (optional, can be unreliable).

For local use, always run the backend manually:
  cd /d/onmi/backend
  source venv/Scripts/activate
  uvicorn main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import httpx

from core.config_store import get

LOG_CALLBACK = Callable[[str, str], None]


class BackendManager:
    def __init__(self, log_fn: LOG_CALLBACK | None = None):
        self._process: subprocess.Popen | None = None
        self._status  = "stopped"
        self._log     = log_fn or (lambda msg, lvl: print(f"[{lvl}] {msg}"))
        self._thread:  threading.Thread | None = None

    @property
    def status(self) -> str:
        return self._status

    @property
    def is_running(self) -> bool:
        return self._status == "running"

    def _health_url(self) -> str:
        port = get("BACKEND_PORT") or "8000"
        return f"http://127.0.0.1:{port}/health"

    # ── Start: first check if already running, then try to spawn ─────────────

    def start(self, on_ready: Callable | None = None,
              on_error: Callable | None = None) -> None:
        """
        1. If backend is already running (manual start) → mark ready immediately.
        2. If not running → try to spawn it automatically.
        3. If spawn fails → report error so user knows to start it manually.
        """
        self._status = "starting"
        self._thread = threading.Thread(
            target=self._start_worker,
            args=(on_ready, on_error),
            daemon=True,
        )
        self._thread.start()

    def _start_worker(self, on_ready, on_error) -> None:
        port = get("BACKEND_PORT") or "8000"
        health = self._health_url()

        # ── Phase 1: check if already running (manual start) ─────────────────
        self._log("Checking if backend is already running…", "info")
        try:
            r = httpx.get(health, timeout=3)
            if r.status_code == 200:
                self._status = "running"
                self._log("✅ Backend already running (manual mode)", "success")
                if on_ready:
                    on_ready()
                return
        except Exception:
            pass  # not running yet — try to spawn it

        # ── Phase 2: try to spawn it automatically ────────────────────────────
        self._log("Backend not detected. Attempting auto-start…", "warn")

        backend_dir = Path(__file__).parent.parent.parent / "backend"
        if not backend_dir.exists():
            msg = (
                f"Backend folder not found at {backend_dir}\n"
                "Please start the backend manually:\n"
                "  cd /d/onmi/backend\n"
                "  source venv/Scripts/activate\n"
                "  uvicorn main:app --host 127.0.0.1 --port 8000"
            )
            self._status = "error"
            self._log(msg, "error")
            if on_error:
                on_error(msg)
            return

        # Find python in venv
        venv_dir = backend_dir / "venv"
        if sys.platform == "win32":
            python_bin = venv_dir / "Scripts" / "python.exe"
        else:
            python_bin = venv_dir / "bin" / "python"

        if not python_bin.exists():
            msg = (
                "Backend venv not found. Please run:\n"
                "  cd /d/onmi/backend\n"
                "  python -m venv venv\n"
                "  venv\\Scripts\\activate\n"
                "  pip install -r requirements.txt\n\n"
                "Then start manually:\n"
                "  uvicorn main:app --host 127.0.0.1 --port 8000"
            )
            self._status = "error"
            self._log(msg, "error")
            if on_error:
                on_error(msg)
            return

        try:
            self._log(f"Spawning uvicorn on port {port}…", "info")
            self._process = subprocess.Popen(
                [str(python_bin), "-m", "uvicorn", "main:app",
                 "--host", "127.0.0.1",
                 "--port", port,
                 "--log-level", "warning"],
                cwd=str(backend_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )

            # Stream logs in background
            threading.Thread(
                target=self._stream_logs,
                args=(self._process,),
                daemon=True,
            ).start()

            # Poll until ready
            deadline = time.time() + 30
            while time.time() < deadline:
                if self._process.poll() is not None:
                    raise RuntimeError("uvicorn exited unexpectedly")
                try:
                    r = httpx.get(health, timeout=2)
                    if r.status_code == 200:
                        self._status = "running"
                        self._log("✅ Backend started automatically", "success")
                        if on_ready:
                            on_ready()
                        return
                except Exception:
                    pass
                time.sleep(0.6)

            raise TimeoutError("Backend did not respond within 30s")

        except Exception as exc:
            self._status = "error"
            msg = (
                f"Auto-start failed: {exc}\n\n"
                "Start the backend manually in a separate terminal:\n"
                "  cd /d/onmi/backend\n"
                "  source venv/Scripts/activate\n"
                "  uvicorn main:app --host 127.0.0.1 --port 8000 --reload"
            )
            self._log(msg, "error")
            if on_error:
                on_error(str(exc))

    def _stream_logs(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                self._log(line, "info")

    # ── Stop ──────────────────────────────────────────────────────────────────

    def stop(self) -> None:
        """Only kills process if WE spawned it. Leaves manually-started backend alone."""
        if self._process and self._process.poll() is None:
            self._log("Stopping backend…", "info")
            self._process.terminate()
            try:
                self._process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._process.kill()
        self._process = None
        self._status  = "stopped"

    # ── Restart ───────────────────────────────────────────────────────────────

    def restart(self, on_ready=None, on_error=None) -> None:
        self.stop()
        time.sleep(0.5)
        self.start(on_ready=on_ready, on_error=on_error)