"""Finds the used ads a laptop can fairly be compared with."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from src.compare.adjust import adjustment
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.extract.cpu import is_exact_cpu
from src.models import UNKNOWN, CleanAd, LaptopSpecs, condition_band


class MatchLevel(StrEnum):
    EXACT = "model+gpu+cpu"
    GPU_CPU = "gpu+cpu"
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


def used_market(
    ads: Iterable[CleanAd], parts: PartsPriceTable, settings: Settings
) -> list[UsedAd]:
    """Every used ad, shop and private alike. Brand-new and sealed ads are left out."""
    market: list[UsedAd] = []
    for ad in ads:
        if ad.is_new:
            continue
        change = adjustment(ad.specs, parts, settings)
        market.append(UsedAd(ad, ad.price + change.total_dh, not change.notes))
    return market


def find_match(specs: LaptopSpecs, market: Iterable[UsedAd], settings: Settings) -> Match:
    market = list(market)
    exact, pair = exact_key(specs), gpu_cpu_key(specs)
    same_model = tuple(u for u in market if exact and exact_key(u.ad.specs) == exact)
    same_chips = tuple(u for u in market if pair and gpu_cpu_key(u.ad.specs) == pair)
    counts = ((MatchLevel.EXACT, len(same_model)), (MatchLevel.GPU_CPU, len(same_chips)))
    if len(same_model) >= settings.min_comparables:
        return Match(MatchLevel.EXACT, same_model, counts)
    if len(same_chips) >= settings.min_comparables:
        return Match(MatchLevel.GPU_CPU, same_chips, counts)
    return Match(MatchLevel.NONE, (), counts)
