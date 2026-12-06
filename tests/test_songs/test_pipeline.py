from songs import db, pipeline, textproc, translate

from .conftest import add_song

# Selbst geschriebene Testzeilen (keine echten Songtexte im öffentlichen Repo)
AZZURRO = """Aspetto il mare tutto l'anno
E all'alba arriva qua
[Chorus]
Azzurro, il cielo è così azzurro
E caldo per noi"""


def fake_llm(monkeypatch, calls=None):
    def lines(lyrics, distinct, src, tgt, **kw):
        if calls is not None:
            calls.extend(distinct)
        return [f"DE: {l}" for l in distinct]

    monkeypatch.setattr(translate, "translate_lines", lines)
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [[f"m:{t}" for t in it["tokens"]] for it in items])


def test_every_token_becomes_an_occurrence(playlist):
    sid = add_song(playlist, 1, "Azzurro", AZZURRO)
    pipeline.build_words(sid)
    report = pipeline.coverage(sid)
    expected = sum(len(textproc.tokenize(l)) for l in textproc.clean_lyrics(AZZURRO))
    assert report["complete"]
    assert report["tokens"] == report["mapped"] == expected == 21


def test_repeated_word_is_one_card_with_all_occurrences(playlist):
    sid = add_song(playlist, 1, "Azzurro", AZZURRO)
    pipeline.build_words(sid)
    conn = db.connect()
    word = conn.execute("SELECT id FROM words WHERE form = 'azzurro'").fetchone()
    n = conn.execute("SELECT COUNT(*) FROM occurrences WHERE word_id = ?", (word["id"],)).fetchone()[0]
    assert n == 2  # "Azzurro, il cielo è così azzurro"


def test_word_is_shared_across_songs(playlist, monkeypatch):
    fake_llm(monkeypatch)
    s1 = add_song(playlist, 1, "A", "tu sei l'amore")
    s2 = add_song(playlist, 2, "B", "amore mio")
    for sid in (s1, s2):
        pipeline.build_words(sid)
        pipeline.translate_song(sid)
    conn = db.connect()
    cards = conn.execute(
        "SELECT COUNT(*) FROM cards c JOIN words w ON w.id = c.word_id WHERE w.form = 'amore'"
    ).fetchone()[0]
    assert cards == 1
    statuses = {r[0] for r in conn.execute("SELECT status FROM songs")}
    assert statuses == {"ready"}


def test_translation_is_stored_per_occurrence_in_context(playlist, monkeypatch):
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "la vedo\nla notte")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    rows = db.connect().execute(
        "SELECT ot.meaning FROM occurrences o JOIN occurrence_translations ot ON ot.occurrence_id = o.id "
        "WHERE o.surface = 'la'"
    ).fetchall()
    assert len(rows) == 2  # one card "la", but a meaning for each line


def test_manual_lyrics_replace_old_words(playlist, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    sid = add_song(playlist, 1, "A", "vecchio testo")
    pipeline.build_words(sid)
    pipeline.set_manual_lyrics(sid, "nuovo testo giusto")
    pipeline.build_words(sid)
    surf = [r[0] for r in db.connect().execute("SELECT surface FROM occurrences WHERE song_id = ? ORDER BY token_idx", (sid,))]
    assert surf == ["nuovo", "testo", "giusto"]
    assert pipeline.coverage(sid)["complete"]


def test_repeated_lines_are_translated_once_but_stored_for_each(playlist, monkeypatch):
    calls = []
    fake_llm(monkeypatch, calls)
    sid = add_song(playlist, 1, "Tornerò", "Tornerò\nun anno senza te\nTornerò")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    assert calls == ["Tornerò", "un anno senza te"]
    n = db.connect().execute(
        "SELECT COUNT(*) FROM line_translations lt JOIN lines l ON l.id = lt.line_id WHERE l.song_id = ?", (sid,)
    ).fetchone()[0]
    assert n == 3


def test_elision_gets_a_note(playlist, monkeypatch):
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "c'è l'amore nel mio cuore")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    notes = dict(db.connect().execute(
        "SELECT o.surface, ot.note FROM occurrences o JOIN occurrence_translations ot ON ot.occurrence_id = o.id"
    ).fetchall())
    assert notes["c'"] == "Kurzform von ci"
    assert notes["l'"] == "Kurzform von lo / la"
    assert notes["amore"] == ""


def test_user_corrections_survive_a_lyrics_edit(playlist, monkeypatch):
    monkeypatch.setattr(pipeline, "wake", lambda: None)
    fake_llm(monkeypatch)
    sid = add_song(playlist, 1, "A", "la vedo\nla notte")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    conn = db.connect()
    occ = conn.execute("SELECT o.id, o.line_id FROM occurrences o JOIN lines l ON l.id = o.line_id "
                       "WHERE l.text = 'la vedo' AND o.surface = 'la'").fetchone()
    with db.tx() as c:
        c.execute("UPDATE occurrence_translations SET meaning = 'sie', source = 'user' WHERE occurrence_id = ?", (occ["id"],))
        c.execute("UPDATE line_translations SET text = 'ich sehe sie', source = 'user' WHERE line_id = ?", (occ["line_id"],))

    pipeline.set_manual_lyrics(sid, "la vedo\nla notte\nun verso nuovo")  # a missing line added
    pipeline.build_words(sid)
    pipeline.translate_song(sid)

    row = conn.execute(
        "SELECT ot.meaning, ot.source, lt.text AS line_tr FROM occurrences o JOIN lines l ON l.id = o.line_id "
        "JOIN occurrence_translations ot ON ot.occurrence_id = o.id JOIN line_translations lt ON lt.line_id = l.id "
        "WHERE l.text = 'la vedo' AND o.surface = 'la'"
    ).fetchone()
    assert (row["meaning"], row["source"], row["line_tr"]) == ("sie", "user", "ich sehe sie")
    assert pipeline.coverage(sid)["complete"]
    new_words = conn.execute("SELECT COUNT(*) FROM occurrences o JOIN occurrence_translations ot "
                             "ON ot.occurrence_id = o.id WHERE o.song_id = ?", (sid,)).fetchone()[0]
    assert new_words == 7  # la vedo / la notte / un verso nuovo


def test_expressions_are_added_after_the_words(playlist, monkeypatch):
    fake_llm(monkeypatch)
    monkeypatch.setattr(translate, "find_expressions", lambda lines, src, tgt: [
        [("intorno a me", "um mich herum"), ("con amore", "mit Liebe")] for _ in lines
    ])
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [
        [{"intorno": "um", "a": "zu", "me": "mich", "con": "mit", "amore": "Liebe"}[t] for t in it["tokens"]]
        for it in items
    ])
    sid = add_song(playlist, 1, "A", "intorno a me con amore")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    phrases = dict(db.connect().execute(
        "SELECT o.surface, ot.phrase FROM occurrences o JOIN occurrence_translations ot ON ot.occurrence_id = o.id"
    ).fetchall())
    assert phrases["a"] == "intorno a me = um mich herum"
    assert phrases["amore"] is None  # "con amore = mit Liebe" adds nothing to the single words


def test_song_is_ready_even_if_expressions_fail(playlist, monkeypatch):
    fake_llm(monkeypatch)

    def broken(*a, **kw):
        return [[] for _ in a[0]]

    monkeypatch.setattr(translate, "find_expressions", broken)
    sid = add_song(playlist, 1, "A", "ciao amore")
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    assert db.connect().execute("SELECT status FROM song_translations WHERE song_id = ?", (sid,)).fetchone()[0] == "done"
