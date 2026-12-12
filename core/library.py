import sqlite3
from collections import defaultdict
from pathlib import Path

from mutagen import File as MutagenFile

from .matching import ARTIST_SPLIT_RE, norm

AUDIO_EXT = {".mp3", ".m4a", ".flac", ".ogg", ".opus", ".wav", ".aac", ".mp4"}


def first_tag(tags, *names):
    for name in names:
        value = tags.get(name)
        if value:
            return str(value[0]).strip()
    return None


def _num(value):
    try:
        return int(str(value).split("/")[0])
    except (ValueError, TypeError):
        return None


def scan_library(root):
    library = defaultdict(
        lambda: {
            "albums": set(),
            "tracks": set(),
            "count": 0,
            "name": None,
            "records": [],
        }
    )
    for path in Path(root).rglob("*"):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXT:
            continue
        parts = path.relative_to(root).parts
        artist = parts[0] if len(parts) >= 2 else None
        album = parts[1] if len(parts) >= 3 else None
        title, tags = path.stem, {}
        try:
            audio = MutagenFile(path, easy=True)
            tags = audio.tags if audio and audio.tags else {}
        except Exception:
            pass
        artist = first_tag(tags, "albumartist", "artist") or artist
        album = first_tag(tags, "album") or album
        title = first_tag(tags, "title") or title
        if not artist:
            continue
        main = norm(artist)
        library[main]["name"] = library[main]["name"] or artist
        library[main]["count"] += 1
        names = {artist}
        names.update(str(x) for x in (tags.get("artist") or []))
        keys = {main}
        for name in names:
            for part in ARTIST_SPLIT_RE.split(name):
                if norm(part):
                    keys.add(norm(part))
                    library[norm(part)]["name"] = (
                        library[norm(part)]["name"] or part.strip()
                    )
        row = {
            "album_key": norm(album),
            "title_key": norm(title),
            "disc": _num(first_tag(tags, "discnumber")),
            "number": _num(first_tag(tags, "tracknumber")),
            "path": str(path),
        }
        for key in keys:
            e = library[key]
            if album:
                e["albums"].add(norm(album))
            e["tracks"].add(norm(title))
            e["records"].append(row)
    try:
        from .storage import Storage

        Storage().replace_index(Path(root).expanduser().resolve(), library)
    except (OSError, sqlite3.Error):
        pass
    return library
