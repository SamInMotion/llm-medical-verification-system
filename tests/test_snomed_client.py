import pytest
import requests

import ontology.snomed_client as sc
from ontology.snomed_client import FALLBACK_CONCEPTS, SNOMEDClient

SEPSIS = {"items": [{"conceptId": "91302008", "pt": {"term": "Sepsis"},
                     "fsn": {"term": "Sepsis (disorder)"}, "active": True}]}


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload

    def json(self):
        if self.payload is None:
            raise requests.exceptions.JSONDecodeError("not json", "", 0)
        return self.payload


def serve(monkeypatch, response):
    monkeypatch.setattr(sc.requests, "get", lambda *args, **kwargs: response)


def test_fallback_size():
    assert len(FALLBACK_CONCEPTS) == 20


def test_connection_failure_uses_fallback(network_down):
    client = SNOMEDClient()
    r = client.verify_term("diabetes mellitus")
    assert (r["found"], r["conceptId"], r["source"]) == (True, "73211009", "fallback")
    assert client.is_api_available() is False


def test_api_payload_is_labelled_api(monkeypatch):
    serve(monkeypatch, FakeResponse(200, SEPSIS))
    r = SNOMEDClient().verify_term("sepsis")
    assert (r["found"], r["conceptId"], r["source"], r["fsn"]) == (True, "91302008", "api", "Sepsis (disorder)")


def test_api_empty_result_is_not_found(monkeypatch):
    serve(monkeypatch, FakeResponse(200, {"items": []}))
    r = SNOMEDClient().verify_term("zzqx")
    assert (r["found"], r["source"]) == (False, "api")


def test_non_json_200_marks_api_unavailable(monkeypatch):
    serve(monkeypatch, FakeResponse(200, None))
    client = SNOMEDClient()
    assert client.verify_term("sepsis")["source"] == "fallback"
    assert client._api_available is False


def test_real_disease_outside_dictionary_is_not_found(network_down):
    assert SNOMEDClient().verify_term("ankylosing spondylitis")["found"] is False


def test_lookup_concept_falls_back_by_id(network_down):
    client = SNOMEDClient()
    assert client.lookup_concept("73211009")["source"] == "fallback"
    assert client.lookup_concept("1") == {"found": False, "conceptId": "1"}


def test_blank_search_makes_no_request(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr(sc.requests, "get", fail)
    assert SNOMEDClient().search("   ") == []


def test_server_error_is_labelled_fallback(monkeypatch):
    serve(monkeypatch, FakeResponse(503))
    assert SNOMEDClient().verify_term("sepsis")["source"] == "fallback"


def test_qualified_term_is_not_confirmed_as_generic(network_down):
    assert SNOMEDClient().verify_term("pulmonary hypertension").get("conceptId") != "38341003"


from ontology.snomed_client import SNOMEDClient as _FallbackClient


def test_fallback_matches_the_tables_own_preferred_term():
    c = _FallbackClient()
    assert c._fallback_search("malignant tumor of lung")[0]["conceptId"] == "363358000"
    assert c._fallback_search("chronic obstructive lung disease")[0]["conceptId"] == "13645005"


def test_fallback_ignores_case_order_and_possessives():
    c = _FallbackClient()
    assert c._fallback_search("alzheimer's disease")[0]["conceptId"] == "26929004"
    assert c._fallback_search("Alzheimer\u2019s Disease")[0]["conceptId"] == "26929004"
    assert c._fallback_search("diabetes mellitus type 2")[0]["conceptId"] == "44054006"


def test_fallback_does_not_confirm_qualified_terms_as_generic():
    c = _FallbackClient()
    assert c._fallback_search("post-covid-19 condition") == []
    assert c._fallback_search("chronic kidney disease stage 5") == []


def test_fallback_keeps_diabetes_types_apart():
    c = _FallbackClient()
    assert c._fallback_search("type 1 diabetes mellitus")[0]["conceptId"] == "46635009"
    assert c._fallback_search("type 2 diabetes mellitus")[0]["conceptId"] == "44054006"


def test_fallback_ignores_snomed_semantic_tags():
    c = _FallbackClient()
    assert c._fallback_search("Sepsis (disorder)")[0]["conceptId"] == "91302008"
    assert c._fallback_search("Alzheimer's disease (disorder)")[0]["conceptId"] == "26929004"


def test_fallback_still_rejects_other_parentheticals():
    c = _FallbackClient()
    assert c._fallback_search("Sepsis (neonatal)") == []


class _Reply:
    def __init__(self, status, payload):
        self.status_code = status
        self._payload = payload

    def json(self):
        return self._payload


_SEPSIS = {"items": [{"conceptId": "91302008", "pt": {"term": "Sepsis"},
                      "fsn": {"term": "Sepsis (disorder)"}, "active": True}]}


def test_reply_without_items_is_labelled_fallback(monkeypatch):
    monkeypatch.setattr("ontology.snomed_client.requests.get", lambda *a, **k: _Reply(200, {"unexpected": True}))
    c = SNOMEDClient()
    assert c.verify_term("sepsis")["source"] == "fallback"
    assert c._api_available is False


def test_api_reply_with_items_is_labelled_api(monkeypatch):
    monkeypatch.setattr("ontology.snomed_client.requests.get", lambda *a, **k: _Reply(200, _SEPSIS))
    out = SNOMEDClient().verify_term("sepsis")
    assert out["source"] == "api" and out["conceptId"] == "91302008"


def test_source_label_follows_each_call(monkeypatch):
    replies = iter([_Reply(200, _SEPSIS), _Reply(503, None)])
    monkeypatch.setattr("ontology.snomed_client.requests.get", lambda *a, **k: next(replies))
    c = SNOMEDClient()
    assert c.verify_term("sepsis")["source"] == "api"
    assert c.verify_term("pneumonia")["source"] == "fallback"
    assert c._api_available is False
