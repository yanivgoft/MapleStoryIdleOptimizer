# Open questions for Codex (to answer later)

## Corsair Brain Scrambler: one proc roll per cast or one per damage line?  - ANSWERED 2026-12-19 (Codex handoff: one eligible OnAttack opportunity per target, the two lines share one operation): our rule stands, nothing to change.

Brain Scrambler has two damage lines inside one OnAttack operation.  Our rule (owner, 2026-11-04: "proc chances roll once per ATTACK per ENEMY HIT, never per damage
line") gives ONE roll per cast for Majestic Presence; both the Average and the Timeline model now do that (`engine/classes/corsair.py`, `rolls = 1 if k == "BRAIN_SCRAMBLER"`).
Before 2026-12-16 the Average model counted two rolls (`t["hits"]`) while the timed model counted one (its cast table has a single animation event for it).

Question: does the game table (or any measurement you hold) show Brain Scrambler's two lines as two attack events that each roll Majestic Presence's 25 % / 0.5 s ICD?
Effect if it is two: Majestic Presence's Final Damage uptime rises slightly (the whole change we measured between the two readings is <= 0.09 % of Corsair DPS).

## Settled meanwhile (owner decision 2026-12-16)

Nautilus Strike - Final Attack counts EVERY animation event of a cast as an attack (Swift Fire 3, Rapid Fire 7), in both modes - Codex's reading, adopted.
