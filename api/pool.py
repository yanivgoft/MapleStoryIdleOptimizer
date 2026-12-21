"""The shared per-character pool (2026-12-21, KNOWN_GAPS "Shared character pool"): ONE place where the Stat values tab, the Cubes tab, Equipment compare and Artifact potentials
find the character's stat rows, so a character is calculated once however many tabs ask.

Why: every tab used to run its own ``engine.sensitivity`` build of the same ``stats`` part (the Stat values stream, ``/cubes/prepare``, the first Equipment compare / potentials call of a
character), each with its own baseline search, each taking 6 - 20 s on FP Mage behind a plain spinner.  The rows are a deterministic function of (class, cleaned inputs, Max MP % lines of
the Cubes tab) and nothing else: the artifact stars / potential lines / companion levels the other tabs add do not move a single stat row (``tests/golden/test_pool.py`` pins it).

What it holds: per CHARACTER (class + cleaned inputs without ``engine.common.memokey.NON_MODEL_KEYS``) one ``Flight`` per Max MP % total (the only extra the stats rows read): the stats part
of the Stat values table as it is PRODUCED - header, rows as they arrive, the finished part.

* single flight: the first request that needs the rows becomes the PRODUCER (it runs ``engine.sensitivity.run_iter`` in its own worker thread and publishes into the flight); everybody else
  - another stream, a plain call, ``/cubes/prepare``, the pricing of a cube row, an Equipment compare - FOLLOWS: it gets the rows that are there, waits for the rest, never starts a second copy;
* a finished flight stays for the TTL (``MSI_POOL_TTL_S``), bounded in entries (``MSI_POOL_ENTRIES``) and per character (``PER_CHARACTER`` Max MP % variants), same policy as the other caches;
* a producer whose client went away keeps going while somebody follows (the rows are worth finishing) and stops before its next row otherwise (the old cancel behaviour); a producer that
  stopped for nobody leaves its flight ABORTED and the next follower takes the production over (``FlightAborted`` -> claim again);
* ``MSI_POOL_ENTRIES=0`` disables the pool: every request is its own producer of a private flight (= the old per-endpoint behaviour; the A/B tests use it).

Only STATS rows are shared: they are what every tab needs and the one expensive thing.  The artifact ranking / companions / summon-time / CDR parts stay per request (cheap, and each depends on
its own extras); the Sensitivity result cache (``app.state.sens_cache``) is untouched and still answers a repeated identical request at once.
"""
import threading
import time
from collections import OrderedDict

from engine.common.memokey import NON_MODEL_KEYS

from .cache import TTLCache, cache_key

MP_KEY = "mp_pct_potentials"          # the Cubes tab's Max MP % lines (a hidden request key): the only extra that moves stats rows (the two MP rows)
PER_CHARACTER = 4                     # Max MP % variants of one character kept (the user edits the Cubes lines: each total is another flight)
RUNNING, DONE, FAILED, ABORTED = "running", "done", "failed", "aborted"
POLL_S = 0.25                         # a waiting follower looks at its cancel event this often


class FlightAborted(Exception):
    """The producer stopped before the part was finished (its client went away and nobody followed): claim the flight again."""


class FlightTimeout(Exception):
    """A follower waited longer than the pool's cap (a stuck producer)."""


class FlightCancelled(Exception):
    """The WAITING request itself was cancelled (its stream's client went away)."""


def normalize_mp(value):
    """Max MP % total of the gear's lines as a float key (absent / None / 0 = 0.0)."""
    return float(value or 0.0)


def character_inputs(clean):
    """The cleaned inputs of the character: ``clean`` without the keys that only the Sensitivity / Cubes layers read."""
    return {k: v for k, v in clean.items() if k not in NON_MODEL_KEYS}


def stats_inputs(clean, mp):
    """The engine inputs of the pooled stats build: the character plus its Max MP % total (only when there is one: the engine reads an absent key as 0)."""
    inputs = character_inputs(clean)
    mp = normalize_mp(mp)
    if mp:
        inputs[MP_KEY] = mp
    return inputs


