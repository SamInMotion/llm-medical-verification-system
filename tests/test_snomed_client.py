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


@pytest.mark.xfail(strict=True, reason="F07: non-200 reply leaves fallback labelled api")
def test_server_error_is_labelled_fallback(monkeypatch):
    serve(monkeypatch, FakeResponse(503))
    assert SNOMEDClient().verify_term("sepsis")["source"] == "fallback"


@pytest.mark.xfail(strict=True, reason="F05: substring fallback confirms qualified terms")
def test_qualified_term_is_not_confirmed_as_generic(network_down):
    assert SNOMEDClient().verify_term("pulmonary hypertension").get("conceptId") != "38341003"
