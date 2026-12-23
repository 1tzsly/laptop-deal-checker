"""Quartiles, defined once so that Python, Spark and PostgreSQL agree.

Linear interpolation between closest ranks: the definition used by Spark's
``percentile`` and PostgreSQL's ``percentile_cont``. Prices are whole dirhams, so
the results are exact multiples of 0.25 and can be compared with ``==``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PriceStats:
    count: int
    q1: float
    median: float
    q3: float

    @property
    def iqr(self) -> float:
        return self.q3 - self.q1


def percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        raise ValueError("percentile of an empty list")
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low, high = math.floor(position), math.ceil(position)
    if low == high:
        return float(ordered[low])
    return (high - position) * ordered[low] + (position - low) * ordered[high]


def median(values: Sequence[float]) -> float:
    return percentile(values, 0.5)


def price_stats(prices: Sequence[float]) -> PriceStats:
    return PriceStats(
        count=len(prices),
        q1=percentile(prices, 0.25),
        median=percentile(prices, 0.5),
        q3=percentile(prices, 0.75),
    )
