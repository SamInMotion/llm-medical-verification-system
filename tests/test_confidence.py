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


def test_mention_absent_is_capped_at_partial():
    """F04 (fixed): an entity that is not in the source text cannot be Grounded."""
    r = score_entity(entity("pneumothorax"), EXACT, SNOMED_OK, "Patient has hypertension.")
    assert (r["score"], r["status"]) == (0.7, "Partial")
    assert r["evidence"]["status_note"] == "capped at Partial: entity not found in the source text"
    assert "convergent_bonus" not in r["evidence"]


def test_mention_present_keeps_grounded():
    r = score_entity(entity("hypertension"), EXACT, SNOMED_OK, "Patient has hypertension.")
    assert r["status"] == "Grounded" and "status_note" not in r["evidence"]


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


from pipeline.confidence import description_consistency as _dc, score_entity as _se


def _icd(code, description):
    return {"found": True, "match_type": "exact", "code": code, "description": description}


def test_wrong_disease_code_is_inconsistent():
    entity = {"text_mention": "essential hypertension", "icd10_code": "G30.9",
              "icd10_description": "Essential (primary) hypertension, unspecified", "confidence": "high"}
    assert _dc(entity, _icd("G30.9", "Alzheimer's disease, unspecified")) == {
        "consistent": False, "unexplained": ["alzheimer", "disease"]}


def test_digit_conflict_is_inconsistent():
    entity = {"text_mention": "Type 2 diabetes mellitus", "icd10_description": "Diabetes mellitus without complications"}
    assert _dc(entity, _icd("E10.9", "Type 1 diabetes mellitus without complications")) == {
        "consistent": False, "unexplained": ["1"]}


def test_paraphrase_is_consistent():
    entity = {"text_mention": "sepsis", "icd10_description": "Sepsis, unspecified"}
    assert _dc(entity, _icd("A41.9", "Sepsis, unspecified organism")) == {"consistent": True, "unexplained": []}


def test_norwegian_mention_with_english_description_is_consistent():
    entity = {"text_mention": "hypertensjon", "icd10_description": "Essential (primary) hypertension"}
    assert _dc(entity, _icd("I10", "Essential (primary) hypertension"))["consistent"] is True


def test_missing_or_non_string_description_is_not_evaluated():
    assert _dc({"text_mention": "hypertensjon"}, _icd("I10", "Essential (primary) hypertension")) is None
    assert _dc({"text_mention": 5, "icd10_description": 7}, _icd("I10", "Essential (primary) hypertension")) is None
    assert _dc({"icd10_description": "x"}, {"found": True, "match_type": "exact"}) is None


def test_inconsistent_exact_match_gets_no_icd_credit():
    entity = {"text_mention": "essential hypertension", "icd10_code": "G30.9", "confidence": "high",
              "icd10_description": "Essential (primary) hypertension, unspecified"}
    snomed = {"found": True, "preferred_term": "Essential hypertension", "conceptId": "59621000"}
    out = _se(entity, _icd("G30.9", "Alzheimer's disease, unspecified"), snomed, "Patient has essential hypertension.")
    assert out["signal_breakdown"]["icd10"] == 0.0
    assert out["status"] != "Grounded"
    assert "disagrees" in out["evidence"]["icd10"]
    assert out["evidence"]["description_check"].startswith("mismatch")


def test_consistent_exact_match_keeps_full_icd_credit():
    entity = {"text_mention": "sepsis", "icd10_description": "Sepsis, unspecified", "confidence": "high"}
    out = _se(entity, _icd("A41.9", "Sepsis, unspecified organism"), {"found": False}, "Patient has sepsis.")
    assert out["signal_breakdown"]["icd10"] == 0.3
    assert "description_check" not in out["evidence"]


from pipeline.confidence import is_code_echo as _is_echo


def test_code_string_mentions_are_code_echoes():
    for mention in ("G30.9", "g30.9", " E11.9 ", "R53", "A41.5", "E83.110", "Z00.0"):
        assert _is_echo({"text_mention": mention}) is True
    for mention in ("sepsis", "COVID-19", "PHQ-9", "CT scan", "Type 2 diabetes", "A1C", "", None, 5):
        assert _is_echo({"text_mention": mention}) is False


def test_concept_id_that_differs_from_matched_concept_caps_snomed_credit():
    entity = {"text_mention": "type 2 diabetes mellitus", "snomed_concept_id": "234860001", "confidence": "high"}
    snomed = {"found": True, "preferred_term": "Type 2 diabetes mellitus", "conceptId": "44054006"}
    out = _se(entity, {"found": False}, snomed, "Patient has type 2 diabetes mellitus.")
    assert out["signal_breakdown"]["snomed"] == 0.18
    assert out["evidence"]["concept_id_check"] == "model gave 234860001, matched concept is 44054006"


def test_matching_or_missing_concept_id_keeps_full_snomed_credit():
    snomed = {"found": True, "preferred_term": "Type 2 diabetes mellitus", "conceptId": "44054006"}
    for claimed in ("44054006", " 44054006 ", 44054006, "", None, ["x"]):
        entity = {"text_mention": "type 2 diabetes mellitus", "snomed_concept_id": claimed, "confidence": "high"}
        out = _se(entity, {"found": False}, snomed, "type 2 diabetes mellitus")
        assert out["signal_breakdown"]["snomed"] == 0.3
        assert "concept_id_check" not in out["evidence"]