class Flight:
    """The stats part of one character as it is produced (see the module docstring).  Producer methods: ``set_header`` / ``add_row`` / ``finish`` / ``fail`` / ``abort``; consumers:
    ``wait_header`` / ``follow`` / ``result`` (all blocking, with an optional cancel event and the pool's time cap)."""

    def __init__(self, wait_cap_s=None, on_done=None):
        self.cond = threading.Condition()
        self.state = RUNNING
        self.header = None            # the engine's ``base`` payload (the top-level fields of a sensitivity result, plus ``t``)
        self.rows = []                # [(index, key, row)] in arrival order while running (dropped when the part is done: the part has them)
        self.part = None              # the finished ``stats`` part exactly as ``run`` returns it
        self.error = None
        self.followers = 0            # requests waiting on this flight (a producer whose client left goes on while > 0)
        self.wait_cap_s = wait_cap_s
        self.on_done = on_done
        self.started = time.monotonic()

    # ---- producer ----
    def set_header(self, header):
        with self.cond:
            self.header = header
            self.cond.notify_all()

    def add_row(self, index, key, row):
        with self.cond:
            if self.state == RUNNING:
                self.rows.append((index, key, row))
                self.cond.notify_all()

    def finish(self, part):
        with self.cond:
            if self.state != RUNNING:
                return
            self.part, self.rows, self.state = part, None, DONE
            self.cond.notify_all()
        if self.on_done is not None:
            self.on_done()

    def fail(self, exc):
        with self.cond:
            if self.state == RUNNING:
                self.error, self.state = exc, FAILED
                self.cond.notify_all()

    def abort(self):
        with self.cond:
            if self.state == RUNNING:
                self.state = ABORTED
                self.cond.notify_all()

    @property
    def shared(self):
        """Is anybody following (the producer then finishes the rows although its own client has gone)?"""
        with self.cond:
            return self.followers > 0

    # ---- consumers ----
    def _wait(self, ready, cancel):
        """Block (cond held by the caller) until ``ready()``; raise the flight's outcome, the cap or the cancel."""
        deadline = None if self.wait_cap_s is None else time.monotonic() + self.wait_cap_s
        while True:
            if cancel is not None and cancel.is_set():
                raise FlightCancelled()
            found = ready()
            if found is not None:
                return found
            if self.state == FAILED:
                raise self.error if isinstance(self.error, NotImplementedError) else RuntimeError("the stat values of this character failed")
            if self.state == ABORTED:
                raise FlightAborted()
            left = POLL_S if deadline is None else min(POLL_S, deadline - time.monotonic())
            if left <= 0:
                raise FlightTimeout()
            self.cond.wait(left)

    def wait_header(self, cancel=None):
        with self.cond:
            return self._wait(lambda: self.header if self.header is not None else (self.header if self.state == DONE else None), cancel)

    def follow(self, cancel=None):
        """``("row", index, key, row)`` for every row that exists or arrives (a flight that is already DONE has none: its rows are in the part), then ``("part", data)``."""
        with self.cond:
            self.followers += 1
        try:
            i = 0
            while True:
                with self.cond:
                    def ready():
                        if self.rows is not None and i < len(self.rows):
                            return ("row",) + self.rows[i]
                        return ("part", self.part) if self.state == DONE else None
                    item = self._wait(ready, cancel)
                if item[0] == "row":
                    i += 1
                yield item
                if item[0] == "part":
                    return
        finally:
            with self.cond:
                self.followers -= 1

    def result(self, cancel=None):
        """``(header, part)`` of the finished flight (blocks until then)."""
        with self.cond:
            self.followers += 1
            try:
                self._wait(lambda: True if self.state == DONE else None, cancel)
                return self.header, self.part
            finally:
                self.followers -= 1


class CharacterPool:
    """``character key -> {Max MP % total: Flight}`` in a TTL / LRU cache (the module docstring)."""

    def __init__(self, entries=32, ttl_s=600, wait_cap_s=None, clock=time.monotonic):
        self._cache = TTLCache(entries, ttl_s, clock=clock)
        self._lock = threading.Lock()
        self.wait_cap_s = wait_cap_s
        self.started = 0        # flights started = stats builds the pool let through (tests / diagnostics)
        self.joined = 0         # requests that found a running or finished flight instead of starting one

    @property
    def enabled(self):
        return self._cache.enabled

    def __len__(self):
        return len(self._cache)

    @staticmethod
    def character_key(class_id, clean):
        return cache_key("character", class_id, character_inputs(clean))

    def claim(self, class_id, clean, mp=None):
        """``(flight, producer)``: the running / finished flight of this character (``producer`` False: follow it), else a NEW one the caller must produce.  With the pool disabled
        every claim is a private new flight."""
        mp = normalize_mp(clean.get(MP_KEY) if mp is None else mp)
        key = self.character_key(class_id, clean)
        with self._lock:
            flights = self._cache.get(key) if self.enabled else None
            found = None if flights is None else flights.get(mp)
            if found is not None and found.state in (RUNNING, DONE):
                flights.move_to_end(mp)
                self.joined += 1
                return found, False
            if flights is None:
                flights = OrderedDict()

            def refresh():                                                   # a finished flight lives for a whole TTL from its end
                with self._lock:
                    if self._cache.get(key) is flights:
                        self._cache.put(key, flights)
            flight = Flight(self.wait_cap_s, on_done=refresh if self.enabled else None)
            flights[mp] = flight
            flights.move_to_end(mp)
            while len(flights) > PER_CHARACTER:                              # the oldest variant that is not running goes first
                victim = next((m for m, f in flights.items() if f.state != RUNNING and f is not flight), None)
                if victim is None:
                    break
                del flights[victim]
            self._cache.put(key, flights)
            self.started += 1
            return flight, True

    def find(self, class_id, clean, mp=None):
        """The running or finished flight of this character, or None (nothing is started)."""
        mp = normalize_mp(clean.get(MP_KEY) if mp is None else mp)
        flights = self._cache.get(self.character_key(class_id, clean)) if self.enabled else None
        found = None if flights is None else flights.get(mp)
        return found if found is not None and found.state in (RUNNING, DONE) else None

    def peek(self, class_id, clean, mp=None):
        """The finished flight of this character, or None (nothing is started)."""
        mp = normalize_mp(clean.get(MP_KEY) if mp is None else mp)
        flights = self._cache.get(self.character_key(class_id, clean)) if self.enabled else None
        found = None if flights is None else flights.get(mp)
        return found if found is not None and found.state == DONE else None


