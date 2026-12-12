"""Open a temporary WebKit window and exercise the actual Python bridge without an API token."""

import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import webview

from app import Bridge, page
from core import settings, storage


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        music = root / "music"
        song = music / "Пример" / "Альбом" / "Песня.mp3"
        song.parent.mkdir(parents=True)
        song.touch()
        storage.DB_PATH = root / "test.db"
        settings.EXCLUDE = root / "excluded.txt"
        settings.PREFS = root / "prefs.json"
        settings.DEFAULTS["library"] = str(music)
        settings.EXCLUDE.touch()
        bridge = Bridge()
        window = webview.create_window(
            "Проверка Медиатеки", html=page(), js_api=bridge, width=680, height=480
        )
        bridge._window = window
        passed = []

        def test():
            try:
                for _ in range(50):
                    if (
                        window.evaluate_js(
                            'document.querySelectorAll(".artist").length'
                        )
                        == 1
                    ):
                        break
                    time.sleep(0.2)
                else:
                    print(
                        "Not ready:",
                        window.evaluate_js(
                            'document.getElementById("summary").textContent'
                        ),
                    )
                    return
                window.evaluate_js(
                    'document.querySelector(".artist").click();document.getElementById("prefs").click()'
                )
                assert window.evaluate_js(
                    'document.querySelector("dialog").open && !document.querySelector("#run").disabled'
                )
                assert window.evaluate_js(
                    'document.body.scrollWidth<=innerWidth && document.querySelector("#content").scrollWidth<=document.querySelector("#content").clientWidth'
                )
                time.sleep(0.4)
                assert bridge.preferences()["selected"] == ["пример"]
                passed.append(True)
            finally:
                window.destroy()

        with patch.object(settings, "credential", return_value=None):
            webview.start(test, gui="cocoa")
        assert passed
        print("WebKit OK")


if __name__ == "__main__":
    main()
