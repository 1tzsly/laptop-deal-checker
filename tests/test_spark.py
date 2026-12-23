"""Stage 4 must give the same answers as Stage 3, to the last decimal."""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterator
from dataclasses import astuple, replace

import pytest

pytest.importorskip("pyspark")

from pyspark.sql import DataFrame, SparkSession

from src.clean.pipeline import clean_ads
from src.compare.group_stats import group_stats
from src.compare.matching import used_market
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.models import RawAd
from src.spark.pipeline import STATS_COLUMNS, clean_frames, price_stats_frame, raw_frame
from src.spark.session import local_session
from tests.conftest import make_ad


@pytest.fixture(scope="module")
def spark() -> Iterator[SparkSession]:
    session = local_session()
    yield session
    session.stop()


@pytest.fixture(scope="module")
def many_ads(raw_ads: list[RawAd]) -> list[RawAd]:
    """The fixture ads plus reposts, repeated ids and copies at other prices."""
    rng = random.Random(7)
    ads = [*raw_ads, make_ad("MSI Cyborg 15 A13VE", "i7, 16 Go RAM, 512 Go SSD", id="likely-cpu")]
    for number in range(300):
        ad = rng.choice(raw_ads)
        price = rng.choice([ad.price, 1, None, ad.price and ad.price + rng.randrange(-900, 900)])
        date = rng.choice([f"2026-12-{rng.randrange(1, 22):02d}T10:00:00Z", ad.date, "il y a 2 mois", "unknown"])
        ads.append(
            rng.choice(
                [
                    replace(ad, id=f"copy-{number}", price=price, description=f"{ad.description} numero {number}"),
                    replace(ad, id=f"broken-{number}", condition="Endommagé", description=f"{ad.description} casse {number}"),
                    replace(ad, id=f"repost-{number}", price=price, date=date),
                    replace(ad, price=price, date=date),
                    replace(ad, date=date, description=f"{ad.description} modifié {number}"),
                    replace(ad, condition=rng.choice(["Bon", "Correct", "Endommagé"]), city=rng.choice(["Fès", "Agadir"])),
                ]
            )
        )
    return ads


@pytest.fixture(scope="module")
def frames(
    spark: SparkSession, many_ads: list[RawAd], parts: PartsPriceTable, settings: Settings
) -> tuple[DataFrame, DataFrame]:
    # Shuffled over many partitions, or Spark would see the ads in the same order as Python.
    return clean_frames(raw_frame(spark, many_ads).repartition(8), parts, settings)


def test_cleaning_matches_python(
    frames: tuple[DataFrame, DataFrame], many_ads: list[RawAd], settings: Settings
) -> None:
    expected = clean_ads(many_ads, settings)
    accepted, rejected = frames
    spec_columns = ["brand", "model", "cpu", "gpu", "ram_gb", "storage_gb", "storage_type", "screen_size", "condition", "cpu_source"]  # fmt: skip
    columns = ["id", "price", "fingerprint", *spec_columns]
    records = [ad.to_record() | {"fingerprint": ad.fingerprint} for ad in expected.accepted]
    assert {tuple(row) for row in accepted.select(*columns).collect()} == {
        tuple(record[c] for c in columns) for record in records
    }
    likely = {row["id"]: row["likely_cpus"] for row in accepted.select("id", "likely_cpus").collect()}
    assert likely == {ad.id: list(ad.specs.likely_cpus) for ad in expected.accepted}
    assert likely["likely-cpu"] == ["Intel Core i7-13620H"]
    assert accepted.count() == len(expected.accepted) > 40
    assert Counter((r["id"], r["reason"]) for r in rejected.collect()) == Counter(
        (ad.id, str(ad.reason)) for ad in expected.rejected
    )


def test_quartiles_match_python_exactly(
    frames: tuple[DataFrame, DataFrame], many_ads: list[RawAd], parts: PartsPriceTable, settings: Settings
) -> None:
    market = used_market(clean_ads(many_ads, settings).accepted, parts, settings)
    expected = {
        (g.match_level, g.model, g.gpu, g.cpu, g.condition_band, *astuple(g.stats), g.shop_count, g.private_count)
        for g in group_stats(market)
    }
    actual = {tuple(row) for row in price_stats_frame(frames[0]).select(*STATS_COLUMNS).collect()}
    assert actual == expected
    # The comparison means little unless some quartiles fall between two prices.
    assert any(row[6] % 1 for row in expected)
