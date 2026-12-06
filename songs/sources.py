"""Where songs come from: links of the big streaming services, or a text search.

Every source yields the same thing: TrackRefs (title, artist, maybe ISRC).
No developer accounts are needed:
  Deezer       official public API (also the search, and the ISRC lookup for everything else)
  Apple Music  official iTunes lookup API; playlists from the public web page
  Spotify      public embed pages (open.spotify.com/embed/...)
  YouTube      yt-dlp (single videos and playlists, YouTube Music included)
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlparse

import httpx

from .textproc import base_title, fold

BROWSER = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 "
                  "(KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}
_client = httpx.Client(headers=BROWSER, timeout=20, follow_redirects=True)
_last_deezer = 0.0


class SourceError(RuntimeError):
    pass


@dataclass
class TrackRef:
    title: str
    artist: str | None = None
    isrc: str | None = None
    source: str = ""
    source_id: str | None = None
    video_id: str | None = None      # YouTube: lets the lyrics search use the exact track
    credits: list[str] = field(default_factory=list)  # composer/lyricist, from YouTube descriptions
    cover: str | None = None
    album: str | None = None
    duration: int | None = None


@dataclass
class Resolved:
    kind: str                 # "track" or "collection"
    title: str | None
    source: str
    tracks: list[TrackRef]


# --- helpers ------------------------------------------------------------------


def _get(url: str, **params) -> httpx.Response:
    try:
        r = _client.get(url, params=params or None)
    except httpx.HTTPError as e:
        raise SourceError(f"{urlparse(url).netloc} nicht erreichbar: {e}") from e
    if r.status_code != 200:
        raise SourceError(f"{urlparse(url).netloc} antwortet mit {r.status_code}")
    return r


def _deezer(path: str, **params) -> dict:
    """Deezer allows 50 requests / 5 s; stay well below and retry on its quota error."""
    global _last_deezer
    for attempt in range(4):
        wait = 0.12 - (time.monotonic() - _last_deezer)
        if wait > 0:
            time.sleep(wait)
        _last_deezer = time.monotonic()
        data = _get(f"https://api.deezer.com/{path}", **params).json()
        err = data.get("error") if isinstance(data, dict) else None
        if not err:
            return data
        if err.get("code") == 4:  # quota exceeded
            time.sleep(2 * (attempt + 1))
            continue
        raise SourceError(f"Deezer: {err.get('message')}")
    raise SourceError("Deezer: zu viele Anfragen")


def _deezer_ref(t: dict) -> TrackRef:
    return TrackRef(
        title=t.get("title") or "", artist=(t.get("artist") or {}).get("name"), isrc=t.get("isrc"),
        source="deezer", source_id=str(t.get("id")), cover=(t.get("album") or {}).get("cover_medium"),
        album=(t.get("album") or {}).get("title"), duration=t.get("duration"),
    )


def _split_artists(text: str | None) -> str | None:
    """Spotify writes "KAROL G,\xa0Judeline" – keep them readable, first artist first."""
    if not text:
        return None
    return ", ".join(p.strip() for p in text.replace("\xa0", " ").split(",") if p.strip())


# --- search -------------------------------------------------------------------


def search(query: str, limit: int = 10) -> list[TrackRef]:
    """Text search (Deezer). Results come with cover and ISRC-able ids."""
    data = _deezer("search", q=query, limit=limit)
    return [_deezer_ref(t) for t in data.get("data", [])]


def enrich(ref: TrackRef) -> TrackRef:
    """Add ISRC and canonical title/artist via Deezer, if the source did not give them."""
    if ref.isrc:
        return ref
    try:
        if ref.source == "deezer" and ref.source_id:
            full = _deezer(f"track/{ref.source_id}")
            ref.isrc = full.get("isrc")
            return ref
        query = f"{ref.artist} {base_title(ref.title)}" if ref.artist else ref.title
        hits = _deezer("search", q=query, limit=10).get("data", [])
    except SourceError:
        return ref
    want_title = fold(base_title(ref.title)).split()
    want_artist = fold(ref.artist or "").replace(",", " ").split()
    for h in hits:
        same_title = fold(base_title(h.get("title", ""))).split() == want_title
        hit_artist = fold((h.get("artist") or {}).get("name", ""))
        same_artist = not want_artist or want_artist[0] in hit_artist.split()
        if same_title and same_artist:
            full = _deezer(f"track/{h['id']}")
            ref.isrc = full.get("isrc")
            ref.cover = ref.cover or (h.get("album") or {}).get("cover_medium")
            ref.artist = ref.artist or (h.get("artist") or {}).get("name")
            break
    return ref


# --- links --------------------------------------------------------------------


def is_link(text: str) -> bool:
    return bool(re.match(r"^\s*(https?://|spotify:)", text))


def resolve(link: str) -> Resolved:
    """Song or playlist/album behind a streaming link."""
    link = link.strip()
    if link.startswith("spotify:"):
        _, kind, sid = link.split(":")[:3]
        return _spotify(kind, sid)
    u = urlparse(link)
    host = u.netloc.lower().removeprefix("www.").removeprefix("m.")
    if host in ("link.deezer.com", "deezer.page.link", "spotify.link", "on.soundcloud.com"):
        u = urlparse(str(_client.get(link).url))  # short link -> real link
        host = u.netloc.lower().removeprefix("www.")
    parts = [p for p in u.path.split("/") if p]
    if host.endswith("spotify.com"):
        parts = [p for p in parts if not p.startswith("intl-") and p != "embed"]
        if len(parts) >= 2:
            return _spotify(parts[0], parts[1])
    if host.endswith("music.apple.com"):
        return _apple(parts, parse_qs(u.query), link)
    if host.endswith("deezer.com"):
        parts = [p for p in parts if len(p) != 2]  # drop the country ("de")
        if len(parts) >= 2:
            return _deezer_link(parts[0], parts[1])
    if host.endswith(("youtube.com", "youtu.be")):
        return _youtube(link)
    raise SourceError("Diesen Link kenne ich nicht. Unterstützt: Spotify, Apple Music, YouTube (Music), Deezer.")


def _deezer_link(kind: str, sid: str) -> Resolved:
    if kind == "track":
        return Resolved("track", None, "deezer", [_deezer_ref(_deezer(f"track/{sid}"))])
    if kind in ("album", "playlist"):
        meta = _deezer(f"{kind}/{sid}")
        tracks, url = [], f"{kind}/{sid}/tracks"
        params = {"limit": 100, "index": 0}
        while True:
            page = _deezer(url, **params)
            tracks += [_deezer_ref(t) for t in page.get("data", [])]
            if not page.get("next") or len(tracks) >= 500:
                break
            params["index"] += 100
        return Resolved("collection", meta.get("title"), "deezer", tracks)
    raise SourceError(f"Deezer-{kind}-Links werden nicht unterstützt")


def _spotify(kind: str, sid: str) -> Resolved:
    if kind not in ("track", "album", "playlist"):
        raise SourceError(f"Spotify-{kind}-Links werden nicht unterstützt")
    html = _get(f"https://open.spotify.com/embed/{kind}/{sid}").text
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        raise SourceError("Spotify-Seite nicht lesbar (evtl. privat oder regional gesperrt)")
    entity = json.loads(m.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    if kind == "track":
        artists = ", ".join(a.get("name", "") for a in entity.get("artists", []))
        return Resolved("track", None, "spotify", [TrackRef(entity.get("name") or entity.get("title"), artists or None,
                                                            source="spotify", source_id=sid)])
    tracks = []
    for t in entity.get("trackList", []):
        tid = (t.get("uri") or "").split(":")[-1] or None
        tracks.append(TrackRef(t.get("title", ""), _split_artists(t.get("subtitle")), source="spotify", source_id=tid))
    return Resolved("collection", entity.get("name") or entity.get("title"), "spotify", tracks)


def _itunes_ref(r: dict) -> TrackRef:
    return TrackRef(r.get("trackName", ""), r.get("artistName"), source="apple", source_id=str(r.get("trackId")),
                    cover=r.get("artworkUrl100"), album=r.get("collectionName"),
                    duration=(r.get("trackTimeMillis") or 0) // 1000 or None)


def _apple(parts: list[str], query: dict, link: str) -> Resolved:
    country = parts[0] if parts and len(parts[0]) == 2 else "de"
    kind = next((p for p in parts if p in ("song", "album", "playlist")), None)
    sid = parts[-1] if parts else ""
    if kind == "album" and "i" in query:  # a single song shown inside its album
        kind, sid = "song", query["i"][0]
    if kind == "song":
        res = _get("https://itunes.apple.com/lookup", id=sid, country=country).json().get("results", [])
        if not res:
            raise SourceError("Song bei Apple Music nicht gefunden")
        return Resolved("track", None, "apple", [_itunes_ref(res[0])])
    if kind == "album":
        res = _get("https://itunes.apple.com/lookup", id=sid, entity="song", country=country).json().get("results", [])
        songs = [r for r in res if r.get("wrapperType") == "track"]
        title = next((r.get("collectionName") for r in res if r.get("wrapperType") == "collection"), None)
        return Resolved("collection", title, "apple", [_itunes_ref(r) for r in songs])
    if kind == "playlist":
        html = _get(link).text
        m = re.search(r'<script type="application/json" id="serialized-server-data">(.*?)</script>', html, re.S)
        if not m:
            raise SourceError("Apple-Music-Playlist nicht lesbar (evtl. privat)")
        pairs: list[tuple[str, str]] = []

        def walk(o):
            if isinstance(o, dict):
                if isinstance(o.get("title"), str) and isinstance(o.get("artistName"), str):
                    pairs.append((o["title"], o["artistName"]))
                    return
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)

        walk(json.loads(m.group(1)))
        name = re.search(r'"@type":"MusicPlaylist","name":"([^"]+)"', html)
        seen, tracks = set(), []
        for title, artist in pairs:
            if (title, artist) not in seen:
                seen.add((title, artist))
                tracks.append(TrackRef(title, artist, source="apple"))
        return Resolved("collection", name.group(1) if name else None, "apple", tracks)
    raise SourceError("Diesen Apple-Music-Link kenne ich nicht")


YT_NOISE = re.compile(
    r"\s*[\(\[](official|offizielles|video|audio|lyrics?|lyric video|visualizer|hd|4k|remaster(ed)?|live)[^\)\]]*[\)\]]",
    re.I,
)


def _youtube_ref(e: dict) -> TrackRef:
    from .lyrics import parse_credits

    title, artist = e.get("track"), e.get("artist") or (e.get("artists") or [None])[0]
    if not title:  # normal video: "Artist - Title (Official Video)"
        raw = YT_NOISE.sub("", e.get("title") or "").strip()
        if " - " in raw:
            artist, title = [p.strip() for p in raw.split(" - ", 1)]
        else:
            title, artist = raw, (e.get("uploader") or "").removesuffix(" - Topic") or None
    return TrackRef(title, artist, source="youtube", source_id=e.get("id"), video_id=e.get("id"),
                    credits=parse_credits(e.get("description") or ""))


def _youtube(link: str) -> Resolved:
    import yt_dlp

    link = link.replace("music.youtube.com", "www.youtube.com")
    is_list = "list=" in link and "watch?v=" not in link
    opts = {"quiet": True, "skip_download": True, "ignoreerrors": True, "noplaylist": not is_list}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(link, download=False)
    except Exception as e:
        raise SourceError(f"YouTube nicht lesbar: {e}") from e
    if not info:
        raise SourceError("YouTube nicht lesbar")
    if is_list:
        tracks = [_youtube_ref(e) for e in info.get("entries") or [] if e]
        return Resolved("collection", info.get("title"), "youtube", tracks)
    return Resolved("track", None, "youtube", [_youtube_ref(info)])
