"""Optional live check. Read metadata only, with a synthetic partial library."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as N
from unittest.mock import patch

from core import downloader as dl
from core import releases as nr
from core import settings, storage
from core.matching import norm, versioned


def main():
    try:
        client = dl.Client(settings.credential()).init(timeout=12)
        print("account with Plus:", bool((dl.account_info(client) or {}).get("plus")))
        album = client.albums_with_tracks(41642988, timeout=12)
        artist = album.artists[0]
        rows = [
            dict(
                album_key=norm(versioned(album.title, album.version)),
                title_key=norm(versioned(track.title, track.version)),
                disc=d,
                number=n,
                path=f"{d}/{n}",
            )
            for d, vol in enumerate(album.volumes, 1)
            for n, track in enumerate(vol, 1)
        ]
        entry = dict(name=artist.name, records=rows[:-1], tracks=set())
        cache = {"test": dict(name=artist.name, id=artist.id)}
        with (
            TemporaryDirectory() as temp,
            patch.object(storage, "DB_PATH", Path(temp) / "test.db"),
            patch.object(nr, "fetch_albums", return_value=[album]),
        ):
            for _ in range(2):
                (row,) = nr.check_artist(
                    client,
                    cache,
                    "test",
                    entry,
                    N(no_singles=False, no_remixes=False, since=0),
                )[2]
                assert (
                    row["partial"]
                    and len(row["missing_tracks"]) == 1
                    and row["tracks"] == len(rows)
                )
            print(
                "Matched all except one of",
                len(rows),
                "tracks with fresh and cached results",
            )
    except Exception as error:
        print("API check failed:", type(error).__name__)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
