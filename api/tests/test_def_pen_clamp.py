"""Defense Penetration used to be accepted up to 100; the cap is 99.9.  Saved profiles / clients that still send 100 are clamped (with a message), not rejected."""
import pytest
from fastapi.testclient import TestClient

from api import validation
from api.main import create_app
from api.settings import Settings


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app(Settings(rate_limit_per_minute=0)))


def test_100_is_clamped_to_the_cap_with_a_message(client):
    r = client.post("/api/classes/hero/compute", json={"def_pen": 100})
    assert r.status_code == 200
    notes = r.json()["input_notes"]
    assert [n["field"] for n in notes] == ["def_pen"]
    assert "99.9" in notes[0]["message"] and "100" in notes[0]["message"]
    capped = client.post("/api/classes/hero/compute", json={"def_pen": 99.9}).json()
    assert r.json()["total_dps"] == capped["total_dps"]               # exactly the capped character
    assert "input_notes" not in capped                                 # nothing was changed, nothing is said


@pytest.mark.parametrize("value", [99.95, 99.999, 100, 100.0])
def test_everything_in_the_gap_up_to_100_is_clamped(client, value):
    r = client.post("/api/classes/hero/compute", json={"def_pen": value})
    assert r.status_code == 200 and r.json()["input_notes"][0]["field"] == "def_pen"


@pytest.mark.parametrize("value", [100.01, 150, -0.1, "100"])
def test_beyond_the_legacy_limit_is_still_rejected(client, value):
    r = client.post("/api/classes/hero/compute", json={"def_pen": value})
    assert r.status_code == 422
    assert {e["field"] for e in r.json()["errors"]} == {"def_pen"}


def test_clamp_applies_to_every_route_that_validates_inputs(client):
    """Sensitivity / cubes / equipment-compare share ``validate_inputs``: they receive the clamped value, never an error."""
    from api.registry import discover
    entry = discover()["hero"]
    clean, errors = validation.validate_inputs(entry.schema, entry.defaults, {"def_pen": 100})
    assert not errors and clean["def_pen"] == 99.9
    assert clean.notes and clean.notes[0]["field"] == "def_pen"
    clean, errors = validation.validate_inputs(entry.schema, entry.defaults, {"def_pen": 40})
    assert not errors and clean["def_pen"] == 40 and not clean.notes


def test_every_class_clamps(client):
    from api.registry import discover
    for cid, entry in discover().items():
        clean, errors = validation.validate_inputs(entry.schema, entry.defaults, {"def_pen": 100})
        assert not errors and clean["def_pen"] == 99.9, cid
