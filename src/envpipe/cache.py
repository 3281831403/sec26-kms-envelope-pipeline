"""Bounded store for assembled answer id tuples.

The store is keyed by the whole condition (entity, state floor, since and
limit), so two conditions that share an entity and a limit but differ in floor
or epoch window can never alias.  When the resident count reaches the capacity a
new key evicts the oldest resident (FIFO); capacity ``0`` keeps the store empty
while every lookup still counts as a miss, which keeps answers correct at every
requested retention size.

Values are immutable tuples of record ids; :mod:`envpipe.query` assembles fresh
hit dictionaries on every read, so a caller mutating a returned list or its
entries can never reach the store or a later answer.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = int(capacity)
        self._data = {}
        self._order = []
        self.hits = 0
        self.misses = 0

    def get(self, key):
        if key in self._data:
            self.hits += 1
            return self._data[key]
        self.misses += 1
        return None

    def put(self, key, value):
        if self.capacity <= 0:
            return
        if key not in self._data:
            if len(self._data) >= self.capacity:
                oldest = self._order.pop(0)
                self._data.pop(oldest, None)
            self._order.append(key)
        self._data[key] = value

    def stats(self):
        return {
            "hits": self.hits,
            "misses": self.misses,
            "size": len(self._data),
        }

    def keys(self):
        return sorted(self._data, key=repr)
