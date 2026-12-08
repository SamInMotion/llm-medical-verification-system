import pytest

from pipeline.confidence import (
    WEIGHT_BONUS, WEIGHT_ICD, WEIGHT_LLM, WEIGHT_SNOMED, WEIGHT_SOURCE, score_entity,
)

EXACT = {"found": True, "match_type": "exact", "code": "E11.9"}
PARENT = {"found": True, "match_type": "parent", "code": "E11.9"}
OTHER = {"found": True, "match_type": "other", "code": "E11.9"}
SNOMED_OK = {"found": True, "preferred_term": "Diabetes mellitus", "conceptId": "73211009"}
MISSING = {"found": False}


def entity(mention="diabetes", confidence="high"):
    return {"text_mention": mention, "confidence": confidence}


def test_weights_sum_to_one():
    total = WEIGHT_ICD + WEIGHT_SNOMED + WEIGHT_SOURCE + WEIGHT_LLM + WEIGHT_BONUS
    assert total == pytest.approx(1.0)


def test_all_signals_agree():
    r = score_entity(entity(), EXACT, SNOMED_OK, "Patient has diabetes.")
    assert (r["score"], r["status"]) == (1.0, "Grounded")
    assert r["signal_breakdown"]["bonus"] == 0.1


def test_mention_absent_still_grounded():
    """F04: source grounding changes the score, not the status."""
    r = score_entity(entity("pneumothorax"), EXACT, SNOMED_OK, "Patient has hypertension.")
    assert (r["score"], r["status"]) == (0.7, "Grounded")
    assert "convergent_bonus" not in r["evidence"]


def test_nothing_found_without_llm_confidence():
    r = score_entity({"text_mention": "asthma"}, MISSING, MISSING, "Patient has asthma.")
    assert (r["score"], r["status"]) == (0.23, "Ungrounded")


def test_unknown_llm_label_defaults_to_low_weight():
    r = score_entity(entity("asthma", "certain"), MISSING, MISSING, "Patient has asthma.")
    assert r["signal_breakdown"]["llm"] == 0.03


def test_parent_match_is_partial_and_earns_no_bonus():
    r = score_entity(entity(), PARENT, SNOMED_OK, "Patient has diabetes.")
    assert (r["score"], r["status"]) == (0.78, "Partial")


def test_found_without_known_match_type_scores_point_eight():
    """The real ICDLookup never returns this shape; only synthetic input reaches it."""
    r = score_entity(entity(), OTHER, SNOMED_OK, "Patient has diabetes.")
    assert (r["score"], r["status"]) == (0.94, "Grounded")


def test_abbreviation_fails_source_grounding():
    r = score_entity(entity("MI"), EXACT, SNOMED_OK, "Patient had a myocardial infarction.")
    assert r["evidence"]["source_grounding"].startswith("weak match")


from pipeline.confidence import score_entity as _score_entity


def test_category_code_cannot_be_grounded():
    entity = {"text_mention": "sepsis", "confidence": "high"}
    icd = {"found": True, "match_type": "category", "code": "A41.5", "subcode_count": 6}
    snomed = {"found": True, "preferred_term": "Sepsis", "conceptId": "91302008"}
    out = _score_entity(entity, icd, snomed, "sepsis")
    assert out["status"] == "Partial"
    assert out["evidence"]["icd10"] == "category code (6 more specific codes)"


from pipeline.confidence import is_not_verifiable as _is_nv, score_not_verifiable as _score_nv


def test_only_codeless_non_diagnostic_entities_are_not_verifiable():
    assert _is_nv({"entity_type": "medication"}) is True
    assert _is_nv({"entity_type": "medication", "icd10_code": "J01"}) is False
    assert _is_nv({"entity_type": "condition"}) is False
    assert _is_nv({}) is False


def test_not_verifiable_reports_source_grounding_without_a_score():
    out = _score_nv({"text_mention": "metformin", "entity_type": "medication", "confidence": "high"},
                    "Patient takes metformin daily.")
    assert out["score"] is None and out["status"] == "Not verifiable"
    assert out["signal_breakdown"]["source"] == 0.2 and out["signal_breakdown"]["llm"] == 0.1
    assert out["evidence"]["icd10"] == "not applicable"
