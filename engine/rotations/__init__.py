"""Optional player state machines. Each candidate rotation owns its state."""
from .buccaneer import Serpent

from .hero import Combo

RULES = {"hero": Combo, "buccaneer": Serpent}


def state_for(actions):
    rule = next((a["gate"] for a in actions if "gate" in a), None)
    return rule[0](*rule[1:]) if rule else None


def both(rate, impacts):
    """Same activation opportunities on both target branches."""
    events = tuple(impacts)
    return (rate, rate), (events, events)
