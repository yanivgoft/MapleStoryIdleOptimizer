"""Mage stack damage rules shared by FP Mage, Ice/Lightning Mage and the timed poison model (``engine/common/damage.py::mage_stack_bonus``): data, not logic."""
# (character level from which it applies, damage % per stack), highest level first: Burning Magic / Frozen Break style stack fields
# (Burning Magic: 3 % per poison stack, the Lv98 mastery raises it to 5 % - owner-confirmed 2026-12-17)
PER_STACK = ((98, 5), (66, 3))
# from this level the matching-element damage field (the class's own element %) also grows with the stacks
MATCHING_ELEMENT_LEVEL = 125
