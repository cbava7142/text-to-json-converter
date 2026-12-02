"""Launch the local web UI in a browser window."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import dataclass
from pathlib import Path

import uvicorn

from .api import app

_BROWSER_CANDIDATES = (
    "google-chrome",
    "google-chrome-stable",
    "brave-browser",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
)


@dataclass
class LocalServer:
    server: uvicorn.Server
    thread: threading.Thread
    listener: socket.socket
    port: int

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=5)
        self.listener.close()


def _find_browser() -> str | None:
    configured = os.environ.get("TEXT_TO_JSON_BROWSER")
    if configured:
        resolved = shutil.which(configured)
        if resolved:
            return resolved
    for candidate in _BROWSER_CANDIDATES:
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    return None


def _start_server() -> LocalServer:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="error",
        access_log=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(
        target=server.run,
        kwargs={"sockets": [listener]},
        name="text-to-json-api",
        daemon=True,
    )
    thread.start()

    deadline = time.monotonic() + 10
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=2)
        listener.close()
        raise RuntimeError("The local Text-to-JSON server did not start")
    return LocalServer(server=server, thread=thread, listener=listener, port=port)


def _show_error(message: str) -> None:
    zenity = shutil.which("zenity")
    if zenity:
        subprocess.run(
            [zenity, "--error", "--title=Text to JSON Converter", f"--text={message}"],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    notify_send = shutil.which("notify-send")
    if notify_send:
        subprocess.run(
            [notify_send, "Text to JSON Converter", message],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    print(f"Text to JSON Converter: {message}", file=sys.stderr)


def main() -> int:
    browser = _find_browser()
    server: LocalServer | None = None
    browser_process: subprocess.Popen[bytes] | None = None
    try:
        server = _start_server()
        url = f"http://127.0.0.1:{server.port}/"
        if browser is None:
            try:
                opened = webbrowser.open(url)
            except webbrowser.Error:
                return 1
            if not opened:
                return 1
            server.thread.join()
            return 0

        profile_root = Path(
            os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")
        )
        profile = profile_root / "text-to-json-converter" / "browser-profile"
        profile.mkdir(parents=True, exist_ok=True)
        browser_process = subprocess.Popen(
            [
                browser,
                f"--app={url}",
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        result = browser_process.wait()
        if result:
            _show_error("The browser app window could not be opened.")
        return result
    except (OSError, RuntimeError) as exc:
        _show_error(str(exc))
        return 1
    finally:
        if browser_process is not None and browser_process.poll() is None:
            browser_process.terminate()
            try:
                browser_process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                browser_process.kill()
                browser_process.wait()
        if server is not None:
            server.stop()


if __name__ == "__main__":
    raise SystemExit(main())
