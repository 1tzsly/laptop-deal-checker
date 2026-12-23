"""Price statistics for every comparable group, as stored in ``price_stats``."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from src.compare.matching import MatchLevel, UsedAd, exact_key, family_key, gpu_cpu_key
from src.compare.stats import PriceStats, price_stats
from src.models import SellerType


@dataclass(frozen=True, slots=True)
class GroupStats:
    """One group. ``model`` and ``condition_band`` are empty at the two gpu+cpu levels.

    At the family level ``cpu`` holds the family, such as "Intel Core i7 gen 12".
    """

    match_level: str
    model: str
    gpu: str
    cpu: str
    condition_band: str
    stats: PriceStats
    shop_count: int
    private_count: int


def group_stats(market: Iterable[UsedAd]) -> list[GroupStats]:
    groups: dict[tuple[str, str, str, str, str], list[UsedAd]] = defaultdict(list)
    for used in market:
        if exact := exact_key(used.ad.specs):
            groups[(str(MatchLevel.EXACT), *exact)].append(used)
        if pair := gpu_cpu_key(used.ad.specs):
            groups[(str(MatchLevel.GPU_CPU), "", *pair, "")].append(used)
        if family := family_key(used.ad.specs):
            groups[(str(MatchLevel.FAMILY), "", *family, "")].append(used)
    return [
        GroupStats(
            *key,
            stats=price_stats([used.adjusted_price for used in ads]),
            shop_count=sum(used.ad.seller_type == SellerType.SHOP for used in ads),
            private_count=sum(used.ad.seller_type == SellerType.PRIVATE for used in ads),
        )
        for key, ads in sorted(groups.items())
    ]
