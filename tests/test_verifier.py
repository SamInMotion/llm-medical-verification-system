import pytest

import pipeline.verifier as verifier


def entity(**overrides):
    base = {"text_mention": "diabetes", "entity_type": "condition", "icd10_code": "G31.9",
            "icd10_description": "Diabetes", "snomed_concept_id": "1",
            "snomed_preferred_term": "diabetes mellitus", "confidence": "high"}
    base.update(overrides)
    return base


def extract_returning(monkeypatch, payload):
    monkeypatch.setattr(verifier, "extract_entities", lambda text, api_key=None: payload)


def test_wrong_but_valid_code_is_grounded(monkeypatch, network_down):
    """F03: G31.9 exists, so a code that does not fit the mention scores 1.0."""
    extract_returning(monkeypatch, {"entities": [entity()], "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert v["icd10"]["llm_description"] == "Diabetes"
    assert v["icd10"]["verified_description"] == "Degenerative disease of nervous system, unspecified"
    assert (v["confidence"]["score"], v["confidence"]["status"]) == (1.0, "Grounded")


def test_llm_concept_id_is_ignored(monkeypatch, network_down):
    """F08: the concept ID the model gave is never checked."""
    extract_returning(monkeypatch, {"entities": [entity()], "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert v["snomed"]["concept_id"] == "1"
    assert v["snomed"]["found"] is True


def test_metadata_reports_modes(monkeypatch, network_down):
    extract_returning(monkeypatch, {"entities": [entity()], "language_detected": "en"})
    meta = verifier.verify_text("Patient has diabetes.")["metadata"]
    assert meta == {"icd10_codes_loaded": 74719, "icd10_using_fallback": False, "snomed_api_available": False}


def test_extraction_error_shape(monkeypatch):
    extract_returning(monkeypatch, {"entities": [], "error": "x"})
    result = verifier.verify_text("x")
    assert set(result) == {"verified_entities", "summary", "language"}
    assert result["summary"] == {"total": 0, "error": "x"}


def test_empty_entities_shape(monkeypatch):
    extract_returning(monkeypatch, {"entities": [], "language_detected": "en"})
    result = verifier.verify_text("x")
    assert "metadata" not in result
    assert result["summary"] == {"total": 0, "grounded": 0, "partial": 0, "ungrounded": 0}


def test_summary_counts_and_average(monkeypatch, network_down):
    payload = {"entities": [entity(), entity(text_mention="zzqx", icd10_code="", snomed_preferred_term="")],
               "language_detected": "en"}
    extract_returning(monkeypatch, payload)
    summary = verifier.verify_text("Patient has diabetes.")["summary"]
    assert summary == {"total": 2, "grounded": 1, "partial": 0, "ungrounded": 1, "avg_score": 0.55}


@pytest.mark.xfail(strict=True, reason="F12: non-string ICD code raises AttributeError")
def test_non_string_icd_code_does_not_raise(monkeypatch, network_down):
    extract_returning(monkeypatch, {"entities": [entity(icd10_code=123)], "language_detected": "en"})
    verifier.verify_text("x")
