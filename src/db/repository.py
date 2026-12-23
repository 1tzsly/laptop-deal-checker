"""PostgreSQL storage. Works with any DB-API connection (psycopg 3 or psycopg2)."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from src.clean.pipeline import clean_ads
from src.compare.adjust import adjustment
from src.compare.group_stats import group_stats
from src.compare.matching import used_market
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.models import CleanAd, RawAd

SCHEMA_SQL = Path(__file__).with_name("schema.sql")

_CLEAN_COLUMNS = (
    "id", "title", "price", "adjusted_price", "city", "date", "seller_type", "brand", "model",
    "cpu", "gpu", "gpu_wattage", "ram_gb", "storage_gb", "storage_type", "screen_size",
    "screen_resolution", "screen_hz", "condition", "conflicts", "cpu_source", "likely_cpus",
)  # fmt: skip
_STATS_COLUMNS = (
    "match_level", "model", "gpu", "cpu", "condition_band",
    "ad_count", "q1", "median", "q3", "shop_count", "private_count",
)  # fmt: skip


def create_schema(connection: Any) -> None:
    with connection.cursor() as cursor:
        cursor.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
    connection.commit()


def find_new_files(connection: Any, folder: Path) -> list[Path]:
    """Saved pages whose content has not been loaded yet, whatever their name."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT sha256 FROM ingested_files")
        known = {row[0] for row in cursor.fetchall()}
    connection.commit()
    pages = sorted(p for p in folder.iterdir() if p.suffix.lower() in (".html", ".htm"))
    return [page for page in pages if _digest(page) not in known]


def ingest_file(connection: Any, page: Path) -> int:
    """Load one page into ``raw_ads``. The page and its record commit together."""
    ads = list(AvitoNextDataHtmlSource(page).read())
    try:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO raw_ads (id, title, description, price, city, date, condition, seller_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    title = EXCLUDED.title, description = EXCLUDED.description,
                    price = EXCLUDED.price, city = EXCLUDED.city, date = EXCLUDED.date,
                    condition = EXCLUDED.condition, seller_type = EXCLUDED.seller_type,
                    ingested_at = now()
                -- Pages can be loaded in any order, so the copy to keep is chosen as in
                -- _latest_copies(): latest date, then lowest price, then the other fields.
                -- Relative dates ("il y a 2 mois") count as oldest.
                WHERE (
                    CASE WHEN EXCLUDED.date ~ '^[0-9]{4}' THEN EXCLUDED.date ELSE '' END COLLATE "C",
                    -COALESCE(EXCLUDED.price, 2147483647),
                    EXCLUDED.title COLLATE "C", EXCLUDED.description COLLATE "C",
                    EXCLUDED.condition COLLATE "C", EXCLUDED.city COLLATE "C", EXCLUDED.seller_type COLLATE "C"
                ) >= (
                    CASE WHEN raw_ads.date ~ '^[0-9]{4}' THEN raw_ads.date ELSE '' END COLLATE "C",
                    -COALESCE(raw_ads.price, 2147483647),
                    raw_ads.title COLLATE "C", raw_ads.description COLLATE "C",
                    raw_ads.condition COLLATE "C", raw_ads.city COLLATE "C", raw_ads.seller_type COLLATE "C"
                )
                """,
                [_raw_row(ad) for ad in ads],
            )
            cursor.execute(
                "INSERT INTO ingested_files (sha256, file_name, ad_count) VALUES (%s, %s, %s) "
                "ON CONFLICT (sha256) DO NOTHING",
                (_digest(page), page.name, len(ads)),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return len(ads)


def refresh(connection: Any, parts: PartsPriceTable, settings: Settings) -> dict[str, int]:
    """Rebuild ``clean_ads`` and ``price_stats`` from ``raw_ads`` in one transaction.

    A full rebuild, because a new page can turn an older ad into a repost and
    because extractor fixes should reach ads that are already stored.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id, title, description, price, city, date, condition, seller_type "
                "FROM raw_ads ORDER BY id"
            )
            raw = [RawAd.from_row(row) for row in cursor.fetchall()]
            result = clean_ads(raw, settings)
            stats = group_stats(used_market(result.accepted, parts, settings))

            cursor.execute("DELETE FROM price_stats")
            cursor.execute("DELETE FROM clean_ads")
            cursor.execute("UPDATE raw_ads SET rejection_reason = NULL")
            _insert(
                cursor, "clean_ads", _CLEAN_COLUMNS,
                [_clean_row(ad, parts, settings) for ad in result.accepted],
            )  # fmt: skip
            _insert(
                cursor, "price_stats", _STATS_COLUMNS,
                [
                    (
                        g.match_level, g.model, g.gpu, g.cpu, g.condition_band,
                        g.stats.count, g.stats.q1, g.stats.median, g.stats.q3,
                        g.shop_count, g.private_count,
                    )
                    for g in stats
                ],
            )  # fmt: skip
            cursor.executemany(
                "UPDATE raw_ads SET rejection_reason = %s WHERE id = %s",
                [(str(ad.reason), ad.id) for ad in result.rejected],
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    return {"raw_ads": len(raw), "clean_ads": len(result.accepted), "price_stats": len(stats)}


def _digest(page: Path) -> str:
    return hashlib.sha256(page.read_bytes()).hexdigest()


def _raw_row(ad: RawAd) -> tuple[Any, ...]:
    return (ad.id, ad.title, ad.description, ad.price, ad.city, ad.date, ad.condition, str(ad.seller_type))  # fmt: skip


def _clean_row(ad: CleanAd, parts: PartsPriceTable, settings: Settings) -> tuple[Any, ...]:
    record = ad.to_record()
    record["adjusted_price"] = ad.price + adjustment(ad.specs, parts, settings).total_dh
    return tuple(record[column] for column in _CLEAN_COLUMNS)


def _insert(
    cursor: Any, table: str, columns: Sequence[str], rows: Iterable[tuple[Any, ...]]
) -> None:
    placeholders = ", ".join(["%s"] * len(columns))
    cursor.executemany(
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES ({placeholders})", list(rows)
    )
