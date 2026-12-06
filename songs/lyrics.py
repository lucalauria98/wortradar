"""Find the original lyrics of a song.

Sources, all free and without an account:
  0. LRCLIB with title + artist, when the user picked the exact song.
  1. LRCLIB, searched with the title plus each credited writer's surname
     (catches songs whose writer is also the performer: Tozzi, Conte, ...).
  2. MusicBrainz: work by title + writer -> earliest recording -> performer,
     then LRCLIB for that performer (catches Felicità -> Al Bano & Romina).
  3. LRCLIB by title alone, if one artist clearly dominates the uploads
     (classics: "Il tempo se ne va" -> Celentano 20/20).
  4. YouTube Music lyrics of the exact playlist track.

LRCLIB hits must match the title (track name or lyrics); YouTube lyrics must
contain the title, since YouTube sometimes links the wrong song.
Originals are preferred; if an original disagrees with the exact track's lyrics,
the exact track wins.
If nothing passes, the song is marked missing and the user pastes the text.
"""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass

import httpx

from .textproc import base_title, fold, title_in_lyrics, word_overlap

USER_AGENT = "songs2anki/0.1 (local learning app)"
LRCLIB = "https://lrclib.net/api"
MUSICBRAINZ = "https://musicbrainz.org/ws/2"
AGREEMENT = 0.35  # word-set similarity above which two lyrics count as the same song

_client = httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=True)
_last_mb_call = 0.0


@dataclass
class Found:
    text: str
    source: str
    artist: str | None


def _get_json(url: str, params: dict, retries: int = 4):
    for attempt in range(retries):
        try:
            r = _client.get(url, params=params)
        except httpx.HTTPError:
            r = None
        if r is not None and r.status_code == 200:
            return r.json()
        if r is not None and r.status_code == 404:
            return None
        time.sleep(2 ** attempt)
    return None


def _mb(path: str, params: dict):
    global _last_mb_call
    wait = 1.1 - (time.monotonic() - _last_mb_call)  # MusicBrainz allows 1 request/second
    if wait > 0:
        time.sleep(wait)
    _last_mb_call = time.monotonic()
    return _get_json(f"{MUSICBRAINZ}/{path}", {**params, "fmt": "json"})


def credit_surnames(credits: list[str]) -> list[str]:
    """'U.Tozzi' -> 'Tozzi', 'Donatella Rettore' -> 'Rettore'."""
    names = []
    for c in credits:
        last = re.split(r"[.\s]+", c.strip())[-1]
        if len(last) >= 3 and last not in names:
            names.append(last)
    return names


def parse_credits(description: str) -> list[str]:
    """Composer/lyricist names from a YouTube 'Provided to YouTube' description."""
    names = []
    for line in (description or "").splitlines():
        m = re.match(r"\s*(?:Composer|Lyricist|Writer|Author)[^:]*:\s*(.+)", line, re.I)
        if m:
            for n in re.split(r",|/|&", m.group(1)):
                n = n.strip()
                if n and n not in names:
                    names.append(n)
    return names


def _usable(entry: dict) -> bool:
    return bool(entry.get("plainLyrics")) and not entry.get("instrumental")


def same_title(a: str, b: str) -> bool:
    return " ".join(fold(base_title(a)).split()) == " ".join(fold(base_title(b)).split())


def _matches_song(title: str, entry: dict) -> bool:
    """Some songs never sing their title (Fotoromanza), so a matching track name also counts."""
    return same_title(entry.get("trackName") or "", title) or title_in_lyrics(title, entry["plainLyrics"])


def lrclib_by_credits(title: str, surnames: list[str]) -> Found | None:
    base = base_title(title)
    for surname in surnames:
        results = _get_json(f"{LRCLIB}/search", {"q": f"{base} {surname}"}) or []
        for e in results:
            if _usable(e) and fold(surname) in fold(e["artistName"]) and _matches_song(title, e):
                return Found(e["plainLyrics"], "lrclib", e["artistName"])
    return None


def lrclib_by_artist(title: str, artist: str) -> Found | None:
    base = base_title(title)
    results = _get_json(f"{LRCLIB}/search", {"track_name": base, "artist_name": artist}) or []
    for e in results:
        if _usable(e) and _matches_song(title, e):
            return Found(e["plainLyrics"], "musicbrainz+lrclib", e["artistName"])
    return None


