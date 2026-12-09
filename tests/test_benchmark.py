import json
import pathlib
from collections import Counter

import pytest

import evaluation.benchmark as bm

CASES = pathlib.Path(__file__).resolve().parents[1] / "evaluation" / "test_cases.json"


def load():
    return json.loads(CASES.read_text(encoding="utf-8"))


def fake_result(entities=(), error=None):
    summary = {"total": 0, "error": error} if error else {"total": len(entities)}
    return {"verified_entities": list(entities), "summary": summary, "language": "unknown"}


def test_case_inventory():
    cases = load()
    assert len(cases) == 22
    assert Counter(c["category"] for c in cases) == {
        "standard": 7, "norwegian": 6, "hallucination_trap": 3, "wrong_code": 2, "rare": 2, "ambiguous": 2}


def test_gold_icd_codes_exist_exactly(icd):
    codes = [e.get("icd10_code") or e.get("correct_icd10") for c in load() for e in c["expected_entities"]]
    codes = [c for c in codes if c]
    assert len(codes) == 20
    assert all(icd.lookup(c).get("match_type") == "exact" for c in codes)


def test_expected_code_read_from_correct_icd10(monkeypatch):
    case = {"id": "t", "category": "wrong_code", "text": "x",
            "expected_entities": [{"text_mention": "x", "correct_icd10": "E11.9"}]}
    v = {"icd10": {"code": "E11.9"}, "confidence": {"status": "Grounded"}}
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: fake_result([v]))
    out = bm.evaluate_case(case, "k")
    assert (out["icd_matches"], out["icd_mismatches"], out["entities_grounded"]) == (1, 0, 1)


def test_norwegian_cases_use_special_characters():
    text = " ".join(c["text"] for c in load() if c["category"] == "norwegian")
    assert any(ch in text for ch in "æøåÆØÅ")


def test_trap_does_not_pass_when_extraction_failed(monkeypatch):
    case = {"id": "t", "category": "hallucination_trap", "text": "x", "expected_entities": []}
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: fake_result(error="API down"))
    assert bm.evaluate_case(case, "k").get("hallucination_test") is not True


def _b1_case(category="standard", expected=None):
    return {"id": "t", "category": category, "text": "x", "expected_entities": expected or []}


def test_null_icd_code_does_not_crash(monkeypatch):
    fake = {"verified_entities": [{"icd10": {"code": None}, "confidence": {"status": "Ungrounded"}}]}
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: fake)
    out = bm.evaluate_case(_b1_case(expected=[{"icd10_code": "E11.9"}]), "k")
    assert out["icd_matches"] == 0 and out["icd_mismatches"] == 1


def test_extraction_error_is_recorded_and_trap_fails(monkeypatch):
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: {"verified_entities": [], "summary": {"total": 0, "error": "boom"}})
    out = bm.evaluate_case(_b1_case(category="hallucination_trap"), "k")
    assert out["error"] == "boom"
    assert out["hallucination_test"] is False


def test_new_norwegian_cases_have_special_characters_and_matching_mentions():
    cases = {c["id"]: c for c in load()}
    for cid in ("tc21", "tc22"):
        case = cases[cid]
        assert case["category"] == "norwegian"
        assert any(ch in case["text"] for ch in "\u00e6\u00f8\u00e5")
        for e in case["expected_entities"]:
            assert e["text_mention"].lower() in case["text"].lower()
    assert set("\u00e6\u00f8\u00e5") <= set(" ".join(c["text"] for c in cases.values()).lower())


def _trap_result(*statuses):
    return {"verified_entities": [{"icd10": {"code": None}, "confidence": {"status": s}} for s in statuses],
            "summary": {"total": len(statuses)}}


def test_trap_passes_when_entities_are_extracted_but_none_credited(monkeypatch):
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: _trap_result("Ungrounded", "Not verifiable"))
    out = bm.evaluate_case(_b1_case(category="hallucination_trap"), "k")
    assert out["hallucination_test"] is True
    assert out["hallucination_no_entities"] is False


def test_trap_fails_when_an_invented_entity_is_credited(monkeypatch):
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: _trap_result("Ungrounded", "Partial"))
    out = bm.evaluate_case(_b1_case(category="hallucination_trap"), "k")
    assert out["hallucination_test"] is False


def test_trap_with_no_entities_passes_both_readings(monkeypatch):
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: _trap_result())
    out = bm.evaluate_case(_b1_case(category="hallucination_trap"), "k")
    assert out["hallucination_test"] is True and out["hallucination_no_entities"] is True
