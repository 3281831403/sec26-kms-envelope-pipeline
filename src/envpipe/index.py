"""Lookup structures over admitted records.

Postings are filed under ``key_id`` and each posting list is placed in the
canonical answer order at build time: newest epoch first, then smallest intake
id as the tie breaker (the same ``(-epoch, id)`` order the condition oracle
uses after filtering).  A condition walk therefore reads candidates directly in
answer order and may stop as soon as it has collected its limit, which keeps
query cost proportional to the rows actually inspected rather than the whole
ledger.

Serialisation is a compact, deterministic columnar JSON envelope: key and body
vocabularies are interned and every record becomes five plain integers.  No
wall clock, random value or indentation varies between exports, so exporting
the same index twice yields byte-identical output and
``serialize(deserialize(data)) == data``.  Restore rebuilds posting lists in
the same answer order, so checks answered from a restored payload are identical
to those answered from the live index.

One unit is charged per record filed.
"""

from __future__ import annotations

import json

from . import ENTITY_KEY, PHASES, PHASE_KEY, Meter

_MAGIC = "ENV2"


def rank_of(name):
    """Numeric rank for a state name; unknown names sort with the lowest one."""
    return {phase: position for position, phase in enumerate(PHASES)}.get(name, 0)


def _answer_order(records):
    """Sort key for a record id: newest epoch first, id tie break ascending."""
    return lambda record_id: (-records[record_id]["epoch"], record_id)


def build(records, meter=None):
    """Build the lookup structures; one unit is charged per record filed."""
    meter = meter if meter is not None else Meter()
    records = list(records)
    postings = {}
    for record in records:
        meter.charge(1)
        postings.setdefault(record[ENTITY_KEY], []).append(record["id"])
    order_key = _answer_order(records)
    for ids in postings.values():
        ids.sort(key=order_key)
    return {
        "records": records,
        "postings": postings,
        "vocab": sorted(postings),
    }


def _canonical_payload(index):
    """Build the deterministic columnar payload for an index."""
    records = index["records"]
    keys = sorted({record[ENTITY_KEY] for record in records})
    bodies = sorted({record["body"] for record in records})
    key_index = {name: position for position, name in enumerate(keys)}
    body_index = {text: position for position, text in enumerate(bodies)}
    phase_index = {name: position for position, name in enumerate(PHASES)}
    columns = [
        [
            int(record["epoch"]),
            key_index[record[ENTITY_KEY]],
            int(record["wrapped"]),
            phase_index[record[PHASE_KEY]],
            body_index[record["body"]],
        ]
        for record in records
    ]
    return {
        "m": _MAGIC,
        "k": keys,
        "p": list(PHASES),
        "b": bodies,
        "r": columns,
    }


def serialize(index):
    """Write the index out as compact, deterministic bytes."""
    payload = _canonical_payload(index)
    return json.dumps(
        payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False
    ).encode("utf-8")


def _reject(message):
    raise ValueError("unknown envelope payload: %s" % message)


def deserialize(data):
    """Rebuild a query-ready index from :func:`serialize` output.

    The envelope is validated structurally and every column index is checked
    against its vocabulary; malformed input raises :class:`ValueError`.
    """
    if isinstance(data, (bytes, bytearray)):
        try:
            text = bytes(data).decode("utf-8")
        except UnicodeDecodeError as exc:
            _reject("invalid utf-8")
    elif isinstance(data, str):
        text = data
    else:
        _reject("unsupported payload type")

    try:
        payload = json.loads(text)
    except (ValueError, TypeError) as exc:
        _reject("invalid json")

    if not isinstance(payload, dict) or payload.get("m") != _MAGIC:
        _reject("bad magic")
    keys = payload.get("k")
    phases = payload.get("p")
    bodies = payload.get("b")
    columns = payload.get("r")
    if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
        _reject("bad key vocabulary")
    if not isinstance(phases, list) or phases != list(PHASES):
        _reject("bad phase vocabulary")
    if not isinstance(bodies, list) or not all(isinstance(b, str) for b in bodies):
        _reject("bad body vocabulary")
    if not isinstance(columns, list):
        _reject("bad record columns")

    records = []
    for position, column in enumerate(columns):
        if not isinstance(column, list) or len(column) != 5:
            _reject("bad record column %d" % position)
        epoch, key_id, wrapped, phase_id, body_id = column
        if not all(
            isinstance(value, int) and not isinstance(value, bool)
            for value in (epoch, key_id, wrapped, phase_id, body_id)
        ):
            _reject("non-integer column %d" % position)
        if not 1600000000 <= epoch <= 1900000000:
            _reject("epoch out of range %d" % position)
        if not 0 <= key_id < len(keys):
            _reject("key index out of range %d" % position)
        if not 1 <= wrapped <= 999999:
            _reject("wrapped out of range %d" % position)
        if not 0 <= phase_id < len(PHASES):
            _reject("phase index out of range %d" % position)
        if not 0 <= body_id < len(bodies):
            _reject("body index out of range %d" % position)
        records.append(
            {
                "id": position,
                "epoch": epoch,
                ENTITY_KEY: keys[key_id],
                "wrapped": wrapped,
                PHASE_KEY: PHASES[phase_id],
                "body": bodies[body_id],
            }
        )
    return build(records)
