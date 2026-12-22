"""pytest only: re-apply each test module's ``FACTOR_MODE`` (see ``factor_mode.py``) around its tests, so workbook-golden modules (legacy 300-clamp) and engine-native / factor
modules (extended) can share one pytest session.  Plain ``python3 tests/golden/<script>.py`` runs need nothing: the modules pin the mode at import."""
import pytest

from engine.common import factors, placement


@pytest.fixture(autouse=True)
def _factor_mode(request):
    mode = getattr(request.module, "FACTOR_MODE", None)
    if mode is None:
        yield
        return
    prev = factors.set_legacy_clamp(mode == "legacy")
    try:
        yield
    finally:
        factors.set_legacy_clamp(prev)


@pytest.fixture(autouse=True)
def _placement_variant(request):
    """Same for a module that pins a placement search variant (``factor_mode.pin_variant``): the production variant otherwise."""
    name = getattr(request.module, "PLACEMENT_VARIANT", None) or placement.DEFAULT_VARIANT
    with placement.variant(name):
        yield
