from songs import lyrics
from songs.lyrics import Found

GLORIA_ORIG = "Gloria\nManchi tu nell'aria\nManchi ad una mano\nChe lavora piano"
GLORIA_YT = "Gloria\nManchi tu nell'aria\nManchi ad una mano\nChe lavora lento"

DESCRIPTION = """Provided to YouTube by Kontor New Media GmbH

Gloria · Generazione Anni '80

Artist: Generazione Anni '80
Composer, Lyricist: G.Bigazzi
Music  Publisher: Melodi
Composer, Lyricist: U.Tozzi
"""


def test_parse_credits_from_youtube_description():
    assert lyrics.parse_credits(DESCRIPTION) == ["G.Bigazzi", "U.Tozzi"]
    assert lyrics.credit_surnames(["G.Bigazzi", "U.Tozzi", "Donatella Rettore"]) == ["Bigazzi", "Tozzi", "Rettore"]


def _patch(monkeypatch, exact=None, by_credits=None, performers=(), by_artist=None):
    monkeypatch.setattr(lyrics, "ytmusic_lyrics", lambda vid: exact)
    monkeypatch.setattr(lyrics, "lrclib_by_credits", lambda t, s: by_credits)
    monkeypatch.setattr(lyrics, "musicbrainz_performers", lambda t, c: list(performers))
    monkeypatch.setattr(lyrics, "lrclib_by_artist", lambda t, a: by_artist)
    monkeypatch.setattr(lyrics, "lrclib_by_majority", lambda t: None)
    monkeypatch.setattr(lyrics, "lrclib_by_title_artist", lambda t, a: None)


def test_original_preferred_when_it_matches_exact_track(monkeypatch):
    _patch(monkeypatch, exact=GLORIA_YT, by_credits=Found(GLORIA_ORIG, "lrclib", "Umberto Tozzi"))
    assert lyrics.find_lyrics("Gloria", ["U.Tozzi"], "vid").artist == "Umberto Tozzi"


def test_exact_track_wins_when_original_is_a_different_song(monkeypatch):
    _patch(monkeypatch, exact=GLORIA_YT, by_credits=Found("Gloria, gloria in excelsis deo, alleluia", "lrclib", "Chor"))
    assert lyrics.find_lyrics("Gloria", [], "vid").source == "ytmusic"


def test_exact_track_ignored_if_title_missing(monkeypatch):
    # YouTube linked the Spanish text; the original is found via MusicBrainz
    _patch(monkeypatch, exact="Cuando vivo solo sueño un horizonte", performers=["Andrea Bocelli"],
           by_artist=Found("Con te partirò, paesi che non ho mai veduto", "musicbrainz+lrclib", "Andrea Bocelli"))
    found = lyrics.find_lyrics("Con te partiro", ["Sartori"], "vid")
    assert found.artist == "Andrea Bocelli"


def test_nothing_verified_means_missing(monkeypatch):
    _patch(monkeypatch, exact="Who's gonna tell you when it's too late?")
    assert lyrics.find_lyrics("Piccolo amore", [], "vid") is None


def _entries(*artists):
    return [{"artistName": a, "trackName": "Il tempo se ne va", "plainLyrics": f"testo {a}"} for a in artists]


def test_majority_artist_wins_for_classics(monkeypatch):
    monkeypatch.setattr(lyrics, "_get_json", lambda url, params: _entries(*["Adriano Celentano"] * 5, "Karaoke Band"))
    assert lyrics.lrclib_by_majority("Il tempo se ne va").artist == "Adriano Celentano"


def test_no_majority_means_no_guess(monkeypatch):
    monkeypatch.setattr(lyrics, "_get_json", lambda url, params: _entries("The Doors", "U2", "Laura Branigan", "Van Morrison"))
    assert lyrics.lrclib_by_majority("Il tempo se ne va") is None


def test_same_title_ignores_accents_and_suffixes():
    assert lyrics.same_title("Lailolà", "Lailola")
    assert lyrics.same_title("Perverso", "Perverso (Italian Version)")
    assert not lyrics.same_title("Gloria in excelsis", "Gloria")
