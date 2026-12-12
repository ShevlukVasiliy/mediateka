"""Apple Music library ordering."""

import json
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from .downloader import match_album_order, order_key

MUSIC_READ = r"""
const t = Application("Music").libraryPlaylists[0].fileTracks;
JSON.stringify({ids:t.id(), persistent:t.persistentID(), titles:t.name(), artists:t.artist(),
  albumArtists:t.albumArtist(), albums:t.album(), numbers:t.trackNumber(), totals:t.trackCount(),
  discs:t.discNumber(), discTotals:t.discCount()});
"""
MUSIC_WRITE = r"""
ObjC.import('Foundation');
function run(argv) {
  const raw = $.NSString.stringWithContentsOfFileEncodingError(argv[0], $.NSUTF8StringEncoding, null).js;
  const changes = JSON.parse(raw), tracks = Application('Music').libraryPlaylists[0].fileTracks;
  // Один снимок медиатеки на порцию вместо семи обращений для каждого трека.
  const ids = tracks.id(), persistent = tracks.persistentID(), titles = tracks.name(), albums = tracks.album();
  const numbers = tracks.trackNumber(), totals = tracks.trackCount(), discs = tracks.discNumber(), discTotals = tracks.discCount();
  const lookup = new Map(ids.map((id, i) => [id, i]));
  let updated = 0, errors = [];
  for (const c of changes) {
    try {
      const i = lookup.get(c.id);
      if (i === undefined || persistent[i] !== c.persistent || titles[i] !== c.title || albums[i] !== c.album) throw Error('трек изменился после проверки');
      const current = [numbers[i], totals[i], discs[i], discTotals[i]];
      if (current.some((v, j) => v !== c.old[j])) throw Error('номера изменились после проверки');
      const t = tracks.byId(c.id);
      if (current[0] !== c.values[0]) t.trackNumber = c.values[0];
      if (current[1] !== c.values[1]) t.trackCount = c.values[1];
      if (current[2] !== c.values[2]) t.discNumber = c.values[2];
      if (current[3] !== c.values[3]) t.discCount = c.values[3];
      updated++;
    } catch (e) { errors.push(c.album + ' — ' + c.title + ': ' + String(e)); }
  }
  return JSON.stringify({updated, errors});
}
"""


def music_script(script, *args):
    result = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", script, "--", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            "Apple Music: "
            + (result.stderr.strip() or "не удалось обратиться к медиатеке")
        )
    return json.loads(result.stdout)


def order_library(client, progress=None, workers=6, dry_run=False, artist_filter=None):
    """Читает базу Music и меняет номера через приложение, а не напрямую в файлах."""
    if progress:
        progress(0, 0, "Читаю локальную медиатеку Apple Music")
    data = music_script(MUSIC_READ)
    groups = defaultdict(list)
    stats = {
        "albums": 0,
        "fixed": 0,
        "unchanged": 0,
        "skipped": 0,
        "errors": 0,
        "log": [],
    }
    for i, title in enumerate(data["titles"]):
        artist = data["albumArtists"][i] or data["artists"][i]
        album = data["albums"][i]
        if artist_filter and order_key(artist) != order_key(artist_filter):
            continue
        if not artist or not album or not title:
            stats["skipped"] += 1
            stats["log"].append(
                f"{title or '(без названия)'}: отсутствует исполнитель или альбом"
            )
            continue
        groups[(artist, album)].append(
            {
                "id": data["ids"][i],
                "persistent": data["persistent"][i],
                "title": title,
                "album": album,
                "old": [
                    data[k][i] for k in ("numbers", "totals", "discs", "discTotals")
                ],
            }
        )
    stats["albums"] = len(groups)
    changes = []

    def process(item):
        (artist, album), tracks = item
        values = match_album_order(client, artist, album, [t["title"] for t in tracks])
        return [
            dict(t, values=list(v))
            for t, v in zip(tracks, values)
            if t["old"] != list(v)
        ]

    with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
        futures = {pool.submit(process, item): item[0] for item in groups.items()}
        for done, future in enumerate(as_completed(futures), 1):
            artist, album = futures[future]
            try:
                matched = future.result()
                changes.extend(matched)
                if not matched:
                    stats["unchanged"] += 1
                message = f"{artist} — {album}: к обновлению {len(matched)}"
            except ValueError as e:
                stats["skipped"] += 1
                message = f"{artist} — {album}: пропущен — {e}"
            except Exception as e:
                stats["errors"] += 1
                message = f"{artist} — {album}: ошибка — {e}"
            stats["log"].append(message)
            if progress:
                progress(done, len(groups), message)
    if changes and not dry_run:
        if progress:
            progress(0, len(changes), "Записываю номера в Apple Music")
        # Небольшие порции позволяют показывать ход записи и сохранять отчёт
        # даже тогда, когда один из вызовов Apple Music завершился ошибкой.
        for offset in range(0, len(changes), 50):
            batch = changes[offset : offset + 50]
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", suffix=".json"
                ) as f:
                    json.dump(batch, f, ensure_ascii=False)
                    f.flush()
                    result = music_script(MUSIC_WRITE, f.name)
                stats["fixed"] += result["updated"]
                stats["errors"] += len(result["errors"])
                stats["log"].extend(result["errors"])
            except Exception as e:
                stats["errors"] += len(batch)
                stats["log"].append(f"Ошибка записи группы из {len(batch)} треков: {e}")
            if progress:
                progress(
                    offset + len(batch), len(changes), "Записываю номера в Apple Music"
                )
    else:
        stats["fixed"] = len(changes)
    return stats
