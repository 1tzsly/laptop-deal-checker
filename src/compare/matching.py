"""Finds the used ads a laptop can fairly be compared with."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from src.compare.adjust import adjustment
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.extract.cpu import cpu_family, is_exact_cpu
from src.models import UNKNOWN, CleanAd, Condition, LaptopSpecs, condition_band


class MatchLevel(StrEnum):
    EXACT = "model+gpu+cpu"
    GPU_CPU = "gpu+cpu"
    FAMILY = "gpu+cpu family"  # rough: same CPU family and generation only
    NONE = "none"


@dataclass(frozen=True, slots=True)
class UsedAd:
    """A used ad with its price already brought to the baseline configuration."""

    ad: CleanAd
    adjusted_price: int
    fully_adjusted: bool


@dataclass(frozen=True, slots=True)
class Match:
    level: MatchLevel
    ads: tuple[UsedAd, ...]
    counts: tuple[tuple[MatchLevel, int], ...]


type ExactKey = tuple[str, str, str, str]
type GpuCpuKey = tuple[str, str]


def exact_key(specs: LaptopSpecs) -> ExactKey | None:
    pair = gpu_cpu_key(specs)
    if pair is None or specs.model == UNKNOWN:
        return None
    return (specs.model, *pair, str(condition_band(specs.condition)))


def gpu_cpu_key(specs: LaptopSpecs) -> GpuCpuKey | None:
    """Needs a full CPU part number: "i7" spans ten generations."""
    if specs.gpu == UNKNOWN or not is_exact_cpu(specs.cpu):
        return None
    return (specs.gpu, specs.cpu)


def family_key(specs: LaptopSpecs) -> GpuCpuKey | None:
    """Needs the CPU generation: a full part number or "i7 12th gen"."""
    family = cpu_family(specs.cpu)
    if specs.gpu == UNKNOWN or family is None:
        return None
    return (specs.gpu, family)


def used_market(
    ads: Iterable[CleanAd], parts: PartsPriceTable, settings: Settings
) -> list[UsedAd]:
    """Every used laptop in working order, shop and private alike.

    New and sealed ones are left out. So are damaged ones: the price of a laptop with a
    broken screen says nothing about the price of one that works.
    """
    market: list[UsedAd] = []
    for ad in ads:
        if ad.is_new or ad.specs.condition == Condition.DAMAGED:
            continue
        change = adjustment(ad.specs, parts, settings)
        market.append(UsedAd(ad, ad.price + change.total_dh, not change.notes))
    return market


def find_match(specs: LaptopSpecs, market: Iterable[UsedAd], settings: Settings) -> Match:
    """The narrowest level with enough ads, from the same model to the same CPU family."""
    market = list(market)
    levels = (
        (MatchLevel.EXACT, exact_key),
        (MatchLevel.GPU_CPU, gpu_cpu_key),
        (MatchLevel.FAMILY, family_key),
    )
    found = []
    for level, key_of in levels:
        key = key_of(specs)
        ads = tuple(u for u in market if key and key_of(u.ad.specs) == key)
        found.append((level, ads))
    counts = tuple((level, len(ads)) for level, ads in found)
    for level, ads in found:
        if len(ads) >= settings.min_comparables:
            return Match(level, ads, counts)
    return Match(MatchLevel.NONE, (), counts)
