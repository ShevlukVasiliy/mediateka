"""Desktop entry point. Only the local page is allowed to call the bridge."""

import json
import subprocess
import threading
import webbrowser
from pathlib import Path
from types import SimpleNamespace

import webview

from core import downloader as dl
from core import releases as nr
from core import settings
from core.jobs import Jobs

UI = Path(__file__).parent / "ui"


def page():
    return (
        (UI / "index.html")
        .read_text()
        .replace("/*STYLE*/", (UI / "style.css").read_text())
        .replace("/*SCRIPT*/", (UI / "app.js").read_text())
    )


class Bridge:
    def __init__(self):
        self._prefs = settings.load()
        self._lock = threading.RLock()
        self._cache = nr.load_cache()
        self._library = {}
        self._jobs = Jobs()
        self._client = self._account = None
        self._auth_lock = threading.Lock()

    def preferences(self):
        return self._prefs.copy()

    def save(self, values):
        with self._lock:
            new = self._prefs | {
                k: v for k, v in values.items() if k in settings.DEFAULTS
            }
            for key in ("library", "dump"):
                if key in values:
                    path = Path(values[key]).expanduser()
                    if not path.is_absolute() or (
                        key == "library" and not path.is_dir()
                    ):
                        raise ValueError(f"Проверьте путь к папке — {path}")
                    new[key] = str(path)
            settings.write(settings.PREFS, json.dumps(new, ensure_ascii=False))
            self._prefs = new
            return new

    def account(self, token=""):
        with self._auth_lock:
            if token:
                client = dl.Client(token).init(timeout=12)
                acc = dl.account_info(client)
                if not acc:
                    raise ValueError("Не удалось проверить токен Яндекс Музыки")
                settings.write(settings.TOKEN, token)
                self._account, self._client = acc, client
            elif self._account is None:
                token = settings.credential()
                if token:
                    try:
                        client = dl.Client(token).init(timeout=12)
                        self._account = dl.account_info(client)
                        if self._account:
                            self._client = client
                    except Exception:
                        pass
            return self._account or {}

    def _api(self):
        with self._auth_lock:
            if self._client is None:
                self._client = dl.Client().init(timeout=12)
            return self._client

    def scan(self):
        root = Path(self._prefs["library"])
        if not root.is_dir():
            raise ValueError(f"Выберите папку медиатеки в настройках — {root}")
        library = nr.scan_library(root)
        with self._lock:
            self._library = library
            return self._artists()

    def _artists(self):
        excluded = nr.load_exclude(settings.EXCLUDE)
        return sorted(
            [
                dict(key=k, name=v["name"], count=v["count"], excluded=k in excluded)
                for k, v in self._library.items()
                if v["count"] > 0
            ],
            key=lambda a: a["name"].casefold(),
        )

    def exclusions(self, text=None):
        if text is None:
            return settings.EXCLUDE.read_text()
        settings.write(settings.EXCLUDE, text)
        return self._artists()

    def check(self, key, opts):
        args = SimpleNamespace(
            no_singles=opts["no_singles"],
            no_remixes=opts["no_remixes"],
            since=int(opts["since"] or 0),
        )
        with self._lock:
            cache = self._cache.copy()
        name, info, missing = nr.check_artist(
            self._api(), cache, key, self._library[key], args, self._library
        )
        with self._lock:
            if key in cache and key not in self._cache:
                self._cache[key] = cache[key]
                nr.save_cache(self._cache)
        return dict(
            name=name,
            found=bool(info),
            missing=missing,
            artist_id=info["id"] if info else None,
        )

    def download(self, rows, to_music):
        if not self.account().get("plus"):
            raise ValueError(
                "Для загрузки добавьте токен аккаунта с Плюсом в настройках"
            )
        if isinstance(rows, str):
            rows = [dict(id=i, title=f"Альбом {i}") for i in dl.parse_album_ids(rows)]
        if not rows:
            raise ValueError("Укажите ссылки или номера альбомов")
        if to_music and not Path(dl.AUTO_ADD_DIR).is_dir():
            raise ValueError("Папка автоматического импорта Apple Music не найдена")
        return sum(
            self._jobs.add(
                "download",
                row["title"],
                self._client,
                album_id=int(row["id"]),
                library=self._library,
                dest_root=self._prefs["dump"],
                to_music=to_music,
            )
            for row in rows
        )

    def service(self, kind, folder, dry, artist):
        title = {
            "library": "Нумерация в Apple Music",
            "folder": "Нумерация в папке",
            "fix": "Исправление тегов",
        }[kind]
        if kind != "library" and not Path(folder).is_dir():
            raise ValueError("Выберите существующую папку")
        return self._jobs.add(
            kind,
            title,
            None if kind == "fix" else self._api(),
            folder=folder,
            dry=dry,
            artist=artist,
        )

    def jobs(self, clear=False):
        return self._jobs.snapshot(clear)

    def choose(self):
        choice = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        return choice[0] if choice else None

    def export(self, rows, copy):
        results = [(r["name"], r["missing"]) for r in rows if r["missing"]]
        links = nr.render_links(results)
        if copy:
            subprocess.run(["/usr/bin/pbcopy"], text=True, input=links, check=True)
            return "Ссылки скопированы"
        folder = self.choose()
        if folder:
            report = nr.render_report(
                results, [r["name"] for r in rows if r.get("found") is False]
            )
            for name, text in (("missing.md", report), ("links.txt", links)):
                settings.write(Path(folder) / name, text)
            return f"Отчёт и ссылки сохранены в {folder}"

    def visit(self, kind, number):
        if kind in ("album", "artist"):
            webbrowser.open(f"https://music.yandex.ru/{kind}/{int(number)}")


def main():
    bridge = Bridge()
    window = webview.create_window(
        "Медиатека",
        html=page(),
        js_api=bridge,
        width=1060,
        height=720,
        min_size=(680, 480),
    )
    bridge._window = window

    def closing():
        # Cocoa is already on its event thread here. Use its built-in quit prompt.
        window.confirm_close = bool(bridge._jobs.tasks.unfinished_tasks)

    window.events.closing += closing
    webview.start(
        gui="cocoa",
        localization={
            "global.quitConfirmation": "Завершить работу и прервать текущие задачи?",
            "global.quit": "Завершить",
            "global.cancel": "Отмена",
        },
    )


if __name__ == "__main__":
    main()
