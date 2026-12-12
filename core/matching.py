"""Conservative matching: keep edition and track version qualifiers."""

import re
import unicodedata

SUFFIX_RE = re.compile(r"\s*[-–—]\s*(single|ep)\s*$", re.I)
ARTIST_SPLIT_RE = re.compile(r",\s*|\s+&\s+|\s+(?:feat\.?|ft\.?|x)\s+", re.I)


def norm(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("ё", "е")
    return re.sub(r"[\W_]+", "", SUFFIX_RE.sub("", value))


def versioned(title, version):
    return f"{title} ({version})" if version else title


def artist_names(value):
    return {norm(x) for x in ARTIST_SPLIT_RE.split(value or "") if norm(x)}


def album_records(library, album):
    artists = set()
    for artist in album.artists or []:
        artists |= artist_names(artist.name)
    wanted = norm(versioned(album.title, album.version))
    result, seen = [], set()
    for key in artists:
        for row in library.get(key, {}).get("records", []):
            if row["album_key"] == wanted and row["path"] not in seen:
                result.append(row)
                seen.add(row["path"])
    return result


def missing_for_album(library, album):
    """Use each local file at most once, preferring matching disc/track positions."""
    local = album_records(library, album)
    used = set()
    missing = []
    for disc, volume in enumerate(album.volumes or [], 1):
        for number, track in enumerate(volume, 1):
            title = versioned(track.title, track.version)
            candidates = [
                (i, row)
                for i, row in enumerate(local)
                if i not in used and row["title_key"] == norm(title)
            ]
            if candidates:
                # Duplicate titles on different discs must not hide a missing copy.
                positions = [
                    (i, row)
                    for i, row in candidates
                    if row.get("disc") == disc and row.get("number") == number
                ]
                if positions:
                    used.add(positions[0][0])
                elif any(
                    not row.get("disc") or not row.get("number")
                    for _, row in candidates
                ):
                    used.add(
                        next(
                            i
                            for i, row in candidates
                            if not row.get("disc") or not row.get("number")
                        )
                    )
                elif (
                    len(candidates) == 1
                    and sum(
                        norm(versioned(t.title, t.version)) == norm(title)
                        for v in album.volumes
                        for t in v
                    )
                    == 1
                ):
                    used.add(candidates[0][0])
                else:
                    missing.append((disc, number, track))
            else:
                missing.append((disc, number, track))
    return missing
