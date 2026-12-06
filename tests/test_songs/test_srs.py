from songs import db, pipeline, srs, translate

from .conftest import add_song


def ready_song(playlist, monkeypatch, position, title, lyrics):
    monkeypatch.setattr(translate, "translate_lines", lambda lyrics, distinct, *a, **kw: ["x"] * len(distinct))
    monkeypatch.setattr(translate, "translate_words", lambda items, tgt: [[f"m:{t}" for t in it["tokens"]] for it in items])
    sid = add_song(playlist, position, title, lyrics)
    pipeline.build_words(sid)
    pipeline.translate_song(sid)
    return sid


def test_new_cards_are_shuffled_but_stable(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, 1, "A", "a b c d e f g h\ni j k l m n o p")
    order = []
    for _ in range(8):
        card = srs.next_card([sid], "de")["card_id"]
        assert srs.next_card([sid], "de")["card_id"] == card  # reloading shows the same card
        order.append(srs.card_view(card, [sid])["word"])
        srs.review(card, 4, sid)
    assert order != sorted(order)  # not in lyric order


def test_next_card_never_comes_from_the_same_line(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, 1, "A", "uno due tre\nquattro cinque sei")
    avoid = None
    for _ in range(6):
        card = srs.next_card([sid], "de", avoid)["card_id"]
        view = srs.card_view(card, [sid], avoid)
        if avoid and view["line_id"] == avoid:
            # only allowed when no card of another line is left
            left = srs.next_card([sid], "de")
            assert left["card_id"] == card
        avoid = view["line_id"]
        srs.review(card, 4, sid)


def test_alternating_lines_while_both_have_new_words(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, 1, "A", "uno due\ntre quattro")
    first = srs.next_card([sid], "de")["card_id"]
    line1 = srs.card_view(first, [sid])["line_id"]
    srs.review(first, 4, sid)
    second = srs.next_card([sid], "de", line1)["card_id"]
    assert srs.card_view(second, [sid], line1)["line_id"] != line1


def test_learning_a_word_in_one_song_counts_for_the_other(playlist, monkeypatch):
    s1 = ready_song(playlist, monkeypatch, 1, "A", "amore")
    s2 = ready_song(playlist, monkeypatch, 2, "B", "amore")
    card = srs.next_card([s1], "de")["card_id"]
    srs.review(card, 4, s1)  # easy -> straight to review state
    assert srs.progress([s2], "de")["known"] == 1
    assert srs.progress([s2], "de")["understood"] == 100
    assert srs.next_card([s2], "de")["card_id"] is None


def test_card_shows_context_of_the_studied_song(playlist, monkeypatch):
    s1 = ready_song(playlist, monkeypatch, 1, "A", "ciao amore")
    s2 = ready_song(playlist, monkeypatch, 2, "B", "amore mio")
    card = db.connect().execute(
        "SELECT c.id FROM cards c JOIN words w ON w.id = c.word_id WHERE w.form = 'amore'"
    ).fetchone()[0]
    view = srs.card_view(card, [s2])
    assert view["line"] == "amore mio"
    assert view["songs"] == ["A", "B"]


def test_review_log_is_append_only(playlist, monkeypatch):
    sid = ready_song(playlist, monkeypatch, 1, "A", "ciao")
    card = srs.next_card([sid], "de")["card_id"]
    srs.review(card, 1, sid)
    srs.review(card, 3, sid)
    assert db.connect().execute("SELECT COUNT(*) FROM reviews WHERE card_id = ?", (card,)).fetchone()[0] == 2


def test_daily_new_limit(playlist, monkeypatch, tmpdb):
    db.set_setting("new_per_day", "1")
    sid = ready_song(playlist, monkeypatch, 1, "A", "uno due")
    card = srs.next_card([sid], "de")["card_id"]
    srs.review(card, 4, sid)
    assert srs.next_card([sid], "de") ["reason"] == "limit"
    srs.add_new_today(1)
    assert srs.next_card([sid], "de")["card_id"] is not None
