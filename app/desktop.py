"""
Native desktop popup window for Orion.

Starts the local API server, then opens a self-standing window (not a browser tab).
Close the window or use Stop inside the app to quit.
"""

from __future__ import annotations

import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.brand import PRODUCT_FULL, PRODUCT_NAME

HOST = "127.0.0.1"
PORT = 8787
URL = f"http://{HOST}:{PORT}"


def _port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def _run_server() -> None:
    import uvicorn
    from app.main import app

    uvicorn.run(app, host=HOST, port=PORT, log_level="warning", access_log=False)


def main() -> int:
    # Ensure DB ready
    from app.db import init_db

    init_db()

    server_thread = None
    if not _port_open(HOST, PORT):
        server_thread = threading.Thread(target=_run_server, daemon=True, name="gct-api")
        server_thread.start()
        deadline = time.time() + 40
        while not _port_open(HOST, PORT):
            if time.time() > deadline:
                print("ERROR: server failed to start", file=sys.stderr)
                return 1
            time.sleep(0.2)

    try:
        import webview
    except ImportError:
        # Fallback: open default browser
        import webbrowser

        webbrowser.open(URL)
        print("pywebview not installed — opened browser. pip install pywebview")
        print("Server at", URL, "— press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0

    icon = ROOT / "assets" / "app.ico"
    window = webview.create_window(
        title=PRODUCT_FULL,
        url=URL,
        width=1280,
        height=860,
        min_size=(900, 640),
        background_color="#070b14",
        text_select=True,
    )
    # Best-effort window icon (platform-dependent)
    try:
        if icon.exists() and hasattr(window, "icon"):
            window.icon = str(icon)
    except Exception:
        pass
    # On close, process exits (daemon server dies with it)
    webview.start(gui=None, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
