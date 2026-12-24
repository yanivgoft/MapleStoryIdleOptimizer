"""Canonical memo keys of the baseline search (``placement.choose_hold``; until 2026-12-24 also the potion search), 2026-12-21 ("Shared character pool").

The search is memoised per (model builder, inputs).  The old key was the builder's qualified name plus the JSON of EVERY input, which made two requests for the SAME character miss
each other's memo although their searches are identical:

* the API tabs add keys that only ``engine.sensitivity`` / ``engine.cubes`` read and no class model ever does (``NON_MODEL_KEYS``: the artifact stars / potential lines of the Artifacts
  tab, the companion levels of the Companions tab, the Cubes tab's Max MP % lines ``mp_pct_potentials``): a Stat values call (``artifact_stars``), a Cubes call (``mp_pct_potentials`` = 0.0),
  an Equipment compare (neither) were three different keys and each ran its own ~2 - 5 s FP Mage search;
* ``compute`` builds ``_Model`` (``type(self)`` in ``ModelBase``), the Sensitivity blocks call the class's ``model()`` function: the same model under two names (``builder_id``).

Dropping them from the KEY (never from the inputs the builds see) cannot change a result: the search is a deterministic function of what the model reads, and a source scan in
``tests/golden/test_pool_memo.py`` fails when a class module or the common model code starts to read one of the keys.
"""
import json

# inputs that only the Sensitivity / Cubes layers read (never a class model): see the module docstring
NON_MODEL_KEYS = frozenset(("artifact_stars", "artifact_lines", "artifact_potential_gain", "companion_levels", "companion_potential_lines_pct", "mp_pct_potentials"))


def builder_id(build):
    """Identity of a model builder for a memo key: the class module's ``model`` function and its ``_Model`` class are one builder."""
    mod = getattr(build, "__module__", "") or ""
    name = getattr(build, "__qualname__", None) or repr(build)
    if mod.startswith("engine.classes.") and name in ("model", "_Model"):
        name = "model"
    return mod, name


def inputs_json(inputs):
    """The inputs as the memo keys read them: ``NON_MODEL_KEYS`` left out, the rest sorted JSON."""
    return json.dumps({k: v for k, v in inputs.items() if k not in NON_MODEL_KEYS}, sort_keys=True, default=str)
