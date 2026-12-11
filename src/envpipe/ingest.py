"""Intake for one semicolon separated line per envelope event.

Each line carries five segments: ``epoch;key_id;wrapped;state;body``.  A line is
admitted only when every segment satisfies the documented contract; anything
else is refused under exactly one short reason code so the summary can itemise
why a batch lost records.  A refused line never becomes a record and leaves no
trace in the index, the cache or the counters.

The acceptance order is the line order: admitted records receive sequential
``id`` values starting at 0.  Whitespace runs inside the body are collapsed and
the collapsed text is stored, matching the canonical form used by the oracle.

Each examined line costs one meter unit; an admitted record is additionally
charged one unit while its fields are validated (the index stage charges one
more unit per filed record).
"""

from __future__ import annotations

import re

from . import ENTITY_KEY, Meter, PHASES

DELIM = ";"
FIELDS = 5
EPOCH_MIN = 1600000000
EPOCH_MAX = 1900000000
BODY_MAX = 160
EXTRA_MIN = 1
EXTRA_MAX = 999999

EPOCH_RE = re.compile(r"[0-9]{10}\Z")
ENTITY_RE = re.compile(r"[a-z][a-z0-9._-]{2,31}\Z")
EXTRA_RE = re.compile(r"[1-9][0-9]{0,5}\Z")

# Canonical refusal codes, in validation order.  The summary always carries
# every code so two batches render the same reason shape.
REASON_CODES = (
    "bad_fields",
    "bad_epoch",
    "bad_entity",
    "bad_wrapped",
    "bad_state",
    "bad_body",
)


def normalise(text):
    """Collapse runs of whitespace inside a text field."""
    return " ".join(text.split())


def _classify(line):
    """Validate one raw line.

    Returns ``(record_dict, None)`` for an admitted line or
    ``(None, reason_code)`` for a refused one.  ``id`` is assigned by the
    caller so it stays the acceptance ordinal.
    """
    if not isinstance(line, str):
        return None, "bad_fields"
    text = line.strip()
    parts = text.split(DELIM)
    if len(parts) != FIELDS:
        return None, "bad_fields"

    epoch_text, key_id, wrapped_text, state, body = parts

    if not EPOCH_RE.match(epoch_text):
        return None, "bad_epoch"
    epoch = int(epoch_text)
    if not EPOCH_MIN <= epoch <= EPOCH_MAX:
        return None, "bad_epoch"

    if not ENTITY_RE.match(key_id):
        return None, "bad_entity"

    if not EXTRA_RE.match(wrapped_text):
        return None, "bad_wrapped"
    wrapped = int(wrapped_text)
    if not EXTRA_MIN <= wrapped <= EXTRA_MAX:
        return None, "bad_wrapped"

    if state not in PHASES:
        return None, "bad_state"

    body_text = normalise(body)
    if not body_text or len(body_text) > BODY_MAX:
        return None, "bad_body"

    return (
        {
            "epoch": epoch,
            ENTITY_KEY: key_id,
            "wrapped": wrapped,
            "state": state,
            "body": body_text,
        },
        None,
    )


def parse_lines(lines, meter=None):
    """Split raw lines into validated records.

    Returns ``(records, reasons)`` where ``reasons`` maps every canonical code
    to the number of lines dropped for it; the counts sum to the number of
    refused lines.  Record ids are acceptance ordinals starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {code: 0 for code in REASON_CODES}
    for line in lines:
        meter.charge(1)
        record, reason = _classify(line)
        if reason is not None:
            reasons[reason] += 1
            continue
        record["id"] = len(records)
        records.append(record)
    return records, reasons