# ----------------------------------------------------------------------------------------------------------------------------------------------
# producing and following (engine-style events ``(part, kind, payload)``, see engine.sensitivity.run_iter)
# ----------------------------------------------------------------------------------------------------------------------------------------------
def _publish(flight, event):
    part, kind, payload = event
    if kind == "base":
        flight.set_header(payload)
    elif part == "stats" and kind == "row":
        flight.add_row(payload["index"], payload["key"], payload["row"])
    elif part == "stats" and kind == "part":
        flight.finish(payload["data"])


def produce(flight, gen):
    """Drive the engine stream ``gen`` (its parts include ``stats``), publish the baseline header and the stats rows / part into ``flight`` and yield EVERY event unchanged.  A consumer that
    closes the generator (its client went away) does not abandon followers: the remaining rows are still produced while somebody follows; an error fails the flight for its followers."""
    try:
        for event in gen:
            _publish(flight, event)
            yield event
    except GeneratorExit:
        try:
            if flight.shared:
                for event in gen:
                    _publish(flight, event)
                    if not flight.shared:
                        break
        except Exception as exc:                  # noqa: BLE001 - the followers must learn about it
            flight.fail(exc)
        raise
    except BaseException as exc:
        flight.fail(exc)
        raise
    finally:
        flight.abort()                            # (no-op when the part was finished or failed)
        close = getattr(gen, "close", None)
        if close is not None:
            close()


class Counters:
    """Progress counters of ONE request's stream when its events come from several sources (the rows of the other parts are computed here, the stats rows are the pool's): every ``row`` /
    ``part`` event is stamped with ``done`` / ``total`` / ``cost_done`` / ``cost_total`` / ``t`` of the whole request, from the plan's own item costs."""

    def __init__(self, plan, clock=time.perf_counter):
        self.items, self.total, self.cost_total = plan["items"], plan["total"], plan["cost"]
        self.done, self.cost = 0, 0.0
        self.seen = {}                        # part -> row indices counted
        self.t0, self.clock = clock(), clock

    def _stamp(self):
        return dict(done=self.done, total=self.total, cost_done=self.cost, cost_total=self.cost_total, t=round(self.clock() - self.t0, 3))

    def _count(self, part, index):
        seen = self.seen.setdefault(part, set())
        if index not in seen:
            seen.add(index)
            self.done += 1
            self.cost += self.items[part][index]["cost"]

    def row(self, part, index, key, row):
        self._count(part, index)
        return (part, "row", dict(index=index, key=key, row=row, **self._stamp()))

    def part(self, part, data):
        for index in range(len(self.items[part])):            # (a finished flight has no row events: its rows count now)
            self._count(part, index)
        return (part, "part", dict(data=data, **self._stamp()))

    def done_event(self):
        return (None, "done", dict(done=self.total, total=self.total, cost_done=self.cost_total, cost_total=self.cost_total, t=round(self.clock() - self.t0, 3)))


