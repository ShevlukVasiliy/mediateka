"""Download missing tracks and reconcile album order."""

import hashlib
import os
import re
import shutil
import tempfile
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from mutagen import File as AudioFile
from yandex_music import Client as Client
from yandex_music.exceptions import YandexMusicError

from .matching import versioned as with_version
from .metadata import clean_jpeg, tag_file
from .metadata import fix_folder as fix_folder

DUMP_DIR = os.path.expanduser(
    os.environ.get("NEW_RELEASES_DUMP_DIR", "~/Music/YandexDump")
)
AUTO_ADD_DIR = os.path.expanduser(
    "~/Music/Music/Media.localized/Automatically Add to Music.localized"
)
TOKEN_FILE = os.path.expanduser("~/.config/new_releases/token")


def load_token(token=None):
    if token:
        return token
    if os.environ.get("YANDEX_MUSIC_TOKEN"):
        return os.environ["YANDEX_MUSIC_TOKEN"]
    try:
        return Path(TOKEN_FILE).read_text().strip() or None
    except OSError:
        return None


def account_info(client):
    """{'login', 'plus'} или None, если клиент без токена."""
    try:
        st = client.me or client.account_status()
    except YandexMusicError:
        return None
    if not st or not st.account or not st.account.uid:
        return None
    return {"login": st.account.login, "plus": bool(st.plus and st.plus.has_plus)}


def safe_name(s, limit=120):
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", s).strip(" .")
    if len(s) > limit or len(s.encode()) > 235:
        suffix = "-" + hashlib.sha256(s.encode()).hexdigest()[:10]
        return s[: limit - len(suffix)].encode()[:220].decode(errors="ignore") + suffix
    return s or "_"


def parse_album_ids(text):
    """Ссылки music.yandex.ru/album/... или голые id из произвольного текста, без дублей."""
    ids = re.findall(r"album/(\d+)|^\s*(\d+)\s*$", text, re.M)
    return list(dict.fromkeys(int(a or b) for a, b in ids))


def best_mp3(track, allow_preview):
    infos = [i for i in track.get_download_info() if i.codec == "mp3"]
    if not allow_preview:
        infos = [i for i in infos if not i.preview]
    if not infos:
        raise RuntimeError("доступно только превью — нужен токен аккаунта с Плюсом")
    return max(infos, key=lambda i: i.bitrate_in_kbps)


def retry(fn, *a, **kw):
    for attempt in range(4):
        try:
            return fn(*a, **kw)
        except (YandexMusicError, OSError):
            if attempt == 3:
                raise
            time.sleep(2**attempt * 2)


def download_missing(
    client, album_id, library, dest_root=DUMP_DIR, progress=None, to_music=False
):
    """Download only missing tracks; move only files created during this call."""
    from .matching import missing_for_album, norm
    from .storage import Storage

    album = retry(client.albums_with_tracks, album_id)
    if not album or not album.volumes:
        raise RuntimeError(f"альбом {album_id} не найден")
    artist = ", ".join(a.name for a in album.artists) or "Unknown Artist"
    folder = with_version(album.title, album.version) + (
        f" ({album.year})" if album.year else ""
    )
    out = Path(dest_root) / safe_name(artist) / safe_name(folder)
    dest = Path(AUTO_ADD_DIR)
    if to_music and not dest.is_dir():
        raise RuntimeError(f"нет папки {dest}")
    missing = missing_for_album(library, album)
    store = Storage()
    cover = None
    if missing and album.cover_uri:
        try:
            cover = clean_jpeg(retry(album.download_cover_bytes, size="1000x1000"))
        except Exception:
            pass
    done, skipped, unavailable = 0, 0, 0
    for index, (disc, number, track) in enumerate(missing, 1):
        title = with_version(track.title, track.version)
        if track.available is False:
            unavailable += 1
        elif to_music and store.imported(
            album_id, disc, number, norm(title), dest.resolve()
        ):
            skipped += 1
        else:
            prefix = (
                f"{disc}-{number:02d}" if len(album.volumes) > 1 else f"{number:02d}"
            )
            path = out / f"{prefix} {safe_name(title)}.mp3"
            if path.exists():
                skipped += 1
            else:
                out.mkdir(parents=True, exist_ok=True)
                info = retry(best_mp3, track, False)
                # Separate temporary file prevents incomplete downloads becoming valid tracks.
                fd, tmp_name = tempfile.mkstemp(
                    prefix=".mediateka-", suffix=".part", dir=out
                )
                os.close(fd)
                tmp = Path(tmp_name)
                try:
                    retry(info.download, str(tmp))
                    tag_file(
                        tmp,
                        track,
                        album,
                        cover,
                        number,
                        len(album.volumes[disc - 1]),
                        disc,
                        len(album.volumes),
                    )
                    if to_music:
                        target = dest / (
                            safe_name(f"{artist} - {folder} - {path.stem}", 235)
                            + ".mp3"
                        )
                        if target.exists():
                            raise FileExistsError(f"файл уже существует: {target}")
                        shutil.move(str(tmp), str(target))
                        store.mark_imported(
                            album_id, disc, number, norm(title), dest.resolve()
                        )
                    else:
                        # Never overwrite a file created since the initial check.
                        os.link(tmp, path)
                        tmp.unlink()
                    done += 1
                finally:
                    tmp.unlink(missing_ok=True)
        if progress:
            progress(
                index,
                len(missing),
                title + (" — недоступен" if track.available is False else ""),
            )
    return f"{artist} — {with_version(album.title, album.version)}: скачано {done}, уже есть {skipped}, недоступно {unavailable}"


