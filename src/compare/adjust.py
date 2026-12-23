"""Brings asking prices to a common 16 GB RAM + 512 GB SSD configuration."""

from __future__ import annotations

from dataclasses import dataclass

from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.models import UNKNOWN, LaptopSpecs


@dataclass(frozen=True, slots=True)
class PriceAdjustment:
    """What to add to the asking price. Negative when the laptop has extra parts."""

    ram_dh: int
    storage_dh: int
    notes: tuple[str, ...] = ()

    @property
    def total_dh(self) -> int:
        return self.ram_dh + self.storage_dh


def adjustment(specs: LaptopSpecs, parts: PartsPriceTable, settings: Settings) -> PriceAdjustment:
    notes: list[str] = []

    if specs.ram_gb == UNKNOWN:
        ram = 0
        notes.append("RAM unknown: not adjusted")
    else:
        ram = _difference("ram", specs.ram_gb, settings.baseline_ram_gb, parts, notes)

    if specs.storage_type == "hdd":
        # No SSD at all: reaching the baseline means buying the whole drive.
        storage = _difference("ssd", 0, settings.baseline_storage_gb, parts, notes)
    elif specs.storage_type == UNKNOWN or specs.storage_gb == UNKNOWN:
        storage = 0
        notes.append("SSD size not stated: storage not adjusted")
    else:
        storage = _difference("ssd", specs.storage_gb, settings.baseline_storage_gb, parts, notes)
    return PriceAdjustment(ram, storage, tuple(notes))


def _difference(
    component: str, has_gb: int, baseline_gb: int, parts: PartsPriceTable, notes: list[str]
) -> int:
    """Shop price difference, never more than the shop would charge for the upgrade."""
    if has_gb == baseline_gb:
        return 0
    small, large = sorted((has_gb, baseline_gb))
    small_cost, large_cost = parts.cost(component, small), parts.cost(component, large)
    upgrade = parts.upgrade_cost(component, small, large)
    if small_cost is None or large_cost is None or upgrade is None:
        notes.append(f"no shop price for {has_gb} GB {component.upper()}: not adjusted")
        return 0
    value = round(max(0.0, min(large_cost - small_cost, upgrade)))
    return value if has_gb < baseline_gb else -value