def stats_feed(pool, entry, clean, mp, cancel=None, claimed=None):
    """The stats rows of a character from the pool, whoever makes them: ``("base", header)`` once, ``("row", index, key, row)`` per row (a finished flight has none), ``("part", data)``.
    ``claimed`` = the ``(flight, producer)`` the caller already claimed.  Follows a running / finished flight, produces the rows here when nobody does (``entry.sensitivity_iter(which=
    ["stats"])``) and takes a flight over when its producer stopped for nobody (rows already delivered are not repeated)."""
    seen_rows = set()
    base_sent = False
    while True:
        flight, producer = claimed if claimed is not None else pool.claim(entry.id, clean, mp)
        claimed = None
        if producer:
            inner = produce(flight, entry.sensitivity_iter(stats_inputs(clean, mp), which=["stats"]))
            try:
                for part, kind, payload in inner:
                    if kind == "base" and not base_sent:
                        base_sent = True
                        yield ("base", payload)
                    elif part == "stats" and kind == "row" and payload["index"] not in seen_rows:
                        seen_rows.add(payload["index"])
                        yield ("row", payload["index"], payload["key"], payload["row"])
                    elif part == "stats" and kind == "part":
                        yield ("part", payload["data"])
            finally:
                inner.close()
            return
        try:
            if not base_sent:
                header = flight.wait_header(cancel)
                base_sent = True
                yield ("base", header)
            for item in flight.follow(cancel):
                if item[0] == "row":
                    if item[1] in seen_rows:
                        continue
                    seen_rows.add(item[1])
                yield item
            return
        except FlightAborted:
            continue                                                    # the producer stopped for nobody: take the flight over


def stats_only_events(pool, entry, clean, mp, cancel=None):
    """The engine stream of ``which=["stats"]`` (``plan``, ``base``, ``row`` x n, ``part``, ``done``: what ``entry.sensitivity_iter`` yields) from the pool.  ``/cubes/prepare`` reads it."""
    plan = entry.sensitivity_plan(stats_inputs(clean, mp), ["stats"])
    flight, producer = pool.claim(entry.id, clean, mp)
    if producer:                                                       # nobody has them: the engine's own stream, published as it goes
        yield from produce(flight, entry.sensitivity_iter(stats_inputs(clean, mp), which=["stats"]))
        return
    yield (None, "plan", plan)
    counters = Counters(plan)
    for item in stats_feed(pool, entry, clean, mp, cancel, claimed=(flight, False)):
        if item[0] == "base":
            yield (None, "base", dict(item[1], t=0.0))
        elif item[0] == "row":
            yield counters.row("stats", item[1], item[2], item[3])
        else:
            yield counters.part("stats", item[1])
    yield counters.done_event()


def stats_result(pool, entry, clean, mp, cancel=None):
    """The ``sensitivity`` result of ``which=["stats"]`` (header + ``stats`` part: what ``entry.sensitivity(..., which=["stats"])`` returns), blocking - the pool's, or made here."""
    header = part = None
    for item in stats_feed(pool, entry, clean, mp, cancel):
        if item[0] == "base":
            header = item[1]
        elif item[0] == "part":
            part = item[1]
    return entry.sensitivity_assemble([(None, "base", header), ("stats", "part", dict(data=part))])


def request_events(pool, entry, clean, inputs, which, level, mp, cancel=None):
    """The engine events of a Stat values request (``which`` = parts, None = all) with its ``stats`` part from the pool.  Producer (nobody has the rows): the plain ``run_iter`` stream (cheap
    rows first, as before) whose stats events are published.  Follower of a running / finished flight: ``plan``, ``base``, the OTHER parts computed here (counters renumbered), then the
    stats rows as they arrive, ``done``.  A request without ``stats`` is the plain stream."""
    plan = entry.sensitivity_plan(dict(inputs), which)
    if "stats" not in plan["parts"]:
        yield from entry.sensitivity_iter(inputs, which=which, companion_level=level)
        return
    flight, producer = pool.claim(entry.id, clean, mp)
    if producer:
        yield from produce(flight, entry.sensitivity_iter(inputs, which=which, companion_level=level))
        return
    yield (None, "plan", plan)
    counters = Counters(plan)
    others = [p for p in plan["parts"] if p != "stats"]
    feed = stats_feed(pool, entry, clean, mp, cancel, claimed=(flight, False))
    first = next(feed)                                                   # the baseline: once it exists the searches are memoised and this request's own build below is cheap
    yield (None, "base", dict(first[1], t=0.0))
    if others:
        for part, kind, payload in entry.sensitivity_iter(inputs, which=others, companion_level=level):
            if kind == "row":
                yield counters.row(part, payload["index"], payload["key"], payload["row"])
            elif kind == "part":
                yield counters.part(part, payload["data"])
    for item in feed:
        yield counters.row("stats", item[1], item[2], item[3]) if item[0] == "row" else counters.part("stats", item[1])
    yield counters.done_event()


def request_result(pool, entry, clean, inputs, which, level, mp, cancel=None):
    """The plain (non-streaming) answer of a Stat values request: ``entry.sensitivity(...)``'s result, bit for bit, with the stats part from the pool."""
    events = [e for e in request_events(pool, entry, clean, inputs, which, level, mp, cancel) if e[1] in ("base", "part")]
    return entry.sensitivity_assemble(events)
