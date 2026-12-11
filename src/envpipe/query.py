"""Condition checks and hit assembly.

A condition carries exactly four fields: ``key_id``, ``min_state``, ``since``
and ``limit``.  Every part is validated before any index, cache or meter work
starts; a refused condition returns ``(False, reason)`` and the wiring layer
turns it into ``{"ok": False, ...}`` without moving a counter.

Answers follow the documented oracle order: candidates matching the entity,
state floor and epoch window are ordered newest epoch first (intake id breaks
ties) and the requested limit is taken *after* filtering.  The index postings
are already kept in that order, so one walk over the posting list collects the
answer and stops once the limit is reached.  The cache key covers the whole
condition and stores an immutable id tuple; every read builds fresh hit
dictionaries, so caller mutation cannot leak back into the store.

Unit accounting: one unit is charged for every posting candidate examined on a
cache miss; a cached answer costs no walk.
"""

from __future__ import annotations

import re

from . import ENTITY_KEY, FLOOR_KEY, LIMIT_MAX, PHASES, POSITIONAL, RANK, Meter

_ENTITY_RE = re.compile(r"[a-z][a-z0-9._-]{2,31}\Z")
_CONDITION_FIELDS = frozenset((ENTITY_KEY, FLOOR_KEY, "since", "limit"))


def _plain_int(value):
    """A genuine int; ``bool`` is an int subclass but is not a plain integer."""
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a condition.

    The contract is strict: a mapping with exactly the four documented fields,
    a grammar-valid entity, a known state floor, a plain-integer epoch and a
    plain-integer limit in ``[1, LIMIT_MAX]``.
    """
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if frozenset(spec.keys()) != _CONDITION_FIELDS:
        return False, "bad_fields"

    entity = spec[ENTITY_KEY]
    if not isinstance(entity, str) or not _ENTITY_RE.match(entity):
        return False, "bad_key"

    floor = spec[FLOOR_KEY]
    if not isinstance(floor, str) or floor not in RANK:
        return False, "bad_state"

    since = spec["since"]
    if not _plain_int(since):
        return False, "bad_since"

    limit = spec["limit"]
    if not _plain_int(limit) or limit < 1 or limit > LIMIT_MAX:
        return False, "bad_limit"

    return True, ""


def cache_key(spec):
    """Hashable, value-only key covering the whole condition."""
    return (
        spec[ENTITY_KEY],
        spec[FLOOR_KEY],
        spec["since"],
        spec["limit"],
    )


def _hit(record):
    """Build a fresh caller-visible hit from a record."""
    return {name: record[name] for name in POSITIONAL}


def run(index, cache, spec, meter=None):
    """Assemble the hits for an already validated condition.

    Returns a fresh list of hit dictionaries in the exact oracle order.
    """
    meter = meter if meter is not None else Meter()
    key = cache_key(spec)
    cached = cache.get(key)
    if cached is not None:
        ids = cached
    else:
        floor_rank = RANK[spec[FLOOR_KEY]]
        since = spec["since"]
        limit = spec["limit"]
        ids = []
        records = index["records"]
        # Postings are sorted by (-epoch, id), i.e. the answer order.
        for record_id in index["postings"].get(spec[ENTITY_KEY], ()):
            meter.charge(1)
            record = records[record_id]
            if RANK[record["state"]] < floor_rank:
                continue
            if record["epoch"] < since:
                continue
            ids.append(record_id)
            if len(ids) >= limit:
                break
        ids = tuple(ids)
        cache.put(key, ids)
    return [_hit(index["records"][record_id]) for record_id in ids]
