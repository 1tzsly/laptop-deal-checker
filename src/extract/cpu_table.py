"""CPUs an ad leaves out, from ``data/reference/model_cpus.csv``.

Each row lists the CPUs the maker sold with one model and GPU, with the pages that
say so. ``full_list`` is ``yes`` only when those pages are the maker's complete list
of CPUs, not a handful of configurations.

- One CPU on a complete list: it is filled in, with ``cpu_source`` set to ``"table"``.
- Anything else: the CPUs go to ``likely_cpus``. ``cpu`` keeps what the ad says, and
  likely CPUs are never used to match ads.

A row with a ``reference`` ("A13VE") applies only to ads that give that reference.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from src.config import MODEL_CPUS_CSV
from src.extract.cpu import cpu_refines, extract_cpu, is_exact_cpu
from src.models import UNKNOWN, CpuSource, LaptopSpecs
from src.normalize import fold


@dataclass(frozen=True, slots=True)
class CpuRow:
    reference: str
    model: str
    gpu: str
    cpus: tuple[str, ...]
    full_list: bool
    sources: tuple[str, ...]


def read_cpu_table(path: Path) -> list[CpuRow]:
    rows: list[CpuRow] = []
    seen: set[tuple[str, str, str]] = set()
    with path.open(encoding="utf-8", newline="") as handle:
        for line, raw in enumerate(csv.DictReader(handle), start=2):
            row = CpuRow(
                reference=raw["reference"].strip().lower(),
                model=raw["model"].strip(),
                gpu=raw["gpu"].strip(),
                cpus=tuple(cpu.strip() for cpu in raw["cpus"].split(";")),
                full_list=raw["full_list"].strip() == "yes",
                sources=tuple(raw["sources"].split()),
            )
            key = (row.reference, row.model, row.gpu)
            if key in seen:
                raise ValueError(f"{path}:{line}: duplicate row for {key}")
            seen.add(key)
            if not row.model or not row.gpu:
                raise ValueError(f"{path}:{line}: model and gpu are required")
            if raw["full_list"].strip() not in ("yes", "no"):
                raise ValueError(f"{path}:{line}: full_list must be yes or no")
            for cpu in row.cpus:
                if not is_exact_cpu(cpu) or extract_cpu(cpu).value != cpu:
                    raise ValueError(f"{path}:{line}: {cpu!r} is not a full CPU name")
            if not row.sources or not all(s.startswith("https://") for s in row.sources):
                raise ValueError(f"{path}:{line}: every row needs a source link")
            rows.append(row)
    return rows


@lru_cache(maxsize=1)
def _table() -> tuple[CpuRow, ...]:
    return tuple(read_cpu_table(MODEL_CPUS_CSV))


def complete_cpu(specs: LaptopSpecs, text: str, table: tuple[CpuRow, ...] | None = None) -> LaptopSpecs:
    """``specs`` with a missing CPU filled in, or with its likely CPUs listed."""
    disputed = any(conflict.startswith("cpu:") for conflict in specs.conflicts)
    if is_exact_cpu(specs.cpu) or disputed or UNKNOWN in (specs.model, specs.gpu):
        return specs
    row = _find(specs, text, _table() if table is None else table)
    if row is None:
        return specs
    # "i7" in the ad rules out the i5 versions.
    cpus = tuple(c for c in row.cpus if specs.cpu == UNKNOWN or cpu_refines(specs.cpu, c))
    if row.full_list and len(row.cpus) == 1 and cpus:
        return replace(specs, cpu=cpus[0], cpu_source=CpuSource.TABLE)
    return replace(specs, likely_cpus=cpus)


def _find(specs: LaptopSpecs, text: str, table: tuple[CpuRow, ...]) -> CpuRow | None:
    words = set(re.findall(r"[a-z0-9]+", fold(text)))
    rows = [r for r in table if (r.model, r.gpu) == (specs.model, specs.gpu)]
    by_reference = [r for r in rows if r.reference in words]
    if by_reference:
        return by_reference[0] if len(by_reference) == 1 else None
    return next((r for r in rows if not r.reference), None)
