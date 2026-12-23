"""Loads newly dropped Avito pages into PostgreSQL and refreshes the price statistics.

Drop saved pages into ``data/raw/``. Each run loads the ones it has not seen (by
content, so renaming a file does not load it twice), then rebuilds ``clean_ads``
and ``price_stats``. A page that cannot be read does not block the others, but the
run is marked as failed so that it gets noticed.
"""

from __future__ import annotations

import os
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from airflow.sdk import dag, task

RAW_DIR = Path(os.environ.get("TRACKER_RAW_DIR", "/opt/tracker/data/raw"))


def _connect() -> Any:
    import psycopg2

    return closing(psycopg2.connect(os.environ["TRACKER_DATABASE_URL"]))


@dag(
    schedule="@hourly",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=1)},
    tags=["price-tracker"],
    doc_md=__doc__,
)
def process_saved_pages() -> None:
    @task
    def find_new_pages() -> list[str]:
        from src.db.repository import create_schema, find_new_files

        with _connect() as connection:
            create_schema(connection)
            return [str(page) for page in find_new_files(connection, RAW_DIR)]

    @task(max_active_tis_per_dagrun=1)
    def ingest_page(page: str) -> int:
        from src.db.repository import ingest_file

        with _connect() as connection:
            return ingest_file(connection, Path(page))

    # Runs even if one page was unreadable, or if there was nothing new to load:
    # the rebuild is cheap and also applies extractor and reference-price changes.
    @task(trigger_rule="all_done")
    def refresh_price_stats() -> dict[str, int]:
        from src.compare.reference import PartsPriceTable
        from src.config import RAM_SSD_CSV, load_settings
        from src.db.repository import refresh

        with _connect() as connection:
            return refresh(connection, PartsPriceTable.load(RAM_SSD_CSV), load_settings())

    # Airflow judges a run by its last tasks, and the refresh succeeds even when a
    # page failed. Without this task such a run would look fine.
    @task(trigger_rule="one_failed", retries=0)
    def report_failed_pages() -> None:
        raise RuntimeError("At least one page could not be loaded: see the failed ingest_page tasks.")

    ingest_page.expand(page=find_new_pages()) >> [refresh_price_stats(), report_failed_pages()]


process_saved_pages()
