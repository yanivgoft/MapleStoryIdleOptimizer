"""Signed pool hints: how ANOTHER server instance can skip the expensive part of a character's build (2026-12-21, KNOWN_GAPS "Shared character pool" - cross-instance).

Cloud Run runs up to two instances with in-memory caches, and consecutive requests of one user may hit different ones (session affinity is a best-effort cookie and does not work for
a cross-origin web app: see KNOWN_GAPS).  So the CLIENT carries the pool's reusable result: after a character's stat rows exist the server answers with a ``pool`` hint (the rates
context the Equipment compare / Artifact potentials / Cube prices price with, and the baseline plan = the potion moment and the phase placement the searches found), the web keeps
the last hint of the current character and sends it back as the ``pool_hint`` body key of the cube / equipment / potentials requests.  An instance that does not have the character
verifies the hint and seeds its own pool from it instead of rebuilding (13 - 20 s on FP Mage for the stat rows, 2 - 5 s more for the baseline searches).

NEVER trust client numbers: the hint is an HMAC-SHA256 (``MSI_POOL_SECRET``) over its whole content, bound to the class, the cleaned inputs of the character the SERVER computed
(``CharacterPool.character_key``), the Max MP % total and the code revision (``K_REVISION`` on Cloud Run).  A forged / edited / foreign hint fails the check and is ignored (the request
just builds as if there were none).  Without ``MSI_POOL_SECRET`` the secret is random per process: hints then verify on the instance that issued them only (harmless: that instance has
the pool anyway) - set the variable for the hint to work across instances (``deploy/deploy_api.sh`` generates one per deployment).
"""
import hashlib
import hmac
import json
import math
import os
import secrets

HINT_VERSION = 1
PLAN_KIND = "plan"


def _canonical(body):
    return json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _finite(x):
    if isinstance(x, float):
        return math.isfinite(x)
    if isinstance(x, dict):
        return all(_finite(v) for v in x.values())
    if isinstance(x, (list, tuple)):
        return all(_finite(v) for v in x)
    return True


def tuplify(x):
    """JSON lists back to the tuples the engine's ``timeline_hold`` is made of (recursively)."""
    return tuple(tuplify(v) for v in x) if isinstance(x, (list, tuple)) else x


class HintSigner:
    def __init__(self, secret=None, revision=None):
        self.shared = bool(secret)                       # a configured secret verifies on every instance that has it; a random one on this process only
        self._secret = secret.encode() if secret else secrets.token_bytes(32)
        self.revision = revision if revision is not None else os.environ.get("K_REVISION", "local")

    def _mac(self, body):
        return hmac.new(self._secret, _canonical(body), hashlib.sha256).hexdigest()

    def issue(self, class_id, character, mp, ctx, plan):
        """The signed hint of one character, or None when its content cannot be signed (a non-finite number)."""
        body = {"v": HINT_VERSION, "cls": class_id, "k": character, "mp": float(mp or 0.0), "rev": self.revision, "ctx": ctx, "plan": plan}
        if not _finite(body):
            return None
        return dict(body, sig=self._mac(body))

    def issue_plan(self, class_id, content, state):
        """The signed PLAN hint of a compute (2026-12-24): the plan STATE of the plan the compute displays (``engine.common.warm.make_state``: the hold, the potion, its gain, its macro signature, the character's
        structure id and numbers), bound to the class, the content type, the state's structure id and the code revision.  The web sends it back with the next compute of the same profile and content (the warm start of the
        placement search) and with the other tabs (they price the plan of the displayed compute).  None when the state cannot be signed."""
        body = {"v": HINT_VERSION, "kind": PLAN_KIND, "cls": class_id, "content": content, "structure": state.get("structure"), "rev": self.revision, "state": state}
        if not _finite(body):
            return None
        return dict(body, sig=self._mac(body))

    def verify_plan(self, hint, class_id, content):
        """The state of a plan hint this deployment issued for this class and content type, else None (unsigned, forged, edited, another class / content / revision, a pool hint): the request then runs as if
        it had none."""
        if not isinstance(hint, dict) or not isinstance(hint.get("sig"), str):
            return None
        body = {k: v for k, v in hint.items() if k != "sig"}
        if set(body) != {"v", "kind", "cls", "content", "structure", "rev", "state"}:
            return None
        try:
            expected = self._mac(body)
        except (TypeError, ValueError):
            return None
        if not hmac.compare_digest(expected, hint["sig"]):
            return None
        state = body["state"]
        if (body["v"] != HINT_VERSION or body["kind"] != PLAN_KIND or body["cls"] != class_id or body["content"] != content or body["rev"] != self.revision
                or not isinstance(state, dict) or state.get("structure") != body["structure"]):
            return None
        return state

    def verify(self, hint, class_id, character, mp):
        """``(ctx, plan)`` of a hint that this deployment issued for exactly this class / character / Max MP % total, else None."""
        if not isinstance(hint, dict) or not isinstance(hint.get("sig"), str):
            return None
        body = {k: v for k, v in hint.items() if k != "sig"}
        if set(body) != {"v", "cls", "k", "mp", "rev", "ctx", "plan"}:
            return None
        try:
            expected = self._mac(body)
        except (TypeError, ValueError):
            return None
        if not hmac.compare_digest(expected, hint["sig"]):
            return None
        if body["v"] != HINT_VERSION or body["cls"] != class_id or body["k"] != character or body["mp"] != float(mp or 0.0) or body["rev"] != self.revision:
            return None
        return body["ctx"], body["plan"]
