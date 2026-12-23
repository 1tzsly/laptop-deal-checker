"""Plain data types shared by every stage."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Final, Literal

Unknown = Literal["unknown"]
UNKNOWN: Final[Unknown] = "unknown"

type IntSpec = int | Unknown
type FloatSpec = float | Unknown

SPEC_FIELDS: Final[tuple[str, ...]] = (
    "brand",
    "model",
    "cpu",
    "gpu",
    "gpu_wattage",
    "ram_gb",
    "storage_gb",
    "storage_type",
    "screen_size",
    "screen_resolution",
    "screen_hz",
    "condition",
)


class SellerType(StrEnum):
    SHOP = "shop"
    PRIVATE = "private"
    UNKNOWN = "unknown"


class CpuSource(StrEnum):
    """Where ``LaptopSpecs.cpu`` comes from."""

    AD = "ad"
    TABLE = "table"  # data/reference/model_cpus.csv
    UNKNOWN = "unknown"


class Condition(StrEnum):
    NEW = "new"
    LIKE_NEW = "like_new"
    VERY_GOOD = "very_good"
    GOOD = "good"
    FAIR = "fair"
    DAMAGED = "damaged"
    UNKNOWN = "unknown"


class ConditionBand(StrEnum):
    """What "similar condition" means when ads are matched.

    Marketplace grades are self-declared and often left out, so an undeclared
    grade sits with the ordinary working laptops rather than in its own group.
    """

    NEW = "new"
    STANDARD = "standard"
    WORN = "worn"


def condition_band(condition: str) -> ConditionBand:
    if condition == Condition.NEW:
        return ConditionBand.NEW
    if condition in (Condition.FAIR, Condition.DAMAGED):
        return ConditionBand.WORN
    return ConditionBand.STANDARD


class RejectionReason(StrEnum):
    WANTED = "wanted_ad"
    ACCESSORY = "accessory"
    NOT_A_LAPTOP = "not_a_laptop"
    BUNDLE = "bundle_with_other_goods"
    MULTI_LAPTOP = "multi_laptop"
    MONTHLY_INSTALMENT = "monthly_instalment"
    MISSING_PRICE = "missing_price"
    FAKE_PRICE = "fake_price"
    NON_GAMING = "non_gaming_laptop"
    DUPLICATE = "duplicate_or_repost"


@dataclass(frozen=True, slots=True)
class RawAd:
    """The only fields that ever leave a saved page (no seller identity)."""

    id: str
    title: str
    description: str
    price: int | None
    city: str
    date: str
    condition: str
    seller_type: SellerType

    @classmethod
    def from_row(cls, row: Sequence[Any]) -> RawAd:
        """From a database or Spark row holding the fields in order."""
        id_, title, description, price, city, date, condition, seller = row
        return cls(id_, title, description, price, city, date, condition, SellerType(seller))


@dataclass(frozen=True, slots=True)
class LaptopSpecs:
    brand: str = UNKNOWN
    model: str = UNKNOWN
    cpu: str = UNKNOWN
    gpu: str = UNKNOWN
    gpu_wattage: IntSpec = UNKNOWN
    ram_gb: IntSpec = UNKNOWN
    storage_gb: IntSpec = UNKNOWN
    storage_type: str = UNKNOWN
    screen_size: FloatSpec = UNKNOWN
    screen_resolution: str = UNKNOWN
    screen_hz: IntSpec = UNKNOWN
    condition: str = UNKNOWN
    conflicts: tuple[str, ...] = ()
    cpu_source: CpuSource = CpuSource.UNKNOWN
    likely_cpus: tuple[str, ...] = ()  # possible, not stated: never used for matching

    def unknown_fields(self) -> list[str]:
        return [name for name in SPEC_FIELDS if getattr(self, name) == UNKNOWN]


@dataclass(frozen=True, slots=True)
class CleanAd:
    """An accepted gaming laptop ad: a real asking price plus extracted specs."""

    id: str
    title: str
    price: int
    city: str
    date: str
    seller_type: SellerType
    specs: LaptopSpecs
    fingerprint: str

    @property
    def is_new(self) -> bool:
        return self.specs.condition == Condition.NEW

    def to_record(self) -> dict[str, Any]:
        """Flat form for Spark and PostgreSQL. Unknown numbers become ``None``."""
        record: dict[str, Any] = asdict(self.specs)
        for name in ("gpu_wattage", "ram_gb", "storage_gb", "screen_size", "screen_hz"):
            if record[name] == UNKNOWN:
                record[name] = None
        record["conflicts"] = list(self.specs.conflicts)
        record["cpu_source"] = str(self.specs.cpu_source)
        record["likely_cpus"] = list(self.specs.likely_cpus)
        record.update(
            id=self.id,
            title=self.title,
            price=self.price,
            city=self.city,
            date=self.date,
            seller_type=str(self.seller_type),
            fingerprint=self.fingerprint,
            condition_band=str(condition_band(self.specs.condition)),
        )
        return record


@dataclass(frozen=True, slots=True)
class RejectedAd:
    id: str
    title: str
    reason: RejectionReason
