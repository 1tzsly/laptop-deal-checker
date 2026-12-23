"""Raw ads in, clean ads and counted rejections out."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from src.clean.filters import reject_after_specs, reject_before_specs
from src.config import Settings
from src.extract.cpu_table import complete_cpu
from src.extract.specs import extract_specs
from src.models import CleanAd, LaptopSpecs, RawAd, RejectedAd, RejectionReason
from src.normalize import fingerprint_text

# Below this many characters a description is too generic to identify a repost.
_MIN_DISTINCTIVE_TEXT = 60


@dataclass(frozen=True, slots=True)
class CleanResult:
    accepted: list[CleanAd]
    rejected: list[RejectedAd]

    @property
    def total(self) -> int:
        return len(self.accepted) + len(self.rejected)

    def rejection_counts(self) -> dict[str, int]:
        counts = Counter(str(ad.reason) for ad in self.rejected)
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


def fingerprint(ad: RawAd, specs: LaptopSpecs) -> str:
    """Same text and same parts mean same laptop. Short texts also need the same price and city.

    The parts are needed because shops paste one text ("Garantie 6 mois, livraison...")
    under many different laptops.
    """
    description = fingerprint_text(ad.description)
    if len(description) >= _MIN_DISTINCTIVE_TEXT:
        parts = (specs.model, specs.gpu, specs.cpu, specs.ram_gb, specs.storage_gb)
        key = "|".join([description, *map(str, parts)])
    else:
        key = f"{fingerprint_text(ad.title)}|{description}|{ad.price}|{ad.city.lower()}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def clean_one(ad: RawAd, settings: Settings) -> CleanAd | RejectionReason:
    """Judge one ad on its own. Duplicates need the other ads: see ``clean_ads``."""
    if reason := reject_before_specs(ad, settings):
        return reason
    specs = extract_specs(ad.title, ad.description, ad.condition)
    if reason := reject_after_specs(ad, specs):
        return reason
    assert ad.price is not None  # guaranteed by reject_before_specs
    return CleanAd(
        id=ad.id,
        title=ad.title,
        price=ad.price,
        city=ad.city,
        date=ad.date,
        seller_type=ad.seller_type,
        specs=complete_cpu(specs, f"{ad.title}\n{ad.description}"),
        fingerprint=fingerprint(ad, specs),
    )


def sort_date(date: str) -> str:
    """ISO timestamps sort as text; relative dates ("il y a 2 mois") sort as oldest."""
    return date if date[:4].isdigit() else ""


def clean_ads(ads: Iterable[RawAd], settings: Settings) -> CleanResult:
    accepted: list[CleanAd] = []
    rejected: list[RejectedAd] = []
    for ad in ads:
        outcome = clean_one(ad, settings)
        if isinstance(outcome, CleanAd):
            accepted.append(outcome)
        else:
            rejected.append(RejectedAd(ad.id, ad.title, outcome))
    # The same listing seen on two pages first, then the same laptop posted twice.
    for key in (_by_id, _by_fingerprint):
        accepted, repeats = _keep_latest(accepted, key)
        rejected += [RejectedAd(ad.id, ad.title, RejectionReason.DUPLICATE) for ad in repeats]
    return CleanResult(accepted, rejected)


def _by_id(ad: CleanAd) -> str:
    return ad.id


def _by_fingerprint(ad: CleanAd) -> str:
    return ad.fingerprint


def _keep_latest(
    ads: list[CleanAd], key: Callable[[CleanAd], str]
) -> tuple[list[CleanAd], list[CleanAd]]:
    # Latest date, then lowest price, then id: a total order, so Spark can repeat it.
    ordered = sorted(ads, key=lambda ad: (ad.price, ad.id))
    ordered.sort(key=lambda ad: sort_date(ad.date), reverse=True)
    kept: dict[str, CleanAd] = {}
    repeats: list[CleanAd] = []
    for ad in ordered:
        if key(ad) in kept:
            repeats.append(ad)
        else:
            kept[key(ad)] = ad
    return list(kept.values()), repeats
