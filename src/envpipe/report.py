"""Run summary.

The summary is the operator-facing ledger of one run: intake truth (accepted
and rejected counts plus itemised reason counters), the shape of the admitted
set (record count, distinct envelope keys and the largest wrapped byte count),
the request/hit tallies and the cache accounting, and the contract version.

The report carries exactly the eleven contracted columns and every value is a
plain JSON type with no clock or randomness, so rendering the same state twice
produces byte-identical text and two builds over one identical batch render the
same summary text.
"""

from __future__ import annotations

import json

from . import VERSION
from .ingest import REASON_CODES

#: The exact eleven summary columns the public contract pins.
REPORT_FIELDS = (
    "accepted",
    "rejected",
    "reject_reasons",
    "records",
    "keys",
    "largest_wrapped",
    "requests",
    "hits",
    "cache_hits",
    "cache_misses",
    "version",
)


def build(state):
    """Collect the counters for a run; pure and side-effect free."""
    stats = state["stats"]
    index = state["index"]
    records = index.get("records", [])
    reasons = stats.get("reject_reasons", {})
    cache_stats = state["cache"].stats()
    return {
        "accepted": int(stats.get("accepted", 0)),
        "rejected": int(stats.get("rejected", 0)),
        "reject_reasons": {
            code: int(reasons.get(code, 0)) for code in REASON_CODES
        },
        "records": len(records),
        "keys": list(index.get("vocab") or sorted(index.get("postings", {}))),
        "largest_wrapped": max(
            (int(record["wrapped"]) for record in records), default=0
        ),
        "requests": int(stats.get("requests", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats.get("hits", 0)),
        "cache_misses": int(cache_stats.get("misses", 0)),
        "version": VERSION,
    }


def render(report):
    """Render a summary as canonical, deterministic JSON text."""
    return json.dumps(report, indent=1, ensure_ascii=False)
