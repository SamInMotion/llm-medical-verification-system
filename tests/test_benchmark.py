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
    assert len(cases) == 20
    assert Counter(c["category"] for c in cases) == {
        "standard": 7, "norwegian": 4, "hallucination_trap": 3, "wrong_code": 2, "rare": 2, "ambiguous": 2}


def test_gold_icd_codes_exist_exactly(icd):
    codes = [e.get("icd10_code") or e.get("correct_icd10") for c in load() for e in c["expected_entities"]]
    codes = [c for c in codes if c]
    assert len(codes) == 16
    assert all(icd.lookup(c).get("match_type") == "exact" for c in codes)


def test_expected_code_read_from_correct_icd10(monkeypatch):
    case = {"id": "t", "category": "wrong_code", "text": "x",
            "expected_entities": [{"text_mention": "x", "correct_icd10": "E11.9"}]}
    v = {"icd10": {"code": "E11.9"}, "confidence": {"status": "Grounded"}}
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: fake_result([v]))
    out = bm.evaluate_case(case, "k")
    assert (out["icd_matches"], out["icd_mismatches"], out["entities_grounded"]) == (1, 0, 1)


@pytest.mark.xfail(strict=True, reason="F22: no Norwegian special characters in the test set")
def test_norwegian_cases_use_special_characters():
    text = " ".join(c["text"] for c in load() if c["category"] == "norwegian")
    assert any(ch in text for ch in "æøåÆØÅ")


@pytest.mark.xfail(strict=True, reason="F02: extraction errors are swallowed")
def test_trap_does_not_pass_when_extraction_failed(monkeypatch):
    case = {"id": "t", "category": "hallucination_trap", "text": "x", "expected_entities": []}
    monkeypatch.setattr(bm, "verify_text", lambda text, api_key=None: fake_result(error="API down"))
    assert bm.evaluate_case(case, "k").get("hallucination_test") is not True
