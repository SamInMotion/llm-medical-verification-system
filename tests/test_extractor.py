import inspect
import types

import pytest

import pipeline.extractor as ex

GOOD = ('{"entities":[{"text_mention":"asthma","entity_type":"condition","icd10_code":"J45.909"}],'
        '"language_detected":"en"}')


def test_fenced_json_is_parsed():
    out = ex._parse_response("```json\n" + GOOD + "\n```")
    assert out["entities"][0]["text_mention"] == "asthma"
    assert out["language_detected"] == "en"


def test_entity_missing_entity_type_is_dropped_silently():
    out = ex._parse_response('{"entities":[{"text_mention":"asthma"}],"language_detected":"en"}')
    assert out == {"entities": [], "language_detected": "en"}


def test_truncated_reply_without_braces_is_an_error():
    assert ex._parse_response(GOOD[:60])["error"] == "No JSON found in Claude response"


def test_top_level_list_is_an_error():
    assert ex._parse_response("[1,2]")["error"] == "Response missing 'entities' field"


def test_non_string_code_passes_validation():
    out = ex._parse_response('{"entities":[{"text_mention":"a","entity_type":"other","icd10_code":123}]}')
    assert out["entities"][0]["icd10_code"] == 123


def test_empty_text_is_rejected_before_any_call():
    assert ex.extract_entities("")["error"] == "Empty input"


def test_missing_key_is_rejected(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert ex.extract_entities("Patient has asthma.")["error"] == "No API key provided"


def test_extraction_with_fake_client(monkeypatch):
    class Messages:
        def create(self, **kwargs):
            return types.SimpleNamespace(content=[types.SimpleNamespace(text=GOOD)])

    class Client:
        def __init__(self, api_key):
            self.messages = Messages()

    monkeypatch.setattr(ex, "Anthropic", Client)
    out = ex.extract_entities("Patient has asthma.", api_key="test")
    assert out["entities"][0]["icd10_code"] == "J45.909"


def test_model_id_is_not_the_retired_snapshot():
    assert "claude-sonnet-4-20250514" not in inspect.getsource(ex)


def _capture_model(monkeypatch):
    seen = {}

    class Messages:
        def create(self, **kwargs):
            seen.update(kwargs)
            return types.SimpleNamespace(content=[types.SimpleNamespace(text=GOOD)])

    class Client:
        def __init__(self, api_key):
            self.messages = Messages()

    monkeypatch.setattr(ex, "Anthropic", Client)
    return seen


def test_model_is_read_from_environment(monkeypatch):
    seen = _capture_model(monkeypatch)
    monkeypatch.setenv("MEDTERMCHECK_MODEL", "example-model")
    ex.extract_entities("Patient has asthma.", api_key="k")
    assert seen["model"] == "example-model"


def test_default_model_is_used_when_unset(monkeypatch):
    seen = _capture_model(monkeypatch)
    monkeypatch.delenv("MEDTERMCHECK_MODEL", raising=False)
    ex.extract_entities("Patient has asthma.", api_key="k")
    assert seen["model"] == ex.DEFAULT_MODEL
