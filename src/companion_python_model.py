"""Plain-Python port of the companion model (src/companion_model.py), used by the verify scripts as the INDEPENDENT check of the
spreadsheet formulas: it loops over the kit rows with ordinary conditionals instead of SUMPRODUCT masks and counts every cast of an
overlapping summon one by one.  It takes NUMERIC host values (the verify script's own port of the player's pipeline) and returns the
same quantities as the Companion sheet.

Cast timing (user's in-game measurement, 2026-11-18; constants START_DELAY / CAST_TIME / FIRST_SLOT live in companion_kits.py, the rule in
companion_kits.schedule()): a cooldown action skill is cast at s + t0 + n * (cd + CAST_TIME), n = 0, 1, ..., so a window W holds
`int((W - 1e-9 - t0) // per) + 1` casts of it (0 when W <= t0).  Here the schedule is recomputed from the ACTIVE rows (level + content), the sheet
reads the static `per` / `t0` columns of CompanionKits; stat rows, DoT windows, procs boosted by a skill, echo rows keyed to a cast, stun windows and
the Chapter Breakthrough extension all use the same cast times.  Summoning effects (cd = NEVER) happen at the summon; passives with their own timer
keep period = cd and t0 = 0.
"""
import math

import companion_kits as ck

# Lookup keys and base schedules depend only on the game data. Each run
# still owns its rows because active skills change per and t0 below.
_KITS = {}
for _row in ck.rows_with_keys():
    _KITS.setdefault(_row["comp"], []).append(_row)

# Keep an independent source snapshot. Tests and data overrides can edit
# rows in place, which can also change derived timing and lookup keys.
_KIT_SOURCE = {}
for _row in ck.ROWS:
    _KIT_SOURCE.setdefault(_row["comp"], []).append(_row.copy())


def _kit_rows(choice):
    current = [r for r in ck.ROWS if r["comp"] == choice]
    if current == _KIT_SOURCE.get(choice, []):
        return _KITS.get(choice, ())
    return [r for r in ck.rows_with_keys() if r["comp"] == choice]


NEVER = ck.NEVER
LEVEL_MULT = [60, 64, 68, 72, 75, 78, 81, 84, 87, 90]
SUMMON_COOLDOWN = 90.0
EARLIEST_SUMMON = 7.0


def _min(a, b):
    return a if a < b else b


def _aps_after(aps, delta_pct):
    return 1 + min(150.0, 150.0 * (1 - (1 - (aps - 1) * 100 / 150) * (1 - delta_pct / 150))) / 100


