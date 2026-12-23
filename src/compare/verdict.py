"""The verdict on one ad, with everything needed to explain it."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from src.compare.adjust import PriceAdjustment, adjustment
from src.compare.matching import Match, MatchLevel, UsedAd, find_match
from src.compare.reference import NewPriceMatch, NewPriceTable, PartsPriceTable
from src.compare.stats import PriceStats, price_stats
from src.config import Settings
from src.models import CleanAd, Condition, SellerType


class Verdict(StrEnum):
    GOOD_DEAL = "good deal"
    FAIR = "fair"
    POOR_VALUE = "poor value"
    OVERPRICED = "overpriced"
    NOT_ENOUGH_DATA = "not enough data"


@dataclass(frozen=True, slots=True)
class Report:
    ad: CleanAd
    verdict: Verdict
    reasons: tuple[str, ...]
    warnings: tuple[str, ...]
    adjustment: PriceAdjustment
    match: Match
    stats: PriceStats | None
    new_price: NewPriceMatch | None
    rough: bool = False  # the verdict rests on ads matched by CPU family only

    @property
    def adjusted_price(self) -> int:
        return self.ad.price + self.adjustment.total_dh

    def seller_count(self, seller: SellerType) -> int:
        return sum(used.ad.seller_type == seller for used in self.match.ads)


def quartile_verdict(price: float, stats: PriceStats) -> Verdict:
    if price < stats.q1:
        return Verdict.GOOD_DEAL
    if price > stats.q3:
        return Verdict.OVERPRICED
    return Verdict.FAIR


def judge(
    ad: CleanAd,
    market: Sequence[UsedAd],
    parts: PartsPriceTable,
    new_prices: NewPriceTable,
    settings: Settings,
) -> Report:
    # An ad must not vouch for its own price, nor a repost of it.
    others = [u for u in market if u.ad.id != ad.id and u.ad.fingerprint != ad.fingerprint]
    change = adjustment(ad.specs, parts, settings)
    match = find_match(ad.specs, others, settings)
    stats = price_stats([u.adjusted_price for u in match.ads]) if match.ads else None
    new_price = new_prices.find(ad.specs)
    warnings: list[str] = []
    reasons: list[str] = []

    if ad.is_new:
        verdict = Verdict.NOT_ENOUGH_DATA
        reasons.append("Sold as new, so it is judged against shop prices and not against used ads.")
    elif stats is None:
        verdict = Verdict.NOT_ENOUGH_DATA
        reasons.append(f"Fewer than {settings.min_comparables} comparable used ads at every match level.")
    else:
        verdict = quartile_verdict(ad.price + change.total_dh, stats)
        reasons.append(_quartile_reason(verdict, ad.price + change.total_dh, stats))

    if new_price is None:
        reasons.append("No local new price on file for this model and GPU.")
    else:
        verdict = _apply_new_price(ad, verdict, new_price, settings, reasons, warnings)

    # A verdict set by the new price does not depend on how loose the match was.
    set_by_new_price = ad.is_new or verdict == Verdict.POOR_VALUE or (
        new_price is not None and ad.price >= new_price.median_dh
    )
    rough = match.level == MatchLevel.FAMILY and not set_by_new_price
    if rough:
        warnings.append(
            "Rough verdict: compared with the same GPU and CPU family and generation, "
            "not the same CPU."
        )
    if match.level != MatchLevel.NONE:
        if unadjusted := sum(not used.fully_adjusted for used in match.ads):
            warnings.append(
                f"{unadjusted} of the {len(match.ads)} compared ads do not state their RAM or SSD, "
                "so their prices could not be adjusted."
            )
    if ad.specs.condition in (Condition.FAIR, Condition.DAMAGED):
        warnings.append(f"Declared condition is '{ad.specs.condition}': a low price may just reflect that.")
    return Report(
        ad, verdict, tuple(reasons), tuple(warnings), change, match, stats, new_price, rough
    )


def _quartile_reason(verdict: Verdict, price: float, stats: PriceStats) -> str:
    position = {
        Verdict.GOOD_DEAL: f"below the cheapest quarter of comparable used ads (Q1 {stats.q1:,.0f} DH)",
        Verdict.OVERPRICED: f"above three quarters of comparable used ads (Q3 {stats.q3:,.0f} DH)",
    }.get(verdict, f"inside the usual used range ({stats.q1:,.0f} to {stats.q3:,.0f} DH)")
    return f"Adjusted price {price:,.0f} DH is {position}."


def _apply_new_price(
    ad: CleanAd,
    verdict: Verdict,
    new_price: NewPriceMatch,
    settings: Settings,
    reasons: list[str],
    warnings: list[str],
) -> Verdict:
    """New-price rules. They use the asking price and outrank the used market."""
    new = new_price.median_dh
    if ad.is_new:
        # For a new laptop, matching the shop price is normal rather than a bad sign.
        if ad.price > new:
            reasons.append(f"Costs more than the median local new price ({new:,.0f} DH).")
            return Verdict.OVERPRICED
        reasons.append(f"At or below the median local new price ({new:,.0f} DH).")
        return Verdict.FAIR
    if ad.price >= new:
        reasons.append(f"Costs as much as a new one or more (median new price {new:,.0f} DH).")
        return Verdict.OVERPRICED
    saving = 1 - ad.price / new
    # Rounded to the centime so that a price exactly at the threshold passes.
    if ad.price > round(new * (1 - settings.poor_value_threshold), 2):
        message = (
            f"Only {saving:.0%} cheaper than new ({new:,.0f} DH); a used laptop should be at least "
            f"{settings.poor_value_threshold:.0%} cheaper."
        )
        warnings.append(f"Poor value: {message}")
        if verdict != Verdict.OVERPRICED:
            reasons.append(message)
            return Verdict.POOR_VALUE
    else:
        reasons.append(f"{saving:.0%} cheaper than new ({new:,.0f} DH).")
    return verdict
