import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch

from core import downloader, library, releases, storage


def track(title, version=None, available=True):
    return N(title=title, version=version, available=available, artists=[N(name="A")])


def album(volumes, title="Record", version=None):
    return N(
        id=42,
        title=title,
        version=version,
        artists=[N(id=1, name="A", various=False)],
        volumes=volumes,
        type="album",
        year=2024,
        release_date="2024-01-01",
        track_count=sum(map(len, volumes)),
        cover_uri=None,
        genre=None,
        labels=[],
    )


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = patch.object(storage, "DB_PATH", Path(self.tmp.name) / "cache.sqlite")
        self.db.start()
        self.addCleanup(self.db.stop)

    def scan(self, rows):
        root = Path(self.tmp.name) / "music"
        tags = {}
        for i, (alb, title, disc, num) in enumerate(rows):
            p = root / "A" / alb / f"{i}.mp3"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
            tags[str(p)] = {
                "albumartist": ["A"],
                "artist": ["A, B"],
                "album": [alb],
                "title": [title],
                "discnumber": [str(disc)],
                "tracknumber": [str(num)],
            }
        with patch.object(
            library, "MutagenFile", side_effect=lambda p, easy: N(tags=tags[str(p)])
        ):
            return library.scan_library(root)

    def test_partial_disc_version_and_collaboration(self):
        lib = self.scan(
            [
                ("Record", "Same", 1, 1),
                ("Record", "Different (Live)", 1, 2),
                ("Other", "Lost", 1, 1),
            ]
        )
        alb = album(
            [
                [track("Same"), track("Different", "Live")],
                [track("Same"), track("Lost", available=False)],
            ]
        )
        client = N(
            artists_direct_albums=lambda *a, **k: N(albums=[alb], pager=None),
            albums_with_tracks=lambda _: alb,
        )
        args = N(no_singles=False, no_remixes=False, since=None)
        _, _, missing = releases.check_artist(
            client, {"a": {"id": 1, "name": "A"}}, "a", lib["a"], args
        )
        self.assertTrue(missing[0]["partial"])
        self.assertEqual(
            [
                (x["disc"], x["number"], x["available"])
                for x in missing[0]["missing_tracks"]
            ],
            [(2, 1, True), (2, 2, False)],
        )
        self.assertEqual(lib["b"]["count"], 0)
        self.assertTrue(lib["b"]["records"])

    def test_version_not_conflated_and_missing_album_no_fetch(self):
        lib = self.scan([("Record (Live)", "Song", 1, 1)])
        alb = album([[track("Song")]])
        client = N(
            artists_direct_albums=lambda *a, **k: N(albums=[alb], pager=None),
            albums_with_tracks=lambda _: self.fail("unnecessary fetch"),
        )
        args = N(no_singles=False, no_remixes=False, since=None)
        result = releases.check_artist(
            client, {"a": {"id": 1, "name": "A"}}, "a", lib["a"], args
        )[2]
        self.assertEqual(result[0]["missing_tracks"], [])
        self.assertFalse(result[0]["partial"])

    def test_download_only_missing_and_never_moves_existing(self):
        lib = self.scan([("Record", "One", 1, 1)])
        alb = album([[track("One"), track("Two"), track("Gone", available=False)]])
        client = N(albums_with_tracks=lambda _: alb)
        out, auto = Path(self.tmp.name) / "out", Path(self.tmp.name) / "auto"
        auto.mkdir()
        # Existing output files are not moved by this call.
        folder = out / "A" / "Record (2024)"
        folder.mkdir(parents=True)
        existing = folder / "99 old.mp3"
        existing.write_bytes(b"old")
        info = N(download=lambda p: Path(p).write_bytes(b"data"))
        with (
            patch.object(downloader, "AUTO_ADD_DIR", str(auto)),
            patch.object(downloader, "best_mp3", return_value=info),
            patch.object(downloader, "tag_file"),
        ):
            result = downloader.download_missing(client, 42, lib, out, None, True)
            downloader.download_missing(client, 42, lib, out, None, True)
        self.assertIn("скачано 1", result)
        self.assertIn("недоступно 1", result)
        self.assertEqual(len(list(auto.iterdir())), 1)
        self.assertTrue(existing.exists())

    def test_duplicate_titles_without_positions_are_consumed_once(self):
        lib = self.scan([("Record", "Same", 0, 0)])
        alb = album([[track("Same"), track("Same")]])
        from core.matching import missing_for_album

        self.assertEqual(len(missing_for_album(lib, alb)), 1)

    def test_import_receipts_expire(self):
        db = storage.Storage()
        db.mark_imported(42, 1, 1, "song", "/music")
        self.assertTrue(db.imported(42, 1, 1, "song", "/music"))
        with patch(
            "core.storage.time.time", return_value=__import__("time").time() + 86401
        ):
            self.assertFalse(db.imported(42, 1, 1, "song", "/music"))

    def test_storage_tracklist_and_index(self):
        self.scan([("Record", "Song", 1, 1)])
        db = storage.Storage()
        db.put_tracklist(42, [{"title": "Song"}])
        self.assertEqual(db.get_tracklist(42), [{"title": "Song"}])
        with db.connect() as c:
            self.assertGreater(
                c.execute("SELECT count(*) FROM library_index").fetchone()[0], 0
            )


if __name__ == "__main__":
    unittest.main()