def order_key(value):
    value = unicodedata.normalize("NFKC", str(value)).casefold().replace("ё", "е")
    return " ".join(re.findall(r"[^\W_]+", value, flags=re.UNICODE))


def match_album_order(client, artist, album_name, titles):
    local = [order_key(title) for title in titles]
    if len(set(local)) != len(local):
        raise ValueError("повторяющиеся названия треков")
    search = retry(
        client.search, f"{artist} {album_name}", type_="album", nocorrect=True
    )
    candidates = []
    for a in (search.albums.results if search and search.albums else [])[:15]:
        names = [a.name for a in (a.artists or [])]
        if order_key(with_version(a.title, a.version)) != order_key(album_name):
            continue
        if order_key(artist) not in {
            order_key(", ".join(names)),
            *(order_key(n) for n in names),
        }:
            continue
        candidates.append(a)
    matches = []
    for candidate in candidates:
        full = retry(client.albums_with_tracks, candidate.id)
        if not full or not full.volumes:
            continue
        mapping = defaultdict(list)
        for disc, volume in enumerate(full.volumes, 1):
            for number, track in enumerate(volume, 1):
                mapping[order_key(with_version(track.title, track.version))].append(
                    (number, len(volume), disc, len(full.volumes))
                )
        if all(len(mapping[t]) == 1 for t in local):
            matches.append(tuple(mapping[t][0] for t in local))
    if not matches:
        raise ValueError("точное совпадение альбома и треков не найдено")
    if len(set(matches)) != 1:
        raise ValueError("найдены издания с разным порядком")
    return matches[0]


def order_folder(client, folder, progress=None, workers=6, dry_run=False):
    """Сверяет альбомы по названиям и артистам; неоднозначные совпадения пропускает."""
    groups = defaultdict(list)
    stats = {
        "albums": 0,
        "fixed": 0,
        "unchanged": 0,
        "skipped": 0,
        "errors": 0,
        "log": [],
    }
    for path in Path(folder).expanduser().rglob("*"):
        if not path.is_file() or path.suffix.lower() not in {
            ".mp3",
            ".m4a",
            ".mp4",
            ".flac",
            ".ogg",
            ".opus",
        }:
            continue
        try:
            audio = AudioFile(path, easy=True)
            if audio is None or audio.tags is None:
                raise ValueError("нет метаданных")

            def first(*names):
                return next(
                    (str(audio.get(n)[0]).strip() for n in names if audio.get(n)), ""
                )

            artist, album, title = (
                first("albumartist", "artist"),
                first("album"),
                first("title"),
            )
            if not all((artist, album, title)):
                raise ValueError("нужны исполнитель, альбом и название")
            groups[(artist, album)].append((path, title))
        except Exception as e:
            stats["skipped"] += 1
            stats["log"].append(f"{path}: пропущен — {e}")

    def process(item):
        (artist, album_name), files = item
        try:
            positions = match_album_order(
                client, artist, album_name, [title for _, title in files]
            )
        except ValueError as e:
            return "skipped", 0, f"{artist} — {album_name}: {e}"
        changed = 0
        for (path, _), (number, total, disc, discs) in zip(files, positions):
            audio = AudioFile(path, easy=True)
            track_value, disc_value = f"{number}/{total}", f"{disc}/{discs}"
            if audio.get("tracknumber") != [track_value] or audio.get("discnumber") != [
                disc_value
            ]:
                if not dry_run:
                    audio["tracknumber"], audio["discnumber"] = (
                        [track_value],
                        [disc_value],
                    )
                    audio.save()
                changed += 1
        return (
            "fixed" if changed else "unchanged",
            changed,
            f"{artist} — {album_name}: {'будет обновлено' if dry_run else 'обновлено'} {changed} из {len(files)}",
        )

    stats["albums"] = len(groups)
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
        futures = {pool.submit(process, item): item[0] for item in groups.items()}
        for done, future in enumerate(as_completed(futures), 1):
            artist, album = futures[future]
            try:
                kind, count, message = future.result()
                stats[kind] += count if kind == "fixed" else 1
            except Exception as e:
                stats["errors"] += 1
                message = f"{artist} — {album}: ошибка {e}"
            stats["log"].append(message)
            if progress:
                progress(done, len(groups), message)
    return stats
