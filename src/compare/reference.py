"""Local shop prices: new laptops, and RAM/SSD modules."""

from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from src.compare.stats import median
from src.extract.cpu import extract_cpu, is_exact_cpu
from src.extract.gpu import extract_gpu
from src.extract.model import extract_model
from src.models import UNKNOWN, LaptopSpecs

# Shop names starting with this mark the invented rows shipped with the repository.
SAMPLE_PREFIX = "SAMPLE"


class ReferenceDataError(ValueError):
    """A reference CSV has a missing column or an unusable row."""


def _read_rows(path: Path, columns: set[str]) -> list[tuple[int, dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if missing := columns - set(reader.fieldnames or ()):
            raise ReferenceDataError(f"{path}: missing columns {sorted(missing)}")
        return [(reader.line_num, {k: (v or "").strip() for k, v in row.items() if k}) for row in reader]


def _positive(path: Path, line: int, row: dict[str, str], column: str) -> float:
    try:
        value = float(row[column])
    except ValueError:
        value = 0.0
    if value <= 0:
        raise ReferenceDataError(f"{path}:{line}: {column} must be a positive number, got {row[column]!r}")
    return value


@dataclass(frozen=True, slots=True)
class NewPrice:
    model: str
    cpu: str
    gpu: str
    price_dh: int
    shop: str
    date: str


@dataclass(frozen=True, slots=True)
class NewPriceMatch:
    median_dh: float
    offers: int
    first_date: str
    last_date: str
    same_cpu: bool
    is_sample: bool


class NewPriceTable:
    def __init__(self, prices: list[NewPrice]) -> None:
        self._prices = prices

    @classmethod
    def load(cls, path: Path) -> NewPriceTable:
        prices: list[NewPrice] = []
        for line, row in _read_rows(path, {"model", "cpu", "gpu", "price_dh", "shop", "date"}):
            # The same extractors read the CSV and the ads, so spellings always agree.
            model = extract_model(row["model"]).value
            gpu = extract_gpu(row["gpu"]).value
            if model == UNKNOWN or gpu == UNKNOWN:
                raise ReferenceDataError(
                    f"{path}:{line}: cannot recognise model {row['model']!r} or gpu {row['gpu']!r}"
                )
            cpu = extract_cpu(row["cpu"]).value
            price = int(_positive(path, line, row, "price_dh"))
            prices.append(NewPrice(model, cpu, gpu, price, row["shop"], row["date"]))
        return cls(prices)

    def find(self, specs: LaptopSpecs) -> NewPriceMatch | None:
        """Median new price for the same model and GPU, and the same CPU if on sale."""
        if UNKNOWN in (specs.model, specs.gpu):
            return None
        same = [p for p in self._prices if (p.model, p.gpu) == (specs.model, specs.gpu)]
        exact = [p for p in same if is_exact_cpu(specs.cpu) and p.cpu == specs.cpu]
        offers = exact or same
        if not offers:
            return None
        dates = sorted(p.date for p in offers)
        return NewPriceMatch(
            median_dh=median([p.price_dh for p in offers]),
            offers=len(offers),
            first_date=dates[0],
            last_date=dates[-1],
            same_cpu=bool(exact),
            is_sample=any(p.shop.startswith(SAMPLE_PREFIX) for p in offers),
        )


class PartsPriceTable:
    """Shop cost of a given amount of RAM or SSD, built from up to two modules."""

    def __init__(self, module_prices: dict[str, dict[int, float]], is_sample: bool = False) -> None:
        self._modules = module_prices
        self.is_sample = is_sample

    @classmethod
    def load(cls, path: Path) -> PartsPriceTable:
        offers: dict[str, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
        is_sample = False
        for line, row in _read_rows(path, {"component", "capacity_gb", "price_dh", "shop", "date"}):
            component = row["component"].lower()
            if component not in ("ram", "ssd"):
                raise ReferenceDataError(f"{path}:{line}: component must be 'ram' or 'ssd'")
            is_sample = is_sample or row["shop"].startswith(SAMPLE_PREFIX)
            capacity = int(_positive(path, line, row, "capacity_gb"))
            offers[component][capacity].append(_positive(path, line, row, "price_dh"))
        return cls(
            {part: {gb: median(prices) for gb, prices in sizes.items()} for part, sizes in offers.items()},
            is_sample,
        )

    def cost(self, component: str, capacity_gb: int) -> float | None:
        """Cheapest way to buy this capacity, or ``None`` if the shops cannot supply it."""
        if capacity_gb == 0:
            return 0.0
        sizes = self._modules.get(component, {})
        options = [price for gb, price in sizes.items() if gb == capacity_gb]
        options += [
            price + sizes[capacity_gb - gb] for gb, price in sizes.items() if capacity_gb - gb in sizes
        ]
        return min(options, default=None)

    def upgrade_cost(self, component: str, from_gb: int, to_gb: int) -> float | None:
        """Cheapest shop route from one capacity to a larger one: add a module or replace."""
        added = self._modules.get(component, {}).get(to_gb - from_gb)
        options = [c for c in (added, self.cost(component, to_gb)) if c is not None]
        return min(options, default=None)
