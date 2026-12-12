"""Discover releases and compare a cached tracklist against current files."""

import json
import os
import re
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

from yandex_music.exceptions import YandexMusicError

from .library import scan_library as scan_library
from .matching import album_records, artist_names, missing_for_album, norm, versioned
from .storage import Storage

LIBRARY_DIR = os.path.expanduser("~/Music/Music/Media.localized/Music")
CACHE_FILE = os.path.expanduser("~/.cache/new_releases/artists.json")
REMIX_RE = re.compile(
    r"remix|mix\b|dub\b|edit\b|version|acoustic|instrumental|sped up|slowed|live", re.I
)


def load_exclude(path):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return set()
    return {norm(line.split("#")[0]) for line in lines} - {""}


def load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump(cache, f, ensure_ascii=False, indent=2, sort_keys=True)


def retry(fn, *a, **kw):
    """Повтор при 429 / сетевых сбоях с нарастающей паузой."""
    for attempt in range(5):
        try:
            return fn(*a, **kw)
        except (YandexMusicError, OSError):
            if attempt == 4:
                raise
            time.sleep(2**attempt * 2)


def find_artist(client, name):
    res = retry(client.search, name, type_="artist", nocorrect=True)
    if not res or not res.artists:
        return None
    for a in res.artists.results[:5]:
        if norm(a.name) == norm(name):
            return {"id": a.id, "name": a.name}
    return None


def fetch_albums(client, artist_id):
    albums, page = [], 0
    while True:
        resp = retry(client.artists_direct_albums, artist_id, page=page, page_size=100)
        albums += resp.albums
        if not resp.pager or (page + 1) * resp.pager.per_page >= resp.pager.total:
            return albums
        page += 1


def check_artist(client, cache, key, entry, args, library=None):
    name = entry["name"]
    if key in cache:
        info = cache[key]
    else:
        info = find_artist(client, name)
        cache[key] = info  # None тоже кешируем; поправить можно руками в файле кеша
    if not info:
        return name, None, []

    missing = []
    for alb in fetch_albums(client, info["id"]):
        # Только релизы, где артист основной, а не feat. в чужом сингле
        if alb.artists and info["id"] not in {a.id for a in alb.artists}:
            continue
        if (
            alb.version
            and alb.version.casefold().startswith("feat")
            and norm(info["name"]) in norm(alb.version)
        ):
            continue
        is_single = alb.type == "single"
        if is_single and args.no_singles:
            continue
        if args.no_remixes and REMIX_RE.search(f"{alb.title} {alb.version or ''}"):
            continue
        if args.since and (alb.year or 0) < args.since:
            continue
        album_key = norm(versioned(alb.title, alb.version))
        local = (
            library
            if library is not None
            else {k: entry for a in alb.artists or [] for k in artist_names(a.name)}
        )
        has_album = bool(album_records(local, alb))
        if is_single and not has_album and album_key in entry["tracks"]:
            continue
        missing_tracks = []
        partial = False
        if has_album:
            try:
                store = Storage()
                rows = store.get_tracklist(alb.id)
            except (OSError, sqlite3.Error):
                store, rows = None, None
            if not rows or (alb.track_count and len(rows) != alb.track_count):
                full = retry(client.albums_with_tracks, alb.id)
                if not full or not full.volumes:
                    raise RuntimeError(f"Не удалось получить треклист альбома {alb.id}")
                rows = [
                    {
                        "title": t.title,
                        "version": t.version,
                        "available": t.available is not False,
                        "disc": d,
                        "number": n,
                    }
                    for d, vol in enumerate(full.volumes, 1)
                    for n, t in enumerate(vol, 1)
                ]
                if store:
                    try:
                        store.put_tracklist(alb.id, rows)
                    except (OSError, sqlite3.Error):
                        pass
            else:
                volumes = [[] for _ in range(max((r["disc"] for r in rows), default=0))]
                for row in rows:
                    volumes[row["disc"] - 1].append(
                        SimpleNamespace(
                            title=row["title"],
                            version=row.get("version"),
                            available=row["available"],
                        )
                    )
                full = SimpleNamespace(
                    title=alb.title,
                    version=alb.version,
                    artists=alb.artists,
                    volumes=volumes,
                )
            absent = missing_for_album(local, full)
            if not absent:
                continue
            missing_tracks = [
                {
                    "title": versioned(t.title, t.version),
                    "available": t.available is not False,
                    "disc": d,
                    "number": n,
                }
                for d, n, t in absent
            ]
            partial = len(absent) < len(rows)
        missing.append(
            {
                "id": alb.id,
                "title": versioned(alb.title, alb.version),
                "type": {"single": "сингл", "compilation": "сборник"}.get(
                    alb.type, "альбом"
                ),
                "date": (alb.release_date or "")[:10] or str(alb.year or "?"),
                "tracks": len(rows) if has_album else alb.track_count,
                "url": f"https://music.yandex.ru/album/{alb.id}",
                "cover": getattr(alb, "cover_uri", None),
                "partial": partial,
                "missing_tracks": missing_tracks,
            }
        )
    missing.sort(key=lambda m: m["date"], reverse=True)
    return name, info, missing


def render_report(results, not_found):
    """results: [(имя артиста, [релизы])] -> Markdown."""
    results = sorted(results, key=lambda r: r[0].casefold())
    total = sum(len(m) for _, m in results)
    lines = [f"# Недостающие релизы: {total} у {len(results)} артистов", ""]
    for name, missing in results:
        lines.append(f"## {name} ({len(missing)})")
        for m in missing:
            suffix = (
                f" · не хватает {len(m['missing_tracks'])}" if m.get("partial") else ""
            )
            lines.append(
                f"- {m['date']} · {m['type']} · [{m['title']}]({m['url']}) · {m['tracks']} тр.{suffix}"
            )
        lines.append("")
    if not_found:
        lines.append(f"## Не найдены на Яндекс Музыке ({len(not_found)})")
        lines += [f"- {n}" for n in sorted(not_found, key=str.casefold)]
        lines.append("")
        lines.append(f"_Неверное сопоставление артиста правится в {CACHE_FILE}_")
    return "\n".join(lines)


def render_links(results):
    return "".join(
        m["url"] + "\n"
        for _, ms in sorted(results, key=lambda r: r[0].casefold())
        for m in ms
    )


def set_excluded(path, name, excluded):
    """Добавляет артиста в файл исключений или убирает оттуда все его строки."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    key = norm(name)
    lines = [line for line in lines if norm(line.split("#")[0]) != key]
    if excluded:
        lines.append(name)
    Path(path).write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
