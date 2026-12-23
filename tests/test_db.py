"""Runs against a real PostgreSQL, named by TEST_DATABASE_URL. Its tables are dropped."""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from src.clean.pipeline import CleanResult, clean_ads
from src.compare.group_stats import group_stats
from src.compare.matching import used_market
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.db.repository import create_schema, find_new_files, ingest_file, refresh
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.ingest.source import SourceError
from src.models import RawAd
from tests.conftest import FIXTURES
from tests.fixtures.build_pages import FAKE_PHONE, KATANAS, SELLER_NAME, next_data, page

URL = os.environ.get("TEST_DATABASE_URL")
if not URL:
    pytest.skip("TEST_DATABASE_URL is not set", allow_module_level=True)
psycopg = pytest.importorskip("psycopg")


@pytest.fixture
def connection() -> Iterator[Any]:
    with psycopg.connect(URL) as conn:
        conn.execute("DROP TABLE IF EXISTS clean_ads, raw_ads, price_stats, ingested_files")
        conn.commit()
        create_schema(conn)
        yield conn


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for source in FIXTURES.glob("*.html"):
        shutil.copy(source, tmp_path)
    return tmp_path


def rows(connection: Any, query: str) -> list[tuple[Any, ...]]:
    return list(connection.execute(query).fetchall())


def load(connection: Any, folder: Path) -> None:
    for new_page in find_new_files(connection, folder):
        ingest_file(connection, new_page)


def test_stored_results_match_python(
    connection: Any, folder: Path, raw_ads: list[RawAd], cleaned: CleanResult,
    parts: PartsPriceTable, settings: Settings,
) -> None:  # fmt: skip
    load(connection, folder)
    counts = refresh(connection, parts, settings)
    groups = group_stats(used_market(cleaned.accepted, parts, settings))
    assert counts == {
        "raw_ads": len({ad.id for ad in raw_ads}),
        "clean_ads": len(cleaned.accepted),
        "price_stats": len(groups),
    }
    stored = rows(
        connection,
        "SELECT match_level, model, gpu, cpu, condition_band, ad_count, q1, median, q3 FROM price_stats",
    )
    assert set(stored) == {
        (g.match_level, g.model, g.gpu, g.cpu, g.condition_band, g.stats.count, g.stats.q1, g.stats.median, g.stats.q3)
        for g in groups
    }
    # PostgreSQL computes the same quartiles from the stored ads.
    assert set(
        rows(
            connection,
            "SELECT gpu, cpu, percentile_cont(0.25) WITHIN GROUP (ORDER BY adjusted_price),"
            " percentile_cont(0.5) WITHIN GROUP (ORDER BY adjusted_price) FROM clean_ads"
            " WHERE condition NOT IN ('new', 'damaged') GROUP BY gpu, cpu",
        )
    ) >= {(g.gpu, g.cpu, g.stats.q1, g.stats.median) for g in groups if g.match_level == "gpu+cpu"}


def test_every_ad_is_clean_or_has_a_reason(
    connection: Any, folder: Path, parts: PartsPriceTable, settings: Settings
) -> None:
    load(connection, folder)
    refresh(connection, parts, settings)
    assert rows(
        connection,
        "SELECT count(*) FROM raw_ads r LEFT JOIN clean_ads c USING (id) "
        "WHERE (c.id IS NULL) = (r.rejection_reason IS NULL)",
    ) == [(0,)]


def test_loading_twice_changes_nothing(
    connection: Any, folder: Path, parts: PartsPriceTable, settings: Settings
) -> None:
    load(connection, folder)
    first = refresh(connection, parts, settings)
    assert find_new_files(connection, folder) == []
    renamed = next(folder.glob("*.html"))
    renamed.rename(folder / "renamed.html")
    assert find_new_files(connection, folder) == []
    ingest_file(connection, folder / "renamed.html")  # an Airflow retry
    assert refresh(connection, parts, settings) == first


