from pathlib import Path

APP = (Path(__file__).resolve().parent.parent / "app.py").read_text(encoding="utf-8")


def test_privacy_notice_present():
    assert "Do not enter patient-identifiable" in APP


def test_independence_claim_absent():
    assert "independent" not in APP
