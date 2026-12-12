"""Serialise writes to the music library. Checks can run independently."""

import queue
import threading

from . import apple_music
from . import downloader as dl


class Jobs:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()
        self.tasks = queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def snapshot(self, clear=False):
        with self.lock:
            if clear:
                self.items = [
                    j for j in self.items if j["state"] in ("running", "queued")
                ]
            return [j.copy() for j in self.items]

    def add(self, kind, title, client=None, **params):
        with self.lock:
            album = params.get("album_id")
            if album and any(
                j["album"] == album and j["state"] in ("queued", "running")
                for j in self.items
            ):
                return False
            job = dict(
                title=title, album=album, state="queued", done=0, total=0, text=""
            )
            self.items.append(job)
            self.tasks.put((job, kind, client, params))
            return True

    def _run(self):
        while True:
            job, kind, client, params = self.tasks.get()
            job.update(state="running")

            def progress(done, total, title):
                job.update(done=done, total=total, text=title)

            try:
                if kind == "download":
                    result = dl.download_missing(client, progress=progress, **params)
                else:
                    if kind == "fix":
                        stats = dl.fix_folder(params["folder"], progress)
                    elif kind == "folder":
                        stats = dl.order_folder(
                            client, params["folder"], progress, dry_run=params["dry"]
                        )
                    else:
                        stats = apple_music.order_library(
                            client,
                            progress,
                            dry_run=params["dry"],
                            artist_filter=params["artist"] or None,
                        )
                    action = (
                        "К изменению" if params["dry"] and kind != "fix" else "Изменено"
                    )
                    result = f"{action} {stats['fixed']} · ошибок {stats['errors']}"
                    job.update(log=stats["log"])
                job.update(state="done", text=result)
            except Exception as error:
                job.update(state="error", text=str(error))
            finally:
                self.tasks.task_done()
