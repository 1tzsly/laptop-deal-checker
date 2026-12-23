"""Strict lookup from an exact manufacturer reference to its fixed specs.

``data/reference/model_specs.csv`` lists a spec for a reference only when every
unit sold under that reference has it; anything that varies is left blank. The
reference must appear in the ad exactly: there is no fuzzy matching.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import lru_cache

from src.config import MODEL_SPECS_CSV


@dataclass(frozen=True, slots=True)
class SkuSpecs:
    sku: str
    model: str
    gpu: str
    screen_size: float | None


@lru_cache(maxsize=1)
def load_sku_table() -> dict[str, SkuSpecs]:
    table: dict[str, SkuSpecs] = {}
    with MODEL_SPECS_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            sku = row["sku"].strip().lower()
            if sku in table:
                raise ValueError(f"{MODEL_SPECS_CSV}: duplicate reference {sku!r}")
            table[sku] = SkuSpecs(
                sku=sku,
                model=row["model"].strip(),
                gpu=row["gpu"].strip(),
                screen_size=float(row["screen_size"]) if row["screen_size"].strip() else None,
            )
    return table


def find_sku_specs(folded_text: str) -> SkuSpecs | None:
    """Specs for the single known reference in the text, if there is exactly one."""
    table = load_sku_table()
    hits = {t for t in re.findall(r"[a-z0-9]+", folded_text) if t in table}
    # "A13VF" and "A13VFK" describe the same GPU tier; keep the longer reference.
    hits = {h for h in hits if not any(o != h and o.startswith(h) for o in hits)}
    return table[hits.pop()] if len(hits) == 1 else None
