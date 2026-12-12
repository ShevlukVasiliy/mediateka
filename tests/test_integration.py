from types import SimpleNamespace as N
from unittest.mock import patch

from mutagen.id3 import ID3

from core import downloader as dl
from core import releases as nr
from core import storage
from tests.test_core import album, track


def test_joint_album_and_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "db")
    alb = album([[track("One"), track("Two"), track("Three")]])
    alb.artists.append(N(id=2, name="B"))

    def entry(key, title):
        return {
            "name": key.upper(),
            "albums": {"record"},
            "tracks": {title},
            "records": [dict(album_key="record", title_key=title, path=title)],
        }

    lib = {"a": entry("a", "one"), "b": entry("b", "two")}
    client = N(
        artists_direct_albums=lambda *a, **k: N(albums=[alb], pager=None),
        albums_with_tracks=lambda _: alb,
    )

    def result():
        return nr.check_artist(
            client,
            {"a": {"id": 1, "name": "A"}},
            "a",
            lib["a"],
            N(no_singles=False, no_remixes=False, since=None),
            lib,
        )[2]

    assert result()[0]["missing_tracks"] == [
        dict(title="Three", disc=1, number=3, available=True)
    ]
    client.albums_with_tracks = None
    assert result()[0]["partial"]
    lib["a"]["records"].append(
        dict(album_key="record", title_key="three", path="third")
    )
    assert not result()


def test_original_numbering_and_repeated_download(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "db")
    alb = album([[track("One")], [track("Two"), track("Three")]])
    client = N(albums_with_tracks=lambda _: alb)
    lib = {
        "a": {
            "records": [
                dict(album_key="record", title_key=t, path=t) for t in ("one", "two")
            ]
        }
    }
    info = N(
        download=lambda path: __import__("pathlib").Path(path).write_bytes(b"audio")
    )
    with patch.object(dl, "best_mp3", return_value=info) as get:
        dl.download_missing(client, 42, lib, tmp_path)
        dl.download_missing(client, 42, lib, tmp_path)
        get.assert_called_once()
    (file,) = tmp_path.rglob("*.mp3")
    tags = ID3(file)
    assert (
        str(tags["TIT2"]) == "Three"
        and str(tags["TRCK"]) == "2/2"
        and str(tags["TPOS"]) == "2/2"
    )


def test_long_import_name_is_unique_and_fits():
    prefix = "исполнитель" * 40
    a = dl.safe_name(prefix + "One", 235)
    b = dl.safe_name(prefix + "Two", 235)
    assert a != b and len((a + ".mp3").encode()) <= 255