def lrclib_by_title_artist(title: str, artist: str | None) -> Found | None:
    """The user picked the exact song (search or streaming link): title + artist are known."""
    if not artist:
        return None
    first = re.split(r",|&| feat\.? | ft\.? ", artist)[0].strip()
    hit = _get_json(f"{LRCLIB}/get", {"track_name": base_title(title), "artist_name": first})
    candidates = [hit] if isinstance(hit, dict) else []
    candidates += _get_json(f"{LRCLIB}/search", {"track_name": base_title(title), "artist_name": first}) or []
    for e in candidates:
        if _usable(e) and fold(first) in fold(e.get("artistName", "")) and _matches_song(title, e):
            return Found(e["plainLyrics"], "lrclib", e["artistName"])
    return None


def lrclib_by_majority(title: str, min_count: int = 3, min_share: float = 0.5) -> Found | None:
    """Classics are uploaded many times: take the clearly dominant artist for this exact title.

    Returns None when no artist dominates (e.g. "Gloria": Doors, U2, Branigan, ...).
    """
    results = _get_json(f"{LRCLIB}/search", {"track_name": base_title(title)}) or []
    same = [e for e in results if _usable(e) and same_title(e["trackName"], title)]
    if not same:
        return None
    counts = Counter(" ".join(fold(e["artistName"]).replace("&", " e ").split()) for e in same)
    artist, n = counts.most_common(1)[0]
    if n < min_count or n / len(same) < min_share:
        return None
    e = next(e for e in same if " ".join(fold(e["artistName"]).replace("&", " e ").split()) == artist)
    return Found(e["plainLyrics"], "lrclib-popular", e["artistName"])


def musicbrainz_performers(title: str, credits: list[str], limit: int = 4) -> list[str]:
    """Performers of the earliest recordings of the work written by the credited writers."""
    base = base_title(title)
    for surname in credit_surnames(credits):
        query = f'work:"{base}" AND artist:"{surname}"'
        works = (_mb("work/", {"query": query, "limit": 3}) or {}).get("works", [])
        works = [w for w in works if w.get("score", 0) >= 90]
        if not works:
            continue
        recs = (_mb("recording", {"work": works[0]["id"], "inc": "artist-credits", "limit": 100}) or {}).get("recordings", [])
        recs = sorted((r for r in recs if r.get("first-release-date")), key=lambda r: r["first-release-date"])
        performers: list[str] = []
        for r in recs:
            name = "".join(a["name"] + a.get("joinphrase", "") for a in r.get("artist-credit", []))
            if name and name != "[unknown]" and name not in performers:
                performers.append(name)
            if len(performers) >= limit:
                break
        if performers:
            return performers
    return []


def ytmusic_lyrics(video_id: str) -> str | None:
    try:
        from ytmusicapi import YTMusic

        yt = YTMusic()
        browse_id = yt.get_watch_playlist(video_id).get("lyrics")
        if not browse_id:
            return None
        return (yt.get_lyrics(browse_id) or {}).get("lyrics")
    except Exception:
        return None


def find_lyrics(title: str, credits: list[str], video_id: str | None, artist: str | None = None) -> Found | None:
    direct = lrclib_by_title_artist(title, artist)
    if direct:
        return direct
    exact_text = ytmusic_lyrics(video_id) if video_id else None
    exact = Found(exact_text, "ytmusic", None) if exact_text and title_in_lyrics(title, exact_text) else None

    originals: list[Found] = []
    hit = lrclib_by_credits(title, credit_surnames(credits))
    if hit:
        originals.append(hit)
    if not originals or exact:
        for performer in musicbrainz_performers(title, credits):
            hit = lrclib_by_artist(title, performer)
            if hit:
                originals.append(hit)
                break
    if not originals:
        hit = lrclib_by_majority(title)
        if hit:
            originals.append(hit)

    if exact:
        # prefer an original that is recognisably the same song as the exact track
        for o in originals:
            if word_overlap(o.text, exact.text) >= AGREEMENT:
                return o
        return exact
    return originals[0] if originals else None