def test_likely_cpus_reach_a_database_made_before_that_column(
    connection: Any, tmp_path: Path, parts: PartsPriceTable, settings: Settings
) -> None:
    connection.execute("ALTER TABLE clean_ads DROP COLUMN cpu_source, DROP COLUMN likely_cpus")
    connection.commit()
    create_schema(connection)
    ad = KATANAS[0] | {"title": "MSI Cyborg 15 A13VE", "description": "PC portable gamer i7, 16 Go RAM"}
    (tmp_path / "page.html").write_text(page(next_data([ad])), encoding="utf-8")
    load(connection, tmp_path)
    refresh(connection, parts, settings)
    assert rows(connection, "SELECT cpu, cpu_source, likely_cpus FROM clean_ads") == [
        ("Intel Core i7", "ad", ["Intel Core i7-13620H"])
    ]


def test_older_page_does_not_overwrite_newer_price(connection: Any, tmp_path: Path) -> None:
    newer, older = tmp_path / "newer.html", tmp_path / "older.html"
    newer.write_text(page(next_data([KATANAS[0] | {"price": 8000, "day": 20}])), encoding="utf-8")
    older.write_text(page(next_data([KATANAS[0] | {"price": 9000, "day": 2}])), encoding="utf-8")
    ingest_file(connection, older)
    ingest_file(connection, newer)
    ingest_file(connection, older)
    assert rows(connection, "SELECT price FROM raw_ads") == [(8000,)]


def test_relative_dates_count_as_oldest(connection: Any, tmp_path: Path) -> None:
    exact, relative = tmp_path / "exact.html", tmp_path / "relative.html"
    exact.write_text(page(next_data([KATANAS[0] | {"price": 8000}])), encoding="utf-8")
    data = next_data([KATANAS[0] | {"price": 9000}])
    data["props"]["pageProps"]["componentProps"]["facetedSearchResponse"]["ads"]["details"] = []
    relative.write_text(page(data), encoding="utf-8")
    ingest_file(connection, relative)
    assert rows(connection, "SELECT price, date FROM raw_ads") == [(9000, "il y a 2 semaines")]
    ingest_file(connection, exact)
    ingest_file(connection, relative)
    assert rows(connection, "SELECT price FROM raw_ads") == [(8000,)]


def test_the_kept_copy_matches_python_whatever_the_loading_order(
    connection: Any, tmp_path: Path, parts: PartsPriceTable, settings: Settings
) -> None:
    versions: list[dict[str, Any]] = [
        {"price": 8000}, {"price": 7500}, {"price": 7500, "title": "MSI Katana 15 i7"}, {"price": 9000, "day": 1},
        {"price": 7500, "condition": "Bon"}, {"price": 7500, "city": "Fès"},
    ]  # fmt: skip
    for changes in (versions, [*versions, {"price": 1, "day": 20}]):  # the seller typed 1 DH in the end
        pages = []
        for number, change in enumerate(changes):
            path = tmp_path / f"{number}.html"
            path.write_text(page(next_data([KATANAS[0] | {"day": 5} | change])), encoding="utf-8")
            pages.append(path)
        expected = clean_ads(AvitoNextDataHtmlSource(tmp_path).read(), settings)
        for order in (pages, pages[::-1], pages[2:] + pages[:2]):
            connection.execute("TRUNCATE raw_ads, clean_ads, price_stats, ingested_files")
            for path in order:
                ingest_file(connection, path)
            refresh(connection, parts, settings)
            assert rows(connection, "SELECT price, title, city, condition FROM clean_ads") == [
                (ad.price, ad.title, ad.city, ad.specs.condition) for ad in expected.accepted
            ]


def test_unreadable_page_leaves_no_trace(connection: Any, tmp_path: Path) -> None:
    bad = tmp_path / "bad.html"
    bad.write_text("<html></html>", encoding="utf-8")
    with pytest.raises(SourceError):
        ingest_file(connection, bad)
    assert rows(connection, "SELECT count(*) FROM ingested_files") == [(0,)]
    assert find_new_files(connection, tmp_path) == [bad]  # still pending, so it stays visible


def test_no_seller_identity_is_stored(connection: Any, folder: Path) -> None:
    load(connection, folder)
    stored = str(rows(connection, "SELECT * FROM raw_ads"))
    assert SELLER_NAME not in stored
    assert FAKE_PHONE not in stored
