"""``python -m src.spark [PATH]``: price statistics for saved pages, computed by Spark."""

from __future__ import annotations

import argparse
from pathlib import Path

from pyspark.sql import functions as F

from src.compare.reference import PartsPriceTable
from src.config import DEFAULT_RAW_DIR, RAM_SSD_CSV, load_settings
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.spark.pipeline import clean_frames, price_stats_frame, raw_frame
from src.spark.session import local_session


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m src.spark", description=__doc__)
    parser.add_argument("path", type=Path, nargs="?", default=DEFAULT_RAW_DIR)
    args = parser.parse_args()
    spark = local_session()
    try:
        raw = raw_frame(spark, AvitoNextDataHtmlSource(args.path).read())
        accepted, rejected = clean_frames(raw, PartsPriceTable.load(RAM_SSD_CSV), load_settings())
        rejected.groupBy("reason").count().orderBy(F.desc("count")).show(truncate=False)
        price_stats_frame(accepted).orderBy(F.desc("ad_count"), "gpu", "cpu").show(20, truncate=False)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
