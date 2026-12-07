import httpx
import pytest

from songs import translate


@pytest.fixture(autouse=True)
def groq(monkeypatch):
    """Diese Tests prüfen den Groq-Weg, egal was die Umgebung als Anbieter vorgibt."""
    monkeypatch.setattr(translate, "PROVIDER", "groq")
    monkeypatch.setattr(translate, "GROQ_API_KEY", "test-key")
    translate.config_reset()
    yield
    translate.config_reset()


def test_strict_schema_closes_objects_and_drops_counts():
    schema = {"type": "object", "properties": {"lines": {"type": "array", "minItems": 2, "maxItems": 2,
              "items": {"type": "object", "properties": {"token": {"type": "string"}}}}}, "required": ["lines"]}
    strict = translate.strict_schema(schema)
    assert strict["additionalProperties"] is False
    assert "minItems" not in strict["properties"]["lines"]
    item = strict["properties"]["lines"]["items"]
    assert item["additionalProperties"] is False and item["required"] == ["token"]


class FakeResponse:
    def __init__(self, status, payload=None, headers=None, text=""):
        self.status_code, self._payload, self.headers, self.text = status, payload, headers or {}, text

    def json(self):
        return self._payload


def test_groq_waits_on_rate_limit_then_succeeds(tmpdb, monkeypatch):
    answers = iter([
        FakeResponse(429, headers={"retry-after": "0"}, text="Rate limit reached ... tokens per minute (TPM)"),
        FakeResponse(200, {"choices": [{"message": {"content": '{"lines": ["ciao"]}'}}], "usage": {"total_tokens": 42}}),
    ])
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: next(answers))
    monkeypatch.setattr(translate.time, "sleep", lambda s: None)
    assert translate._groq("p", {"type": "object"}, 100, 10) == {"lines": ["ciao"]}


def test_groq_daily_limit_is_reported(tmpdb, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: FakeResponse(429, text="Rate limit reached ... tokens per day (TPD)"))
    try:
        translate._groq("p", {"type": "object"}, 100, 10)
    except translate.LLMError as e:
        assert "Tageslimit" in str(e)
    else:
        raise AssertionError("expected LLMError")


def test_free_tier_lock_stops_before_calling(tmpdb, monkeypatch):
    calls = []
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: calls.append(1))
    monkeypatch.setattr(translate, "DAILY_TOKENS", 100)
    translate._record_usage(100)  # today's budget is used up
    try:
        translate._groq("p", {"type": "object"}, 100, 10)
    except translate.LLMError as e:
        assert "Tagesrahmen" in str(e)
    else:
        raise AssertionError("expected LLMError")
    assert calls == []  # not a single request went out


def test_usage_is_counted(tmpdb, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: FakeResponse(
        200, {"choices": [{"message": {"content": "{}"}}], "usage": {"total_tokens": 1234}}))
    translate._groq("p", {"type": "object"}, 100, 10)
    translate._groq("p", {"type": "object"}, 100, 10)
    assert translate.usage_today() == (2, 2468)


def test_lock_counts_each_model_separately(tmpdb, monkeypatch):
    monkeypatch.setattr(translate, "DAILY_TOKENS", 100)
    translate._record_usage(100, "qwen/qwen3.8-27b")
    assert translate.budget_exhausted("qwen/qwen3.8-27b")
    assert not translate.budget_exhausted("openai/gpt-oss-120b")
