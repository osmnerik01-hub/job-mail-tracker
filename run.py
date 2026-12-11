"""Başvuru Radar launcher."""

from __future__ import annotations

import socket
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from app.config import HOST, PORT


def _open_browser() -> None:
    time.sleep(1.5)
    webbrowser.open(f"http://{HOST}:{PORT}")


def _server_running() -> bool:
    """Is Başvuru Radar already running on the same host/port?"""
    try:
        with urllib.request.urlopen(
            f"http://{HOST}:{PORT}/api/status", timeout=1.5
        ) as response:
            return response.status == 200
    except Exception:
        return False


def _port_free() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((HOST, PORT))
            return True
        except OSError:
            return False


def main() -> None:
    if _server_running():
        print(f"\n  Application tracker is already running →  http://{HOST}:{PORT}")
        print("  Opening the dashboard in your browser...\n")
        webbrowser.open(f"http://{HOST}:{PORT}")
        return

    if not _port_free():
        print(
            f"\n  ERROR: Port {PORT} is already in use by another application."
            "\n  Choose a different port in .env, for example JMT_PORT=8010.\n"
        )
        return

    threading.Thread(target=_open_browser, daemon=True).start()
    print(f"\n  Application tracker is running →  http://{HOST}:{PORT}\n")
    uvicorn.run("app.main:app", host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
