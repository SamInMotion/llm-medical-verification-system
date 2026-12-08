import pathlib

import pytest

from ontology.icd_lookup import FALLBACK_CODES, ICDLookup

DATA_DIR = pathlib.Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def full():
    return ICDLookup(data_dir=str(DATA_DIR))


def test_full_file_loads(full):
    assert full.code_count() == 74719
    assert not full.is_fallback()


@pytest.mark.parametrize("raw", ["E11.9", "e11.9", " E11.9 "])
def test_exact_match_normalises_input(full, raw):
    r = full.lookup(raw)
    assert (r["found"], r["match_type"], r["code"]) == (True, "exact", "E11.9")


def test_category_code_is_reported_as_category(full):
    assert full.lookup("E11")["match_type"] == "category"


@pytest.mark.parametrize(
    "raw,parent",
    [("E11.99", "E11.9"), ("E11.999", "E11.9"), ("E11.9X", "E11.9"), ("I10.999", "I10"), ("Q99.99", "Q99.9")],
)
def test_invented_suffix_matches_parent(full, raw, parent):
    r = full.lookup(raw)
    assert (r["match_type"], r["code"], r["original_code"]) == ("parent", parent, raw)


def test_unknown_code_is_not_found(full):
    assert full.lookup("Z99.999")["found"] is False


def test_empty_code(full):
    assert full.lookup("") == {"found": False, "code": ""}


def test_fallback_when_no_data_file(tmp_path):
    icd = ICDLookup(data_dir=str(tmp_path))
    assert icd.is_fallback()
    assert icd.code_count() == len(FALLBACK_CODES) == 20
    assert icd.lookup("E11.9")["found"]


def test_non_string_code_returns_not_found(full):
    assert full.lookup(123)["found"] is False


from ontology.icd_lookup import ICDLookup as _Lookup


def _small_lookup():
    lk = _Lookup.__new__(_Lookup)
    lk.codes = {"B96.20": "Unspecified E. coli", "B96.21": "STEC O157", "I10": "Essential (primary) hypertension"}
    return lk


def test_category_code_is_recognised_with_subcode_count():
    out = _small_lookup().lookup("B96.2")
    assert out["found"] is True and out["match_type"] == "category" and out["subcode_count"] == 2


def test_billable_code_is_still_an_exact_match():
    assert _small_lookup().lookup("B96.20")["match_type"] == "exact"


def test_code_that_is_neither_billable_nor_a_category_is_not_found():
    assert _small_lookup().lookup("Z49.1")["found"] is False


def test_two_character_prefix_is_not_a_category():
    assert _small_lookup().lookup("B9")["found"] is False
