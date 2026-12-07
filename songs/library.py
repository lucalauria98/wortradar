"""Songs für die gemeinsame Bibliothek (Startseite): alle Songs aus den Sammlungen des Nutzers.

Die Datenhaltung bleibt getrennt (Texte in `public`, Songs im Schema `songs`); die Bibliothek zeigt nur beides
nebeneinander. Drei Abfragen, egal wie viele Songs es sind (Songs, dann je Zielsprache Token-Zählung und Kartenstände).
"""
from __future__ import annotations

from . import db, pipeline, srs

# Texte für Songs, die noch nicht fertig sind (gleiche Worte wie in der Songs-Oberfläche)
STATUS_LABEL = {
    "pending": "Suche Text", "lyrics": "Text gefunden", "missing": "Keine Lyrics",
    "translating": "Übersetzung", "error": "Fehler",
}


def library_songs() -> list[dict]:
    """Jeder Song des Nutzers einmal (auch wenn er in mehreren Sammlungen steht), neueste zuerst.

    Je Song: id, title, artist, cover, status (ready/translating/…), status_label, understood (% verstanden,
    nur bei fertigen Songs, sonst None)."""
    rows = db.connect().execute(
        """
        SELECT DISTINCT ON (s.id) s.id, s.title, s.artist, s.original_artist, s.cover, s.status,
               p.target_lang, st.status AS tr_status, ps.added_at
        FROM playlist_songs ps
        JOIN songs s ON s.id = ps.song_id
        JOIN playlists p ON p.id = ps.playlist_id
        LEFT JOIN song_translations st ON st.song_id = s.id AND st.target_lang = p.target_lang
        ORDER BY s.id, ps.added_at
        """
    ).fetchall()
    rows = sorted(rows, key=lambda r: r["added_at"], reverse=True)
    ready_by_lang: dict[str, list[str]] = {}
    for r in rows:
        if pipeline.display_status(r["status"], r["tr_status"]) == "ready":
            ready_by_lang.setdefault(r["target_lang"], []).append(r["id"])
    understood: dict[str, int] = {}
    for lang, ids in ready_by_lang.items():
        for sid, prog in srs.progress_by_song(ids, lang).items():
            understood[sid] = prog["understood"]
    out = []
    for r in rows:
        status = pipeline.display_status(r["status"], r["tr_status"])
        out.append({
            "id": r["id"], "title": r["title"],
            "artist": r["original_artist"] or r["artist"] or "",
            "cover": r["cover"], "status": status, "status_label": STATUS_LABEL.get(status, status),
            "understood": understood.get(r["id"]) if status == "ready" else None,
        })
    return out
