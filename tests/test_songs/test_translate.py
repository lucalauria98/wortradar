from songs import translate


def W(token, meaning):
    return [token, meaning]


def test_misaligned_line_is_retried_alone(tmpdb, monkeypatch):
    items = [
        {"line": "la vedo", "lang": "it", "translation": "ich sehe sie", "tokens": ["la", "vedo"]},
        {"line": "la notte", "lang": "it", "translation": "die Nacht", "tokens": ["la", "notte"]},
    ]
    answers = iter([
        {"lines": [[W("la", "sie")], [W("la", "die"), W("notte", "Nacht")]]},  # line 1 too short
        {"lines": [[W("la", "sie"), W("vedo", "sehe")]]},  # retry of line 1 alone
    ])
    monkeypatch.setattr(translate, "_chat", lambda prompt, schema, kind="words": next(answers))
    out = translate.translate_words(items, "de")
    assert out == [["sie", "sehe"], ["die", "Nacht"]]


def test_line_numbers_are_stripped(tmpdb, monkeypatch):
    monkeypatch.setattr(translate, "_chat", lambda prompt, schema, kind="words": {"lines": ["1. Ich sehe den Zug", "2) wegfahren"]})
    assert translate.translate_lines(["a", "b"], ["a", "b"], "it", "de") == ["Ich sehe den Zug", "wegfahren"]


def test_shifted_answer_is_detected():
    # the model wrote the next Italian word instead of the meaning ("Sarà = perché")
    shifted = [W("perché", "weil"), W("ti", "dich"), W("amo", "liebe"), W("", "")]
    assert translate._aligned(shifted, ["Sarà", "perché", "ti", "amo"]) is None
    good = [W("Sarà", "wird"), W("perché", "weil"), W("ti", "dich"), W("amo", "liebe")]
    assert translate._aligned(good, ["Sarà", "perché", "ti", "amo"]) == ["wird", "weil", "dich", "liebe"]
