"""Metadata and artwork for downloaded audio."""

import io
import re
from pathlib import Path

from mutagen.id3 import (
    APIC,
    ID3,
    TALB,
    TCMP,
    TCON,
    TDRC,
    TIT2,
    TPE1,
    TPE2,
    TPOS,
    TPUB,
    TRCK,
    ID3NoHeaderError,
)
from PIL import Image

from .matching import versioned as with_version

GENRES = {
    "pop": "Pop",
    "rock": "Rock",
    "rap": "Hip-Hop",
    "rusrap": "Русский рэп",
    "rusrock": "Русский рок",
    "ruspop": "Русская поп-музыка",
    "electronics": "Electronic",
    "dance": "Dance",
    "metal": "Metal",
    "alternative": "Alternative",
    "indie": "Indie",
    "jazz": "Jazz",
    "blues": "Blues",
    "classical": "Classical",
    "soundtrack": "Soundtrack",
    "films": "Soundtrack",
    "videogame": "Soundtrack",
    "folk": "Folk",
    "rnb": "R&B",
    "soul": "Soul",
    "reggae": "Reggae",
    "punk": "Punk",
    "estrada": "Эстрада",
    "bard": "Авторская песня",
    "shanson": "Шансон",
    "children": "Детская",
    "lounge": "Lounge",
    "ambient": "Ambient",
    "house": "House",
    "techno": "Techno",
    "dnb": "Drum & Bass",
    "anime": "Anime",
    "kpop": "K-Pop",
    "jpop": "J-Pop",
    "local-indie": "Indie",
    "phonk": "Phonk",
}


def clean_jpeg(data):
    """Любая картинка -> RGB JPEG: Apple Music не переваривает CMYK/PNG-в-APIC и т.п."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def set_cover(tags, jpeg):
    tags.delall("APIC")
    # encoding=0 (ISO-8859-1): Apple не всегда читает UTF-16 в APIC
    tags.add(APIC(encoding=0, mime="image/jpeg", type=3, desc="Cover", data=jpeg))


def tag_file(path, track, album, cover, number, total, disc, discs):
    try:
        ID3(path).delete()  # теги с нуля, без мусора от источника
    except ID3NoHeaderError:
        pass
    tags = ID3()
    tags.add(TIT2(encoding=3, text=with_version(track.title, track.version)))
    tags.add(
        TPE1(
            encoding=3,
            text=", ".join(a.name for a in track.artists) or "Unknown Artist",
        )
    )
    tags.add(
        TPE2(
            encoding=3,
            text=", ".join(a.name for a in album.artists) or "Unknown Artist",
        )
    )
    tags.add(TALB(encoding=3, text=with_version(album.title, album.version)))
    tags.add(TRCK(encoding=3, text=f"{number}/{total}"))
    tags.add(TPOS(encoding=3, text=f"{disc}/{discs}"))
    if album.year:
        tags.add(TDRC(encoding=3, text=str(album.year)))
    if album.genre:
        tags.add(
            TCON(
                encoding=3,
                text=GENRES.get(album.genre, album.genre.replace("-", " ").title()),
            )
        )
    if album.labels:
        name = (
            album.labels[0]
            if isinstance(album.labels[0], str)
            else album.labels[0].name
        )
        tags.add(TPUB(encoding=3, text=name))
    if album.type == "compilation" or (album.artists and album.artists[0].various):
        tags.add(TCMP(encoding=3, text="1"))
    if cover:
        set_cover(tags, cover)
    tags.save(path, v2_version=3)


def fix_file(path):
    """Починка тегов существующего mp3. Возвращает список исправлений."""
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        return ["нет ID3-тегов"]
    fixes = []
    for fid in ("TIT2", "TPE1", "TPE2", "TALB", "TCON"):
        frame = tags.get(fid)
        if frame:
            cleaned = [re.sub(r"\s+", " ", str(t)).strip() for t in frame.text]
            if cleaned != [str(t) for t in frame.text]:
                frame.text = cleaned
                fixes.append(f"{fid}: пробелы")
    if not tags.get("TPE2") and tags.get("TPE1"):
        tags.add(TPE2(encoding=3, text=str(tags["TPE1"].text[0])))
        fixes.append("album artist ← artist")
    covers = tags.getall("APIC")
    if covers:
        img = Image.open(io.BytesIO(covers[0].data))
        if (
            img.format != "JPEG"
            or img.mode != "RGB"
            or len(covers) > 1
            or covers[0].encoding != 0
        ):
            set_cover(tags, clean_jpeg(covers[0].data))
            fixes.append("обложка → RGB JPEG")
    if tags.version != (2, 3, 0):
        fixes.append(f"ID3v2.{tags.version[1]} → v2.3")
    if fixes:
        tags.save(path, v2_version=3)
    return fixes


def fix_folder(folder, progress=None):
    files = sorted(Path(folder).expanduser().rglob("*.mp3"))
    stats = {"files": len(files), "fixed": 0, "errors": 0, "log": []}
    for i, f in enumerate(files, 1):
        try:
            fixes = fix_file(f)
            if fixes:
                stats["fixed"] += 1
                stats["log"].append(f"{f.name}: {', '.join(fixes)}")
        except Exception as e:
            stats["errors"] += 1
            stats["log"].append(f"{f.name}: ошибка {e}")
        if progress:
            progress(i, len(files), f.name)
    return stats
