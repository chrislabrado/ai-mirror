from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAIN = (ROOT / "electron" / "main.ts").read_text(encoding="utf-8")
SECURITY = (ROOT / "electron" / "security.ts").read_text(encoding="utf-8")
PRELOAD = (ROOT / "electron" / "preload.ts").read_text(encoding="utf-8")
SOURCES = (ROOT / "electron" / "sources.ts").read_text(encoding="utf-8")


def test_electron_security_and_ipc() -> None:
    assert "contextIsolation: true" in SECURITY
    assert "nodeIntegration: false" in SECURITY
    assert "sandbox: true" in SECURITY
    assert "webSecurity: true" in SECURITY
    assert "WINDOW_WEB_PREFERENCES" in MAIN
    assert "requestSingleInstanceLock" in MAIN

    assert "default-src 'self'" in SECURITY
    assert "unsafe-eval" not in SECURITY
    assert "CONTENT_SECURITY_POLICY" in MAIN

    for channel in (
        "sources.pick",
        "sources.list",
        "ingest.start",
        "ingest.progress",
        "corpus.summary",
        "run.start",
        "run.get",
        "findings.list",
        "settings.get",
        "settings.set",
        "tour.complete",
    ):
        assert channel in PRELOAD
        assert channel in MAIN

    assert "rejectArbitraryPath" in MAIN
    assert "requireRegistered" in MAIN
    assert "Arbitrary filesystem paths are not accepted from the renderer." in SOURCES
    assert "showOpenDialog" in MAIN
    assert "127.0.0.1" in (ROOT / "electron" / "sidecar.ts").read_text(encoding="utf-8")
