# Projectile impacts, persistent effects and passive triggers

Read [Combat timing evidence](../../engine/COMBAT_EVIDENCE.md) before changing a delay. It distinguishes projectile movement, queued damage, target lifetime and cancellation. A recorded gap between button press and damage can include several clocks.

## Trace an event

- Start with the action event in [timeline.py](../../engine/common/timeline.py). Record speed changes and the release time separately. Check whether a synchronized queue uses skill speed before adding a fixed delay.
- Look up the damage row and skill ID together in [impact.py](../../engine/common/impact.py). For Flame Haze 54040 the burst follows projectile 54041 firing 54042 after 1,900 ms. The moving burn depends on contact. Applying the burst delay to both changes the burn count.
- Follow the result into [event_damage.py](../../engine/common/event_damage.py). Check the target and encounter end at landing. For a split hit, confirm which part is delayed. Avoid assuming that animation release cancels an already launched projectile.
- Inspect [passive.py](../../engine/common/passive.py) for eligible attacks and expected activations. Distinguish an operation that rolls once from several damage lines displayed together. Check the cooldown against qualifying events, including simultaneous events.

## FP Mage persistent damage

[persistent.py](../../engine/common/persistent.py) builds periodic, wall, fire and Ignite events. [poison.py](../../engine/common/poison.py) tracks target-local probabilities. When investigating a large total, log the originating cast, contact time, target, stack distribution and tick time. Check the normal-to-boss transition for stale stacks.

Use [poison tests](../../tests/golden/test_fp_poison.py) and [timeline tests](../../tests/golden/test_timeline.py). Add cases immediately before and after the last permitted impact. Where travel distance or cancellation remains unknown, keep the estimate explicit and record what a frame-by-frame comparison would need to resolve.
