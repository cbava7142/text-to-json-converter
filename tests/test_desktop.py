import urllib.request

from text_to_json_converter import desktop


def test_desktop_server_uses_free_loopback_port_and_stops():
    local_server = desktop._start_server()
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{local_server.port}/", timeout=2
        ) as response:
            assert response.status == 200
            assert b"Text to JSON Converter" in response.read()
    finally:
        local_server.stop()

    assert not local_server.thread.is_alive()
    assert local_server.listener.fileno() == -1


def test_browser_can_be_selected_with_environment_variable(monkeypatch):
    monkeypatch.setenv("TEXT_TO_JSON_BROWSER", "/custom/chromium")
    monkeypatch.setattr(desktop.shutil, "which", lambda value: value)

    assert desktop._find_browser() == "/custom/chromium"


def test_browser_search_uses_preferred_order(monkeypatch):
    monkeypatch.delenv("TEXT_TO_JSON_BROWSER", raising=False)
    calls = []

    def which(candidate):
        calls.append(candidate)
        return f"/usr/bin/{candidate}" if candidate in {
            "google-chrome",
            "brave-browser",
            "chromium",
        } else None

    monkeypatch.setattr(desktop.shutil, "which", which)

    assert desktop._find_browser() == "/usr/bin/google-chrome"
    assert calls == ["google-chrome"]


def test_browser_search_checks_all_supported_names(monkeypatch):
    monkeypatch.delenv("TEXT_TO_JSON_BROWSER", raising=False)
    calls = []
    monkeypatch.setattr(desktop.shutil, "which", lambda name: calls.append(name))

    assert desktop._find_browser() is None
    assert calls == [
        "google-chrome",
        "google-chrome-stable",
        "brave-browser",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
    ]


def test_main_falls_back_to_default_browser_without_error_dialog(monkeypatch):
    class FakeThread:
        def __init__(self):
            self.joined = False

        def join(self):
            self.joined = True

    class FakeServer:
        def __init__(self):
            self.port = 12345
            self.thread = FakeThread()
            self.stopped = False

        def stop(self):
            self.stopped = True

    local_server = FakeServer()
    opened_urls = []

    def fail_if_error_dialog(message):
        raise AssertionError(message)

    monkeypatch.setattr(desktop, "_find_browser", lambda: None)
    monkeypatch.setattr(desktop, "_start_server", lambda: local_server)
    monkeypatch.setattr(
        desktop.webbrowser, "open", lambda url: opened_urls.append(url) or True
    )
    monkeypatch.setattr(desktop, "_show_error", fail_if_error_dialog)

    assert desktop.main() == 0
    assert opened_urls == ["http://127.0.0.1:12345/"]
    assert local_server.thread.joined
    assert local_server.stopped
