"""Stage timers for the performance profile (docs/performance_2026-12-24.md): wraps the search stages by monkeypatching, keeps an exclusive / inclusive time and call count per stage and attributes
every model build (``ModelBase.__init__``) to the innermost stage that asked for it.  Measurement only - nothing in the engine imports it.
Usage: ``stages.install()``; run something; ``stages.report()``; ``stages.reset()``."""
import time, functools, importlib, collections
_clock = time.process_time        # CPU seconds of this process: stays comparable when other jobs load the machine

STACK = []            # frames: [name, start, child_time]
INCL = collections.defaultdict(float)
EXCL = collections.defaultdict(float)
CALLS = collections.defaultdict(int)
BUILD_N = collections.defaultdict(int)      # builds attributed to the innermost STAGE (not nested builds)
BUILD_T = collections.defaultdict(float)
ONSTACK = collections.defaultdict(int)
INCL_BUILDS = collections.defaultdict(int)  # builds anywhere inside the stage (inclusive)
KEYS = collections.defaultdict(collections.Counter)

TARGETS = [
    ("engine.common.goals", "attach", "goals.attach"),
    ("engine.common.goals", "_derive", "goals._derive"),
    ("engine.common.potion", "choose_potion", "potion.choose_potion"),
    ("engine.common.potion", "choose_after_hold", "potion.choose_after_hold"),
    ("engine.common.potion", "alternatives", "potion.alternatives"),
    ("engine.common.placement", "choose_hold", "placement.choose_hold"),
    ("engine.common.placement", "_choose", "placement._choose"),
    ("engine.common.placement", "_climb", "placement._climb"),
    ("engine.common.placement", "_finish", "placement._finish"),
    ("engine.common.placement", "_search_order", "placement._search_order"),
    ("engine.common.placement", "_chip", "placement._chip"),
    ("engine.common.placement", "_summon_pass", "placement._summon_pass"),
    ("engine.common.placement", "_pinned", "placement._pinned"),
    ("engine.common.placement", "support_pass", "placement.support_pass"),
    ("engine.common.placement", "climb_from", "placement.climb_from"),
    ("engine.common.pipeline", "improve", "pipeline.improve"),
    ("engine.common.pipeline", "polish", "pipeline.polish"),
    ("engine.common.pipeline", "margins", "pipeline.margins"),
    ("engine.common.schedule", "improve", "schedule.improve"),
    ("engine.common.anchors", "sweep", "anchors.sweep"),
    ("engine.common.anchors", "field_scan", "anchors.field_scan"),
    ("engine.common.music_placement", "refine_summon", "music_placement.refine_summon"),
    ("engine.common.rush_replay", "choose_clear", "rush_replay.choose_clear"),
    ("engine.common.rush_replay", "report", "rush_replay.report"),
    ("engine.common.rush_replay", "simulate", "rush_replay.simulate"),
    ("engine.common.chalice", "apply", "chalice.apply"),
    ("engine.common.shields", "estimate", "shields.estimate"),
    ("engine.common.event_damage", "project", "event_damage.project"),
    ("engine.common.plain_reference", "attach", "plain_reference.attach"),
    ("engine.common.support", "support_plan", "support.support_plan"),
    ("engine.typed_artifacts", "strip", "typed_artifacts.strip"),
    ("engine.common.timeline", "rotate_with_potion", "timeline.rotate_with_potion"),
]


def _enter(name):
    STACK.append([name, _clock(), 0.0])
    ONSTACK[name] += 1


def _exit(extra=None):
    name, start, child = STACK.pop()
    now = _clock()
    incl = now - start
    ONSTACK[name] -= 1
    EXCL[name] += incl - child
    if ONSTACK[name] == 0:
        INCL[name] += incl
    CALLS[name] += 1
    if STACK:
        STACK[-1][2] += incl
    return incl


def wrap(fn, name):
    @functools.wraps(fn)
    def inner(*a, **k):
        _enter(name)
        try:
            return fn(*a, **k)
        finally:
            _exit()
    inner._stage_wrapped = True
    return inner


def install():
    from engine.common import model as M
    for modname, attr, name in TARGETS:
        try:
            mod = importlib.import_module(modname)
        except ImportError:
            continue
        fn = getattr(mod, attr, None)
        if fn is None or getattr(fn, "_stage_wrapped", False):
            continue
        setattr(mod, attr, wrap(fn, name))
    orig = M.ModelBase.__init__
    if getattr(orig, "_stage_wrapped", False):
        return

    @functools.wraps(orig)
    def init(self, inputs):
        stage = next((f[0] for f in reversed(STACK) if not f[0].startswith("BUILD")), "(top)")
        for f in STACK:
            if not f[0].startswith("BUILD"):
                pass
        t = _clock()
        _enter("BUILD")
        try:
            return orig(self, inputs)
        finally:
            dt = _exit()
            BUILD_N[stage] += 1
            BUILD_T[stage] += dt
            seen = set()
            for f in STACK:
                if f[0] not in seen and f[0] != "BUILD":
                    seen.add(f[0])
                    INCL_BUILDS[f[0]] += 1
    init._stage_wrapped = True
    M.ModelBase.__init__ = init


def reset():
    for d in (INCL, EXCL, CALLS, BUILD_N, BUILD_T, ONSTACK, INCL_BUILDS):
        d.clear()


def snapshot():
    return dict(incl=dict(INCL), excl=dict(EXCL), calls=dict(CALLS), build_n=dict(BUILD_N), build_t=dict(BUILD_T), incl_builds=dict(INCL_BUILDS))


def report(total=None, title=""):
    print("=== %s" % title)
    names = sorted(set(INCL) | set(BUILD_N), key=lambda n: -INCL.get(n, 0))
    print("%-34s %6s %9s %9s %7s %8s %8s" % ("stage", "calls", "incl s", "excl s", "builds", "bld s", "ms/bld"))
    for n in names:
        if n == "BUILD":
            continue
        print("%-34s %6d %9.2f %9.2f %7d %8.2f %8.0f" % (n, CALLS.get(n, 0), INCL.get(n, 0), EXCL.get(n, 0), INCL_BUILDS.get(n, 0), BUILD_T.get(n, 0),
                                                         1000 * BUILD_T[n] / BUILD_N[n] if BUILD_N.get(n) else 0))
    print("builds total %d, %.2f s (%.0f ms each); excl of BUILD (model proper) %.2f s" % (CALLS.get("BUILD", 0), INCL.get("BUILD", 0), 1000 * INCL.get("BUILD", 0) / max(1, CALLS.get("BUILD", 0)), EXCL.get("BUILD", 0)))
    print("builds by innermost stage:", {k: v for k, v in sorted(BUILD_N.items(), key=lambda kv: -kv[1])})
    if total:
        print("wall %.2f s" % total)
