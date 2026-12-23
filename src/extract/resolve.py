"""Turns what the title says and what the description says into one value.

The rule everywhere: never choose between two contradicting statements. If the
title and description disagree, the value is ``"unknown"`` and the disagreement
is reported. A vaguer statement ("i7") does not contradict a precise one
("i7-12700H"); the precise one wins.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from src.models import UNKNOWN, Unknown


@dataclass(frozen=True, slots=True)
class Extraction[T]:
    value: T | Unknown
    conflict: str | None = None


def _never[T](_vague: T, _precise: T) -> bool:
    return False


def _most_precise[T](values: Iterable[T], refines: Callable[[T, T], bool]) -> list[T]:
    unique = list(dict.fromkeys(values))
    return [v for v in unique if not any(w != v and refines(v, w) for w in unique)]


def resolve[T](
    field: str,
    title: Iterable[T],
    description: Iterable[T],
    refines: Callable[[T, T], bool] = _never,
) -> Extraction[T]:
    """``refines(vague, precise)`` says whether ``precise`` merely adds detail."""
    in_title = _most_precise(title, refines)
    in_description = _most_precise(description, refines)
    merged = _most_precise([*in_title, *in_description], refines)
    if not merged:
        return Extraction(UNKNOWN)
    if len(merged) == 1:
        return Extraction(merged[0])
    # One side mentions several values and the other settles which one is meant.
    for settled, other in ((in_title, in_description), (in_description, in_title)):
        if len(settled) == 1 and len(other) > 1:
            agreeing = [v for v in other if v == settled[0] or refines(settled[0], v)]
            if len(agreeing) == 1:
                return Extraction(agreeing[0])
    if in_title and in_description and set(in_title) != set(in_description):
        detail = f"title says {_join(in_title)}, description says {_join(in_description)}"
    else:
        detail = f"ad mentions {_join(merged)}"
    return Extraction(UNKNOWN, f"{field}: {detail}")


def _join[T](values: list[T]) -> str:
    return " / ".join(str(v) for v in values)
