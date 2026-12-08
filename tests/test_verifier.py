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


def test_wrong_but_valid_code_gets_no_icd_credit(monkeypatch, network_down):
    """F03 (fixed): G31.9 exists but its official description contradicts the model's own
    description, so it earns no ICD credit. SNOMED fallback and source grounding still
    count, which leaves the entity Partial."""
    extract_returning(monkeypatch, {"entities": [entity(snomed_concept_id="73211009")], "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert v["icd10"]["llm_description"] == "Diabetes"
    assert v["icd10"]["verified_description"] == "Degenerative disease of nervous system, unspecified"
    assert (v["confidence"]["score"], v["confidence"]["status"]) == (0.6, "Partial")
    assert "disagrees" in v["confidence"]["evidence"]["icd10"]


def test_correct_code_with_consistent_description_is_grounded(monkeypatch, network_down):
    extract_returning(monkeypatch, {"entities": [entity(
        icd10_code="E11.9", icd10_description="Type 2 diabetes mellitus without complications",
        snomed_concept_id="44054006", snomed_preferred_term="type 2 diabetes mellitus")],
        "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert (v["confidence"]["score"], v["confidence"]["status"]) == (1.0, "Grounded")


def test_llm_concept_id_is_compared_to_the_matched_concept(monkeypatch, network_down):
    """F08 (fixed): the model's ID is reported next to the verified ID and costs SNOMED credit."""
    extract_returning(monkeypatch, {"entities": [entity()], "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert v["snomed"]["concept_id"] == "1"
    assert v["snomed"]["verified_concept_id"] == "73211009"
    assert v["snomed"]["found"] is True
    assert v["confidence"]["signal_breakdown"]["snomed"] == 0.18
    assert v["confidence"]["evidence"]["concept_id_check"] == "model gave 1, matched concept is 73211009"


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
    payload = {"entities": [entity(snomed_concept_id="73211009"), entity(text_mention="zzqx", icd10_code="", snomed_preferred_term="")],
               "language_detected": "en"}
    extract_returning(monkeypatch, payload)
    summary = verifier.verify_text("Patient has diabetes.")["summary"]
    # entity() carries the F03 wrong code (G31.9 for "diabetes"), which no longer earns ICD credit.
    assert summary == {"total": 2, "grounded": 0, "partial": 1, "ungrounded": 1, "not_verifiable": 0, "avg_score": 0.35}


def test_non_string_icd_code_does_not_raise(monkeypatch, network_down):
    extract_returning(monkeypatch, {"entities": [entity(icd10_code=123)], "language_detected": "en"})
    verifier.verify_text("x")


class _StubICD:
    def lookup(self, code):
        return {"found": False, "code": code}

    def code_count(self):
        return 0

    def is_fallback(self):
        return False


class _StubSNOMED:
    def verify_term(self, term):
        return {"found": False}

    def is_api_available(self):
        return False


def _verify_with(monkeypatch, entities, text="Patient had a CT scan."):
    import pipeline.verifier as _v
    monkeypatch.setattr(_v, "_icd", _StubICD())
    monkeypatch.setattr(_v, "_snomed", _StubSNOMED())
    monkeypatch.setattr(_v, "extract_entities", lambda t, api_key=None: {"entities": entities, "language_detected": "en"})
    return _v.verify_text(text)


def test_procedure_without_code_is_not_verifiable(monkeypatch):
    out = _verify_with(monkeypatch, [{"text_mention": "CT scan", "entity_type": "procedure", "confidence": "high"}])
    conf = out["verified_entities"][0]["confidence"]
    assert conf["status"] == "Not verifiable" and conf["score"] is None
    assert out["summary"]["not_verifiable"] == 1 and out["summary"]["ungrounded"] == 0
    assert out["summary"]["avg_score"] == 0


def test_procedure_with_a_code_is_still_verified(monkeypatch):
    out = _verify_with(monkeypatch, [{"text_mention": "CT scan", "entity_type": "procedure",
                                      "icd10_code": "Z99.9", "confidence": "high"}])
    assert out["verified_entities"][0]["confidence"]["status"] == "Ungrounded"


def test_condition_without_code_stays_ungrounded(monkeypatch):
    out = _verify_with(monkeypatch, [{"text_mention": "floxitremia", "entity_type": "condition",
                                      "confidence": "low"}], text="floxitremia noted")
    assert out["verified_entities"][0]["confidence"]["status"] == "Ungrounded"
    assert out["summary"]["ungrounded"] == 1


def test_code_echo_mention_is_not_verifiable(monkeypatch):
    out = _verify_with(monkeypatch, [{"text_mention": "G30.9", "entity_type": "condition", "icd10_code": "G30.9",
                                      "icd10_description": "Alzheimer's disease, unspecified", "confidence": "high"}],
                       text="Coded as G30.9 in the record.")
    conf = out["verified_entities"][0]["confidence"]
    assert conf["status"] == "Not verifiable" and conf["score"] is None
    assert "ICD-10 code string" in conf["evidence"]["note"]


def test_verified_concept_id_is_reported(monkeypatch, network_down):
    extract_returning(monkeypatch, {"entities": [entity(snomed_concept_id="44054006",
                                                        snomed_preferred_term="type 2 diabetes mellitus")],
                                    "language_detected": "en"})
    v = verifier.verify_text("Patient has diabetes.")["verified_entities"][0]
    assert v["snomed"]["verified_concept_id"] == "44054006"


def test_not_verifiable_entity_has_empty_verified_concept_id(monkeypatch):
    out = _verify_with(monkeypatch, [{"text_mention": "CT scan", "entity_type": "procedure", "confidence": "high"}])
    assert out["verified_entities"][0]["snomed"]["verified_concept_id"] == ""
