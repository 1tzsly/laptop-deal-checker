from __future__ import annotations

from pathlib import Path

import pytest

from src.clean.pipeline import CleanResult, clean_ads
from src.compare.reference import NewPrice, NewPriceTable, PartsPriceTable
from src.config import Settings
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.models import RawAd, SellerType

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings()


@pytest.fixture(scope="session")
def parts() -> PartsPriceTable:
    return PartsPriceTable(
        {"ram": {8: 600, 16: 1200, 32: 2600}, "ssd": {256: 350, 512: 650, 1024: 1150, 2048: 2300}}
    )


@pytest.fixture(scope="session")
def new_prices() -> NewPriceTable:
    def katana(price: int, date: str) -> NewPrice:
        return NewPrice("MSI Katana 15", "Intel Core i7-12650H", "RTX 4060", price, "Shop", date)

    return NewPriceTable([katana(13000, "2026-12-01"), katana(14000, "2026-12-10")])


@pytest.fixture(scope="session")
def raw_ads() -> list[RawAd]:
    return list(AvitoNextDataHtmlSource(FIXTURES).read())


@pytest.fixture(scope="session")
def cleaned(raw_ads: list[RawAd], settings: Settings) -> CleanResult:
    return clean_ads(raw_ads, settings)


def make_ad(title: str, description: str = "", price: int | None = 8000, **changes: str) -> RawAd:
    return RawAd(
        id=changes.get("id", "1"),
        title=title,
        description=description,
        price=price,
        city="Rabat",
        date=changes.get("date", "2026-12-01T00:00:00Z"),
        condition=changes.get("condition", "Très bon"),
        seller_type=SellerType(changes.get("seller", "private")),
    )
