import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ontology.snomed_client as sc
import pipeline.verifier as verifier


@pytest.fixture(autouse=True)
def reset_singletons():
    verifier._icd = None
    verifier._snomed = None
    yield
    verifier._icd = None
    verifier._snomed = None


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(sc.time, "sleep", lambda seconds: None)


@pytest.fixture
def network_down(monkeypatch):
    import requests

    def down(*args, **kwargs):
        raise requests.exceptions.ConnectionError("down")

    monkeypatch.setattr(sc.requests, "get", down)


@pytest.fixture(scope="session")
def icd():
    from ontology.icd_lookup import ICDLookup

    return ICDLookup(data_dir=str(ROOT / "data"))