def _ramp_avg_factor(duration, max_stacks, interval, per_pct):
    """Average over ``duration`` s of the compounded factor (1 + p/100)^n of a buff gaining one stack worth ``p`` % every ``interval`` s from t = 0 up to ``max_stacks``
    (same as engine.common.fight.ramp_avg_gain_pct, as a factor)."""
    if duration <= 0:
        return 1.0
    f = 1 + per_pct / 100
    n = min(int(duration // interval), max_stacks)
    return (interval * sum(f ** k for k in range(n)) + (duration - n * interval) * f ** n) / duration


def _watch_factor(at, maximum, interval, per_pct):
    """Shiny Watch 9052502 stacks on the supporter's own timer."""
    return (1 + per_pct / 100) ** min(maximum, int((at + 1e-9) // interval))


def run(host, choice, lvl, inc, grid_inc=None, *, pin=None):
    """host: numeric dict (see HOST_KEYS in companion_model.py; functions avgbuff_snap(charm, extra) and hex_snap(stacks) are
    Python callables).  Returns {'comp_boss_dps', 'comp_norm_dps', 'comp_blend_dps', 'best', ...}."""
    h = host
    kit = _kit_rows(choice)
    rows = [r.copy() for r in kit if r["unlock"] <= lvl < r["maxlvl"]]
    sel = choice != "None" and lvl >= 1 and bool(kit)
    pst = [e for e in (h.get("pst") or []) if e.get("on", 1)]
    if not sel:
        rows = []
        if not pst:
            return dict(comp_boss_dps=0.0, comp_norm_dps=0.0, comp_blend_dps=0.0, own_boss_dps=0.0, own_norm_dps=0.0, best=1, s=0, W=0, dmg_b=0.0, dmg_n=0.0, upl_b=0.0, upl_n=0.0,
                        stunfracB=0.0, stunfracN=0.0, hasstun=0, horn_uptime=0.0, E=0.0, ext=0.0)
    D = 30.0 * (1 + inc / 100)
    pvp = h["mt"] == "pvp"
    steady = (not pvp) and h["T"] == 0
    Teff = h["pvp_len"] if pvp else h["T"]
    period = max(D, SUMMON_COOLDOWN) if steady else Teff
    lvlmult = h.get("linked_attack", LEVEL_MULT[min(10, max(1, lvl)) - 1] / 100)
    isBT = 1 if h["content"] == "Breakthrough" else 0
    chboss = 1 if h["content"] == "Chapter Boss" else 0
    tb0 = 20 if h["content"] == "Breakthrough" else (30 if h["content"] == "Hero Dungeon" else 0)
    tb0 = h.get("tb0", tb0)                     # (engine: the boss appears at 19 s in Breakthrough from chapter 39)
    # engine only (host key set by engine/common/companion.py): the share of a skill stun that lands on the BOSS - 0 where skills cannot stun it (Chapter Boss,
    # Weapon / Enhancement Dungeon, World Boss, Hero Dungeon), 1 - 0.53 in Breakthrough (debuff tolerance); the workbook / verify scripts leave it at 1
    fb = h.get("boss_stun_fac", 1.0)
    EARLIEST_SUMMON_ = h.get("earliest_summon", EARLIEST_SUMMON)       # (engine: 6 s; the workbook's 7 s stays the default)
    cap = max(1, h["cap"])
    w = h["w"]

    def ct_ok(r):
        g = r["g_ct"]
        return (g == "-" or (g == "BT" and isBT) or (g == "notBT" and not isBT) or (g == "CB" and chboss)
                or (g == "PvP" and pvp) or (g == "notPvP" and not pvp))

    rows = [dict(r) for r in rows]
    _sch = ck.schedule([r for r in rows if ct_ok(r)])
    for r in rows:                              # rows of the other content variant keep the static (sheet) timing; they never count anyway
        if r["id"] in _sch:
            r["per"], r["t0"] = _sch[r["id"]]

    tbasic = _min(sum(r["tgt"] for r in rows if r["kind"] == "basic"), cap)
    skratio = (1 + h["sd"] / 100) / (1 + h["bad"] / 100)

    # Only the engine supplies an event schedule. Keep workbook timing otherwise.
    timing = h.get("schedule_rows")

    timeline = h.get("timeline")
    schedules = {}

    def scheduled(s):
        if h.get("schedule_rows"):
            if s not in schedules:
                schedules[s] = h["schedule_rows"](rows, s, min(D, 300))
            return schedules[s]
        return rows

    def casts_of(r, W):
        return _casts(r, W)

    def pl_ext(t_end):
        """the player's own stuns: casts t0 + j*cd with tb0 <= t < the extended fight end (periodic summons: p x dur/tick x window per cast)"""
        total = 0.0
        for e in pst:
            cd, t0 = e["cd"], e["t0"]
            jmin = max(0, math.ceil(max(0.0, tb0 - t0) / cd - 1e-12))
            jmax = max(0, math.ceil(max(0.0, t_end - t0) / cd - 1e-12))
            per_cast = (e["p"] * e["dur"] / e["tick"] * e["win"]) if e.get("typ", "cast") == "periodic" else e["p"] * e["dur"]
            total += per_cast * fb * max(0, jmax - jmin)
        return total

    def pl_frac():
        tot = 0.0
        for e in pst:
            cd, t0 = e["cd"], e["t0"]
            per = e.get("typ", "cast") == "periodic"
            if steady:
                tot += (e["p"] * e["dur"] / e["tick"] * min(e["win"], cd) / cd) if per else e["p"] * min(e["dur"], cd) / cd
            else:
                n = max(0, int((Teff - t0 - 1e-9) // cd) + 1)
                tot += (e["p"] * e["dur"] / e["tick"] * e["win"] * n / Teff) if per else e["p"] * e["dur"] * n / Teff
        return min(1.0, tot)

    def extension(s, t_end):
        """Chapter Breakthrough: every stunning/freezing cast that lands while the boss stands there (t >= tb0, t < the fight end)
        keeps the boss alive that much longer - counted cast by cast."""
        if not isBT or steady:
            return 0.0
        W = max(0.0, min(D, t_end - s))
        total = pl_ext(t_end)
        if not sel:
            return total
        for r in scheduled(s):
            if r["kind"] != "hit" or r["stun"] <= 0 or not ct_ok(r) or r["g_br"] == "nonboss":
                continue
            dur = (r["stun_bt"] if r["stun_bt"] > 0 else r["stun"]) * fb
            for j in range(casts_of(r, W)):
                t = s + _impact(r, j)
                if j >= r["stun_skip"] and t >= tb0 and t < t_end:
                    total += r["stun_p"] * dur
        return total

    def ext_for(s_first):
        """three unrolled iterations of  s = T_end - D,  T_end = T + E(s)  (same as the sheet)"""
        sa = s_first
        Ea = extension(sa, Teff)
        sb = max(EARLIEST_SUMMON_, Teff + Ea - D)
        Eb = extension(sb, Teff + Ea)
        sc = max(EARLIEST_SUMMON_, Teff + Eb - D)
        return extension(sc, Teff + Eb), Eb

    s_a = 0.0 if steady else max(EARLIEST_SUMMON_, Teff - D)
    own_plan = getattr(timeline, "summon_owner", choice) == choice
    manual = (timeline.summon if own_plan else getattr(timeline, "manual_summon", 0)) if timeline and sel else 0
    if h.get("healer") and getattr(timeline, "bishop", None):
        # Replay pin only. Leave the user-facing summon setting untouched
        # so Music Box can still search alternative summon times.
        manual = timeline.bishop[0] / 1000
    if own_plan and getattr(timeline, "support_start", None) is not None:
        manual = timeline.support_start / 1000
    if manual:
        s_a = max(EARLIEST_SUMMON_, manual)
    E0, E_prev = ext_for(s_a)
    s0 = 0.0 if steady else max(EARLIEST_SUMMON_, Teff + E0 - D)
    def resolve(s):
        extra = 0.0
        for _ in range(32):
            updated = extension(s, Teff + extra)
            if abs(updated - extra) < 1e-9:
                break
            extra = updated
        return extra

    if timeline:
        if manual:
            s0 = s_a
        E0 = resolve(s0)
    if pin is not None:
        s0, E0 = pin
    W0 = D if steady else max(0.0, min(D, Teff + E0 - s0))

    # ---- stun / freeze exposure (Status Effect Damage), candidate-0 timing
    def stun_dur(r):
        return r["stun_bt"] if (isBT and r["stun_bt"] > 0) else r["stun"]

    def stunners(branch):
        return [r for r in scheduled(s0) if r["kind"] == "hit" and r["stun"] > 0 and ct_ok(r)
                and (r["g_br"] == "-" or (r["g_br"] == "boss" and branch == "b") or (r["g_br"] == "nonboss" and branch == "n"))]

    def stunfrac(branch):
        tot = sum(r["stun_p"] * stun_dur(r) * max(0, _casts(r, W0) - r["stun_skip"]) for r in stunners(branch))
        return min(1.0, tot * (fb if branch == "b" else 1.0) / period)

    def stun_vector(nb):
        out = []
        for i in range(nb):
            tot = 0.0
            for r in stunners("b"):
                if "impacts" in r:
                    for offset in r["impacts"][r["stun_skip"]:_casts(r, W0)]:         # (a stunning skill that skips its first cast(s) does not stun with them)
                        t = s0 + offset
                        tot += r["stun_p"] * max(0.0, min(i + 1, t + stun_dur(r) * fb) - max(i, t))
                    continue
                u = i + 1 - s0 - r["t0"]
                jj = int(max(0.0, u - 1e-9) // r["per"])
                if u > 1e-9 and jj >= r["stun_skip"] and jj <= _casts(r, W0) - 1:
                    t = s0 + r["t0"] + jj * r["per"]
                    tot += r["stun_p"] * max(0.0, min(i + 1, t + stun_dur(r) * fb) - max(i, t))
            out.append(min(1.0, tot))
        return out
    plf = pl_frac()
    stf_b = min(1.0, (stunfrac("b") if sel else 0.0) + plf * fb) if pst else (stunfrac("b") if sel else 0.0)
    stf_n = min(1.0, (stunfrac("n") if sel else 0.0) + plf) if pst else (stunfrac("n") if sel else 0.0)
    if "boss_stun_fac" in h and tb0 > 0 and not steady:
        # engine only - PHASE-AWARE stunned shares of Breakthrough / Hero Dungeon (user, 2026-12-14): each branch's share is relative to ITS OWN phase.
        # Normal phase (fixed length tb0): the seconds the normal monsters are stunned there (a stun that crosses the boss's arrival is clipped).  Boss phase: the fight is
        # made LONGER by every stun that lands on the boss (E, already reduced by the boss's debuff tolerance) and the player's damage in those seconds takes Status Effect
        # Damage; relative to the boss phase's own length that is E / (boss phase) - so the extension (valued in `ext`) and the stun windows (this share) both add to the
        # boss branch (Hero Dungeon's boss cannot be stunned: E = 0).
        def normal_phase_stun():
            tot = 0.0
            if sel:
                for r in stunners("n"):
                    dur = stun_dur(r)
                    for j in range(r["stun_skip"], _casts(r, W0)):
                        t = s0 + _impact(r, j)
                        if t < tb0:
                            tot += r["stun_p"] * min(dur, tb0 - t)
            for e in pst:
                cd, t0 = e["cd"], e["t0"]
                j = 0
                while t0 + j * cd < tb0 - 1e-9:
                    t = t0 + j * cd
                    if e.get("typ", "cast") == "periodic":
                        tot += e["p"] * e["dur"] / e["tick"] * min(e["win"], tb0 - t)
                    else:
                        tot += e["p"] * min(e["dur"], tb0 - t)
                    j += 1
            return tot
        stf_n = min(1.0, normal_phase_stun() / tb0)
        stf_b = min(1.0, E0 / max(1e-6, Teff - tb0))
    st = h.get("st")
    S_pct = st["S"] if st else 0.0

    def st_mult(branch, s_, W_):
        if branch == "n":
            return 1 + S_pct / 100 * stf_n
        if W_ <= 0:
            return 1.0
        if st and st["on"]:
            end = s_ + W_
            tot = sum(st["mult"][i] * st["act"][i] * max(0.0, min(i + 1, end) - max(i, s_)) for i in range(len(st["mult"])))
            return tot / W_
        return 1 + S_pct / 100 * stf_b

    cands = [(s0, E0)]
    if pin is not None:
        pass
    elif steady:
        cands += [(0.0, 0.0), (0.0, 0.0)]
    else:
        c1 = (20 if s0 < 20 else 40 if s0 < 40 else 60) if s0 < 60 else s0
        c2 = EARLIEST_SUMMON_
        for cs in (() if manual else (c1, c2)):
            if timeline:
                cands.append((cs, resolve(cs)))
                continue
            Ea = extension(cs, Teff)
            Eb = extension(cs, Teff + Ea)
            # A second Poison Breath can keep the boss present for the next Maelstrom.
            cands.append((cs, extension(cs, Teff + Eb) if timing else Eb))

    def ext_value(E):
        stacks_e = min(3, int((Teff + E / 2) // 20))
        if tb0 > 0:
            boss_avg = (max(0, Teff - max(tb0, 20)) + max(0, Teff - max(tb0, 40)) + max(0, Teff - max(tb0, 60))) / (Teff - tb0)
            rho_de = (1 + h["hex_snap"](stacks_e) / 100) / (1 + h["hex_snap"](boss_avg) / 100)
        else:
            rho_de = (1 + (h["agg_damage_avg"] - h["hex_avg"] + h["hex_snap"](stacks_e)) / 100) / (1 + h["agg_damage_avg"] / 100)
        return E * h["player_uniform_boss"] * rho_de

    best = None
    for idx, (s, E) in enumerate(cands):
        Tend = Teff + E
        W = (D if steady else max(0.0, min(D, Tend - s))) if sel else 0.0
        if W <= 0:
            res = (0.0, 0.0, 0.0, 0.0, 0.0)
        else:
            args = (h, scheduled(s), W, s, steady, pvp, isBT, chboss, tb0, Tend, cap, w, tbasic, skratio, lvlmult, ct_ok, lvl, choice,
                    st_mult("b", s, W), st_mult("n", s, W))
            if choice == "Dawn Warrior" and h.get("half_hp"):
                # Estimate the crossing without granting execute bonuses early.
                first = _evaluate(*args, half=Tend)
                res = _evaluate(*args, half=h["half_hp"](s, W, first[0] + first[2]))
            else:
                res = _evaluate(*args)
        dmg_b, dmg_n, upl_b, upl_n = res[:4]
        ext = ext_value(E) if (W > 0 or E > 0) else 0.0
        if tb0 > 0:
            score = (1 - w) * (dmg_b + upl_b + ext) / max(1e-6, Teff - tb0) + w * (dmg_n + upl_n) / tb0
        else:
            score = (1 - w) * (dmg_b + upl_b) + w * (dmg_n + upl_n) + ext
        pb, pn = h.get("player_boss") or 0.0, h.get("player_norm") or 0.0
        if h.get("growth_summon") and 0 < w < 1 and pb > 0 and pn > 0:
            # ENGINE ONLY (host key ``growth_summon``, engine/common/companion.py ``GROWTH_SUMMON``; the workbooks and their verify scripts leave it unset and keep the dollar score above, so every
            # workbook-derived golden stays bit-exact).  Owner, 2026-12-23: the companion's rotation is automatic, only WHEN to summon is chosen, and the score above adds the two phases'
            # ABSOLUTE damage per second - a pack of 15 monsters is worth ~6x the dollars of the boss, which biases a blended fight (Breakthrough, Hero Dungeon) toward the normal-monster
            # phase.  The choice is scored like everything else: by the time-weighted RELATIVE growth, each phase's companion DPS over the player's own DPS in that phase.  A fight with one
            # branch (w 0 or 1) keeps the score above exactly (its argmax is scale-free).
            if tb0 > 0:
                c_b, c_n = (dmg_b + upl_b + ext) / max(1e-6, Teff - tb0), (dmg_n + upl_n) / tb0
            else:
                c_b, c_n = (dmg_b + upl_b + ext / (1 - w)) / period, (dmg_n + upl_n) / period
            score = (1 - w) * c_b / pb + w * c_n / pn
        if W <= 0 and E <= 0:
            score = 0.0
        if best is None or score > best[0]:
            best = (score, idx, s, W, res, E, ext)
    score, idx, s, W, res, E, ext = best
    dmg_b, dmg_n, upl_b, upl_n = res[:4]
    horn_uptime = min(1.0, D / period) if steady else min(1.0, max(0.0, min(D, Teff + E0 - s0)) / period)
    if tb0 > 0:
        comp_b = (dmg_b + upl_b + ext) / max(1e-6, Teff - tb0)
        comp_n = (dmg_n + upl_n) / tb0
    else:
        comp_b = (dmg_b + upl_b + (ext / (1 - w) if w < 1 else 0.0)) / period
        comp_n = (dmg_n + upl_n) / period
    if tb0 > 0:             # the companion's OWN damage (the rest of comp_*_dps is what it does for the player: stun uplift, Hexagon / Charm snapshots, boss-phase extension)
        own_b, own_n = dmg_b / max(1e-6, Teff - tb0), dmg_n / tb0
    else:
        own_b, own_n = dmg_b / period, dmg_n / period
    # Keep conditional probability separate from duration. A simultaneous hit does
    # not benefit from the stun it applies. Periodic triggers stay expectation-based.
    stun_events = []
    if timeline and isBT:
        for e in pst:
            if e.get("typ") == "periodic" or e["cd"] <= 0:
                continue
            time = e["t0"]
            while time < Teff + E:
                if time >= tb0:
                    stun_events.append(("Player", time, e["dur"] * fb, e["p"]))
                time += e["cd"]
        for r in scheduled(s):
            if r["kind"] != "hit" or not ct_ok(r) or r["stun"] <= 0 or r["g_br"] == "nonboss":
                continue
            for j in range(r["stun_skip"], _casts(r, W)):
                time = s + _impact(r, j)
                if tb0 <= time < Teff + E:
                    stun_events.append(("Companion", time, stun_dur(r) * fb, r["stun_p"]))
        stun_events.sort(key=lambda row: row[1])
    # the stuns of the NORMAL-monster phase as discrete windows (engine only, for ``event_damage.impact_weight``: a cast inside a stun window of the pack takes Status Effect Damage, like one on
    # the boss): the same casts ``normal_phase_stun`` sums into stunfracN (clipped at the boss's arrival, full length: the pack has no debuff tolerance, periodic stuns stay an average)
    pack_events = []
    if timeline and pvp:
        # a duel (single target, whole fight): the opponent's stun windows, the same casts ``stunfrac`` / ``pl_frac`` average (full length: PvP has no debuff tolerance, ``fb`` = 1)
        for e in pst:
            if e.get("typ") == "periodic" or e["cd"] <= 0:
                continue
            time = e["t0"]
            while time < Teff - 1e-9:
                pack_events.append(("Player", time, e["dur"] * fb, e["p"]))
                time += e["cd"]
        if sel:
            for r in scheduled(s):
                if r["kind"] != "hit" or not ct_ok(r) or r["stun"] <= 0 or r["g_br"] == "nonboss":
                    continue
                for j in range(r["stun_skip"], _casts(r, W)):
                    time = s + _impact(r, j)
                    if time < Teff:
                        pack_events.append(("Companion", time, stun_dur(r) * fb, r["stun_p"]))
        pack_events.sort(key=lambda row: row[1])
    elif timeline and tb0 > 0:
        for e in pst:
            if e.get("typ") == "periodic" or e["cd"] <= 0:
                continue
            time = e["t0"]
            while time < tb0 - 1e-9:
                pack_events.append(("Player", time, min(e["dur"], tb0 - time), e["p"]))
                time += e["cd"]
        if sel:
            for r in scheduled(s):
                if r["kind"] != "hit" or not ct_ok(r) or r["stun"] <= 0 or r["g_br"] == "boss":
                    continue
                for j in range(r["stun_skip"], _casts(r, W)):
                    time = s + _impact(r, j)
                    if time < tb0:
                        pack_events.append(("Companion", time, min(stun_dur(r), tb0 - time), r["stun_p"]))
        pack_events.sort(key=lambda row: row[1])
    return dict(comp_boss_dps=comp_b, comp_norm_dps=comp_n, comp_blend_dps=(1 - w) * comp_b + w * comp_n, own_boss_dps=own_b, own_norm_dps=own_n,
                **({"stun_events": stun_events, "pack_stun_events": pack_events} if timeline else {}),
                best=idx + 1, s=s, W=W, E=E, ext=ext, horn_uptime=horn_uptime, s0=s0, W0=W0, stunfracB=stf_b, stunfracN=stf_n,
                hasstun=1 if (fb > 0 and ((sel and stunners('b')) or pst)) else 0, stun_vector=stun_vector,
                dmg_b=dmg_b, dmg_n=dmg_n, upl_b=upl_b, upl_n=upl_n)


def _evaluate(h, rows, W, s, steady, pvp, isBT, chboss, tb0, Teff, cap, w, tbasic, skratio, lvlmult, ct_ok, lvl, choice, stm_b=1.0, stm_n=1.0, half=None):
    stacks_hex = 3 if steady else min(3, int(s // 20))
    charm = 0.5 if steady else (1 if (s >= 10 and s % 10 < 5) else 0)
    Wn = max(0.0, min(s + W, tb0) - s) if (tb0 > 0 and W > 0) else 0.0
    tf_b = (1 - Wn / W if W > 0 else 0.0) if tb0 > 0 else 1.0
    tf_n = ((Wn / W) if W > 0 else 0.0) if tb0 > 0 else 1.0

    def phase(r, branch):
        """share of this row's casts that land in the phase of `branch` (1 where the content has no phases)"""
        if tb0 <= 0:
            return 1.0
        cst = _casts(r, W)
        csn = min(cst, _casts(r, Wn)) if Wn > 0 else 0
        if cst == 0:
            return 1.0 if branch == "b" else 0.0
        return csn / cst if branch == "n" else 1 - csn / cst

    f50b = 0.5 if (steady) else max(0.0, min(1.0, (s + W - max(s, tb0 + (Teff - tb0) / 2)) / W))
    if half is not None:
        f50b = min(1., max(0., (s + W - half) / W))
        # 816440 marks on the initial hit. Operation 4 requires that mark
        # five seconds later and is itself the parent of the weakness.
        rows = [dict(r, impacts=[t + 5 for t in r["impacts"] if s + t >= half], g_hp="-")
                if r["id"] in ("a3_lo", "a3_taken") else r for r in rows]
        # 816481 is a ten-second, single-stack refresh on a qualifying
        # attack. Keep its activation distinct from crossing the threshold.
        triggers = sorted({t for r in rows if r["kind"] == "basic" or
                           (r["kind"] == "hit" and r["id"] != "a3_lo")
                           for t in r.get("impacts", ()) if half <= s + t and t < W})
        rows = [dict(r, impacts=triggers, dur=10, g_hp="-") if r["id"] == "p4_lo" else r
                for r in rows]
    f50s = (1 - w) * f50b + w * 0.5

    def hp_f(r, branch_f):
        g = r["g_hp"]
        return 1.0 if g == "-" else (branch_f if g == "lt50" else 1 - branch_f)

    def br_ok(r, branch):
        g = r["g_br"]
        return g == "-" or (g == "boss" and branch == "b") or (g == "nonboss" and branch == "n")

    def casts(r):
        return _casts(r, W)

    def tgt_n(r):
        return _min(r["tgt"], cap)

    # action economy
    ACT = sum((sum(t < W for t in r["activation_times"]) if "activation_times" in r else casts(r))
              for r in rows if r["action"] == 1 and ct_ok(r))

    # Engine World Boss samples include the actual burst, KO and defence
    # windows. Keep the workbook and the companion's own stats time-based.
    window = h.get("damage_window")
    spans = {}
    boundaries = {0., W}
    remaining = W if steady else max(W, Teff - s)
    if window or (remaining > W and any(r.get("timed_friend") for r in rows)):
        for r in rows:
            if r["kind"] != "stat" or r["who"] == "c" or not ct_ok(r):
                continue
            intervals = []
            for j in range(casts(r)):
                start = _impact(r, j) + r.get("friend_delay", 0.)
                if start >= W:
                    continue
                # A cast must land before departure. Only the recipient
                # window can run past W, never the companion rotation.
                stop = min(remaining if r.get("timed_friend") else W, start + r["dur"])
                if r.get("hp_trace"):
                    from engine.common.timeline import hp_steps
                    heal = r["id"] == "a1"
                    steps = hp_steps(r["hp_trace"], round((s + start) * 1000),
                                     round((s + stop) * 1000), 100 if heal else 200)
                    for a, b, hp in steps:
                        value = r["val"] * (int(hp >= 30) if heal else (hp // 10) / 10)
                        lo, hi = a / 1000 - s, b / 1000 - s
                        intervals.append((lo, hi, value))
                        boundaries.update((lo, hi))
                    continue
                intervals.append((start, stop, r["val"]))
                boundaries.update((start, stop))
            spans[r["id"]] = intervals
    moment = None

    # stat-like rows: average effective value per code and group
    def row_avg(r, ba=None, atkc=None):
        k = r["kind"]
        if moment is not None and moment >= W and not r.get("timed_friend"):
            return 0.
        if k == "stat":
            N = casts(r)
            if moment is not None and r["id"] in spans:
                return next((value for a, b, value in spans[r["id"]] if a <= moment < b), 0.)
            up = _uptime(r, N, W)
            return r["val"] * up
        if k == "stack":
            if r["trig"] == "skill":
                rate_att = ACT / W
            elif r["trig"] == "basic":
                rate_att = ba / W
            else:
                rate_att = (ba + atkc) / W
            x = r["chance"] * rate_att
            rate = x / (1 + r["icd"] * x)
            stk = min(r["smax"], rate * r["sdur"])
            sd_ = r["sdur"]
            ramp = (1 - sd_ / (2 * W)) if W >= sd_ else W / (2 * sd_)
            return r["val"] * stk * ramp
        if k == "ramp" and r["ramp_mode"] == "lin":
            return r["val"] * W / 2
        return 0.0

    def stat_sum(code, groups, ba=None, atkc=None, fd_log=False, per_tgt_n=None):
        total = 0.0
        for r in rows:
            if r["stat"] != code or r["kind"] not in ("stat", "stack", "ramp"):
                continue
            if r["who"] not in groups:
                continue
            if not ct_ok(r):
                continue
            hpf = hp_f(r, f50s)
            avg = row_avg(r, ba, atkc)
            if fd_log:
                total += hpf * math.log(1 + avg / 100) if hpf else 0.0
            else:
                v = hpf * avg
                if code == "fd_pt":
                    v *= min(r["per_tgt"], per_tgt_n)
                total += v
        return total

    # companion attack speed (non-stack rows), aps, basic attacks
    asc = stat_sum("as", ("c", "b"), ba=0, atkc=0) if True else 0.0
    # (stack rows have no c-group Attack Speed in any kit; recompute ba after aps)
    aps_c = _aps_after(h["aps"], asc)
    ba = max(0.0, W * aps_c - ACT - 1)
    atkc = sum(casts(r) * r["atk"] for r in rows if r["kind"] == "hit" and ct_ok(r))

    _bl = sum(r["lines"] * r["pct"] for r in rows if r["kind"] == "basic")
    if tb0 > 0:
        actn = sum(_casts(r, Wn) for r in rows if r["action"] == 1 and ct_ok(r)) if Wn > 0 else 0
        ba_b = max(0.0, (W - Wn) * aps_c - (ACT - actn) - 1)
        ba_n = max(0.0, Wn * aps_c - actn)
    else:
        ba_b = ba_n = ba
    timed_basic = next((r for r in rows if r["kind"] == "basic" and "impacts" in r), None)
    if timed_basic is not None:
        ba = casts(timed_basic)
        ba_n = _casts(timed_basic, Wn) if tb0 else ba
        ba_b = ba - ba_n if tb0 else ba
    watch = h.get("watch_per")
    watch_avg = _ramp_avg_factor(W, h["watch_max"], h["watch_interval"], watch) if watch else 1.
    timed_watch = watch and h.get("timeline")

    def watch_count(times, branch):
        # Normalize against the common multiplier below. Untimed procs keep
        # the average. Raw cast counts still determine resource and proc rates.
        return sum((_watch_factor(t, h["watch_max"], h["watch_interval"], watch) if watch else 1.)
                   for t in times if t < W - 1e-9 and
                   (tb0 <= 0 or (t < Wn - 1e-9) == (branch == "n"))) / watch_avg

    if timed_watch and timed_basic is not None:
        ba_b = watch_count(timed_basic["impacts"], "b")
        ba_n = watch_count(timed_basic["impacts"], "n")
    BAB = ba_b * _bl
    BAN = ba_n * _bl * tbasic

    def coef_sums(branch):
        f = f50b if branch == "b" else 0.5
        tg = (lambda r: r["tgt_boss"]) if branch == "b" else tgt_n
        hit = dot = ech = 0.0
        for r in rows:
            if not (ct_ok(r) and br_ok(r, branch)):
                continue
            hf = hp_f(r, f)
            if r["kind"] == "hit":
                if timed_watch and "impacts" in r:
                    hit += hf * watch_count(r["impacts"], branch) * r["lines"] * r["pct"] * tg(r)
                else:
                    hit += hf * casts(r) * phase(r, branch) * r["lines"] * r["pct"] * tg(r)
            elif r["kind"] == "dot":
                if h.get("timeline") and "impacts" in r:
                    times = (at + n * r["tick"] for at in r["impacts"] if at < W
                             for n in range(1, int(min(W - at, r["dur"]) / r["tick"] + 1e-9) + 1))
                    if half is not None and branch == "b" and r["id"] in ("a2_hi", "a2_lo"):
                        times = [t for t in times if (s + t >= half) == (r["id"] == "a2_lo")]
                        hf = 1.
                    dot += hf * watch_count(times, branch) * r["lines"] * r["pct"] * tg(r)
                    continue
                ticks = 0
                for j in range(casts(r)):
                    rem = min(r["dur"], W - _impact(r, j))
                    ticks += int(rem // r["tick"])
                if tb0 > 0:
                    nt = _casts(r, Wn) * r["tkf"] if Wn > 0 else 0
                    if "impacts" in r:
                        nt = sum(int(min(r["dur"], Wn - t) // r["tick"]) for t in r["impacts"] if t < Wn)
                    ticks = (ticks - nt) if branch == "b" else nt
                dot += hf * ticks * r["lines"] * r["pct"] * tg(r)
            elif r["kind"] == "echo":
                cnt = (ACT + 1) if r["echo_all"] == 1 else casts(r)
                ech += hf * cnt * r["lines"] * r["pct"]
        stn_hit = sum(r["lines"] * r["pct"] for r in rows if r["kind"] == "stunhit")
        events = 0.0
        for r in rows:
            if r["kind"] == "hit" and r["stun"] > 0 and ct_ok(r) and br_ok(r, branch):
                events += hp_f(r, f) * (casts(r) - r["stun_skip"]) * r["stun_p"] * tg(r) * (h.get("boss_stun_fac", 1.0) if branch == "b" else 1.0)
        return hit, dot, ech, stn_hit * events

    # proc slots
    def proc_damage(branch):
        total = 0.0
        procs_rows = [r for r in rows if r["kind"] == "proc"]
        for r in procs_rows:
            if not (ct_ok(r) and br_ok(r, branch)):
                continue
            ce = r["chance"]
            if r["boost_src"] != "-":
                b = next(x for x in rows if x["id"] == r["boost_src"])
                Nb = _casts(b, W)
                u = min(1.0, _uptime(b, Nb, W))
                ce = r["chance"] * (1 - u) + r["boost_chance"] * u
            hits = [x for x in rows if x["kind"] == "hit" and ct_ok(x)]
            if branch == "b":
                x_ = ce * (ba + (atkc if r["trig"] == "any" else 0)) / W
                tg = r["tgt_boss"]
            else:
                if r["icd"] == 0:
                    n_roll = ce * ba * tbasic
                    if r["trig"] == "any":
                        n_roll += ce * sum(casts(x) * x["atk"] * tgt_n(x) for x in hits)
                else:
                    n_roll = ba * (1 - (1 - ce) ** tbasic)
                    if r["trig"] == "any":
                        n_roll += sum(casts(x) * x["atk"] * (1 - (1 - ce) ** tgt_n(x)) for x in hits)
                x_ = n_roll / W
                tg = tgt_n(r)
            if branch == "b" and h.get("world_procs"):
                procs = sum(mass * watch_count([at], branch)
                            for at, mass in h["world_procs"](s, W, rows, r))
            else:
                procs = W * x_ / (1 + r["icd"] * x_)
            echo = sum(e["lines"] * e["pct"] for e in rows if e["kind"] == "echoproc" and e["src"] == str(r["slot"]) and ct_ok(e))
            total += procs * (r["lines"] * r["pct"] * tg + echo)
        return total

    # ratio pieces
    def groups_for(grp):
        return (grp, "b")

    basic_delta = skill_delta = rate_delta = power_delta = 0.
    for buff in h.get("linked_buffs", {}).values():
        delta = buff.active(round(s * 1000)) - buff.uptime
        basic_delta += buff.basic * delta
        skill_delta += buff.skill_damage * delta
        rate_delta += buff.crit_rate * delta
        power_delta += buff.crit_damage * delta

    if "concentration" in h:
        power_delta += h["concentration"](round(s * 1000))
    if "sharp_power" in h:
        power_delta += h["sharp_power"](round(s * 1000))

    def ratios(grp, branch):
        gr = groups_for(grp)
        fd = math.exp(stat_sum("fd", gr, ba=ba, atkc=atkc, fd_log=True))
        fdpt = stat_sum("fd_pt", gr, per_tgt_n=(1 if branch == "b" else cap))
        ramp_exp = _ramp_exp(rows, W) if grp == "c" else 1.0
        fdR = fd * ramp_exp * (1 + fdpt / 100)
        atk = stat_sum("atk", gr, ba=ba, atkc=atkc)
        crr = stat_sum("crit_rate", gr, ba=ba, atkc=atkc)
        cdd = stat_sum("crit_dmg", gr, ba=ba, atkc=atkc)
        if grp == "c":
            # The unit already contains average crit. Replace it in the
            # numerator before applying the chance cap and per-mille roll.
            crr += rate_delta
            cdd += power_delta
        if "crit_probability" in h:
            prob = h["crit_probability"]
            cr, cd = h["cr_total"], h["cd_total"]
            if grp == "c" and "linked_critical" in h:
                critical = h["linked_critical"](round(s * 1000), prob, cr + crr, cd + cdd)
            else:
                critical = prob(cr + crr) * (cd + cdd)
            crR = (1 + critical / 100) / (1 + prob(cr) * cd / 100)
        else:
            crR = ((1 + min(1.0, (h["cr_total"] + crr) / 100) * (h["cd_total"] + cdd) / 100)
                   / (1 + min(1.0, h["cr_total"] / 100) * h["cd_total"] / 100))
        mx = stat_sum("max_dmg", gr, ba=ba, atkc=atkc)
        mxR = ((min(h["min_dmg"], h["max_dmg"] + mx) + h["max_dmg"] + mx) / (min(h["min_dmg"], h["max_dmg"]) + h["max_dmg"]))
        dpd = stat_sum("def_pen", gr, ba=ba, atkc=atkc)
        mdef = stat_sum("mon_def", ("m",)) + stat_sum("mon_def_" + branch, ("m",))
        dp, D_ = h["def_pen"], h["defense"]
        if grp == "c" and "linked_defense" in h:
            dfR = h["linked_defense"](round(s * 1000), branch, dpd, mdef)
        elif "defense_ratio" in h:
            dfR = h["defense_ratio"](D_, dp, dpd, mdef)
        else:  # Standalone workbook verification retains its original continuous formula.
            dfR = (6000 + D_ * (1 - dp / 100)) / (6000 + D_ * (1 - min(0.95, mdef / 100)) * (1 - dp / 100) * (1 - dpd / 100))
        taken = stat_sum("dmg_taken", ("m",)) + stat_sum("dmg_taken_" + branch, ("m",))
        tkR = (1 + (h["taken_bucket"] + taken) / 100) / (1 + h["taken_bucket"] / 100)
        pct = h["boss_pct"] if branch == "b" else h["norm_pct"]
        code = "boss_dmg" if branch == "b" else "norm_dmg"
        pcR = 1.0 if pvp else (1 + (pct + stat_sum(code, gr, ba=ba, atkc=atkc)) / 100) / (1 + pct / 100)
        sdR = (1 + (h["sd"] + stat_sum("skill_dmg", gr, ba=ba, atkc=atkc)) / 100) / (1 + h["sd"] / 100)
        bdR = (1 + (h["bad"] + stat_sum("bad", gr, ba=ba, atkc=atkc)) / 100) / (1 + h["bad"] / 100)
        asd = stat_sum("as", gr, ba=ba, atkc=atkc)
        if grp == "c":
            sdR += skill_delta / (100 + h["sd"])
            bdR += basic_delta / (100 + h["bad"])
        return dict(fdR=fdR, atk=atk, crR=crR, mxR=mxR, dfR=dfR, tkR=tkR, pcR=pcR, sdR=sdR, bdR=bdR, asd=asd)

    out = {}
    chalice = h["chalice_full"]
    if h.get("chalice_at"):
        chalice *= h["chalice_at"](round(s * 1000))
    for branch in ("b", "n"):
        hit, dot, ech, stn = coef_sums(branch)
        procs_d = proc_damage(branch)
        rc = ratios("c", branch)
        if h.get("snapshot_at"):
            rhoA = h["snapshot_at"](s, h["charm_val"] * charm, rc["atk"]) / h["avgbuff"]
        else:
            rhoA = h["avgbuff_snap"](h["charm_val"] * charm, rc["atk"]) / h["avgbuff"]
        rhoD = (1 + (h["agg_damage_avg"] - h["hex_avg"] + h["hex_snap"](stacks_hex)) / 100) / (1 + h["agg_damage_avg"] / 100)
        if branch == "b":
            rhoF = (1 + (h["agg_fd_boss_only"] - h["chalice_avg_boss"] + chalice) / 100) / (1 + h["agg_fd_boss_only"] / 100)
            extra, pct = h["extra_boss"], h["boss_pct"]
            BAS = BAB
        else:
            rhoF = (1 + (h["agg_fd_norm_only"] - h["chalice_avg_norm"] + chalice) / 100) / (1 + h["agg_fd_norm_only"] / 100)
            extra, pct = h["extra_norm"], h["norm_pct"]
            BAS = BAN
        rhoH = (1 + h["horn_full"] / 100) / (1 + h["horn_avg"] / 100)
        core = (rhoA * rhoD * rhoF * rhoH * rc["fdR"] * rc["crR"] * rc["mxR"] * rc["dfR"] * rc["tkR"] * rc["pcR"] * lvlmult
                * (stm_b if branch == "b" else stm_n))
        if watch:
            core *= watch_avg
        tf = tf_b if branch == "b" else tf_n
        dmg = h["unit"] * core * (BAS * rc["bdR"] + skratio * rc["sdR"] * (hit + dot + tf * (ech + stn + procs_d)))
        dmg *= (1 if pvp else 1 + pct / 100) * extra
        # player uplift
        pl = h["player_boss"] if branch == "b" else h["player_norm"]

        replay = h.get("pack_ally" if branch == "n" else "boss_ally")
        phase_n = h.get("boss_ally_n") if branch == "n" else None        # (replay only) the normal side of the contacts of the BOSS phase: a survivor-first replay needs both damages of one contact
        if replay is not None and tb0 > 0:
            # Keep individual timed contacts in the same damage units as
            # the branch ledger. Untimed procs have no reservation clock.
            per_unit = h["unit"] * core * (1 + pct / 100) * extra
            for ident, row in enumerate(rows):
                kind = row["kind"]
                if kind not in ("basic", "hit", "dot") or "impacts" not in row:
                    continue
                if not ct_ok(row) or not br_ok(row, branch):
                    continue
                targets = 1 if branch == "b" else (tbasic if kind == "basic" else tgt_n(row))
                ratio = rc["bdR"] if kind == "basic" else skratio * rc["sdR"] * hp_f(row, .5)
                value = per_unit * ratio * row["lines"] * row["pct"]
                if targets < 1 or value <= 0:
                    continue
                for at in row["impacts"]:
                    if kind == "dot":
                        count = int(min(W - at, row["dur"]) / row["tick"] + 1e-9)
                        contacts = (at + i * row["tick"] for i in range(1, count + 1))
                    else:
                        contacts = (at,)
                    for t in contacts:
                        if t < W - 1e-9:
                            entry = (round((s + t) * 1000), value * watch_count([t], branch), int(targets), ident)
                            if (t < Wn - 1e-9) == (branch == "n"):
                                replay.append(entry)
                            elif phase_n is not None:
                                phase_n.append(entry)

        def player_ratio(at_interval=None):
            rp = ratios("p", branch)
            attack = (1 + (h["attack_bucket_avg"] + rp["atk"]) / 100) / (1 + h["attack_bucket_avg"] / 100)
            if at_interval and rp["atk"] and h.get("attack_window"):
                a, b, amount = at_interval
                attack = 1 + rp["atk"] * h["attack_window"](a, b) / amount
            core_p = (attack * rp["fdR"] * rp["crR"]
                      * rp["mxR"] * rp["dfR"] * rp["tkR"] * rp["pcR"])
            timed_haste = getattr(h.get("timeline"), "summon_owner", choice) == choice and (getattr(h.get("timeline"), "support_start", None) is not None or
                           (h.get("healer") and getattr(h.get("timeline"), "bishop", None)))
            as_ratio = 1 if timed_haste else _aps_after(h["aps"], rp["asd"]) / h["aps"]
            pb = h["player_basic_boss"] if branch == "b" else h["player_basic_norm"]
            share = pb / pl if pl > 0 else 0.0
            return core_p * (share * rp["bdR"] * as_ratio + (1 - share) * rp["sdR"])

        if branch == "b" and window:
            # Evaluate simultaneous modifiers together for the damage that
            # actually lands between each pair of support transitions.
            edges = sorted(boundaries)
            uplift = 0.
            for moment, stop in zip(edges, edges[1:]):
                amount = window(s + moment, s + stop)
                if amount > 0:
                    uplift += amount * (player_ratio((s + moment, s + stop, amount)) - 1)
            moment = None
        else:
            uplift = pl * W * (player_ratio() - 1) * tf
            # Outside the World Boss hit ledger, keep the existing
            # phase-average estimate and add only post-departure seconds.
            edges = sorted(t for t in boundaries if t >= W)
            for moment, stop in zip(edges, edges[1:]):
                length = stop - moment
                if tb0 > 0:
                    normal = max(0., min(stop, tb0 - s) - moment)
                    length = normal if branch == "n" else length - normal
                if length:
                    uplift += pl * length * (player_ratio() - 1)
            moment = None
        out[branch] = (dmg, uplift)
    dispel = h.get("shadower_gain", {}).get(s, 0.)
    return out["b"][0], out["n"][0], out["b"][1] + dispel, out["n"][1], 0.0


def _impact(r, j):
    return r["impacts"][j] if "impacts" in r else r["t0"] + j * r["per"]


def _casts(r, W):
    """casts of a row that start inside a window of W seconds: s + t0 + n*per, n = 0, 1, ... with t0 + n*per < W (ties excluded, 1e-9 tolerance)"""
    if "impacts" in r:
        return sum(t < W - 1e-9 for t in r["impacts"])
    return int((W - 1e-9 - r["t0"]) // r["per"]) + 1


def _uptime(r, N, W):
    """share of the window a timed effect (duration `dur`, cast every `per` from t0) is up, N = its casts in the window (cast N-1 may be cut off by the
    window end; casts further apart than `dur` never overlap)"""
    if N <= 0:
        return 0.0
    if "impacts" in r:
        times = r["impacts"][:N]
        return sum(min(r["dur"], stop - start) for start, stop in zip(times, times[1:] + [W])) / W
    return ((N - 1) * min(r["dur"], r["per"]) + min(r["dur"], W - r["t0"] - (N - 1) * r["per"])) / W


def _ramp_exp(rows, W):
    for r in rows:
        if r["kind"] == "ramp" and r["ramp_mode"] == "exp":
            lnr = math.log(1 + r["val"] / 100)
            cap = r["ramp_cap"]
            if W <= cap:
                return (math.exp(lnr * W) - 1) / (lnr * W)
            return ((math.exp(lnr * cap) - 1) / lnr + (W - cap) * math.exp(lnr * cap)) / W
    return 1.0
