"""The cleaning and price statistics of Stages 1 and 3, on Spark DataFrames.

The text rules run as a UDF around the same ``clean_one`` as the Python version:
rewriting hundreds of regexes in Spark SQL would only create a second set of
bugs. What is genuinely reimplemented here is everything that looks across ads:
deduplication (window functions) and the quartiles (``percentile``). The parity
test checks both against the Python results.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import astuple
from typing import Any

from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from src.clean.pipeline import clean_one, sort_date
from src.compare.adjust import adjustment
from src.compare.matching import MatchLevel
from src.compare.reference import PartsPriceTable
from src.config import Settings
from src.extract.cpu import cpu_family, is_exact_cpu
from src.models import UNKNOWN, Condition, RawAd, RejectionReason, SellerType
from src.spark.schema import CLEANED_SCHEMA, RAW_SCHEMA

STATS_COLUMNS = ["match_level", "model", "gpu", "cpu", "condition_band", "ad_count", "q1", "median", "q3", "shop_count", "private_count"]  # fmt: skip


def raw_frame(spark: SparkSession, ads: Iterable[RawAd]) -> DataFrame:
    rows = [(*astuple(ad)[:-1], str(ad.seller_type)) for ad in ads]
    return spark.createDataFrame(rows, RAW_SCHEMA)


def clean_frames(
    raw: DataFrame, parts: PartsPriceTable, settings: Settings
) -> tuple[DataFrame, DataFrame]:
    """``(accepted, rejected)``, like :func:`src.clean.pipeline.clean_ads`."""

    def clean_row(*values: Any) -> dict[str, Any]:
        outcome = clean_one(RawAd.from_row(values), settings)
        if isinstance(outcome, RejectionReason):
            return {"reason": str(outcome)}
        change = adjustment(outcome.specs, parts, settings)
        return outcome.to_record() | {
            "reason": None,
            "sort_date": sort_date(outcome.date),
            "adjusted_price": outcome.price + change.total_dh,
            "exact_cpu": int(is_exact_cpu(outcome.specs.cpu)),
            "cpu_family": cpu_family(outcome.specs.cpu),
        }

    clean_udf = F.udf(clean_row, CLEANED_SCHEMA)
    latest, repeated_ids = _keep_first(raw, "id", _newest_copy())
    judged = latest.select(
        *[c for c in raw.columns if c not in ("condition", "description")],
        clean_udf(*[F.col(name) for name in RAW_SCHEMA.fieldNames()]).alias("clean"),
    ).select("*", "clean.*")
    judged = judged.drop("clean").persist()

    kept = judged.where(F.col("reason").isNull())
    accepted, reposts = _keep_first(
        kept, "fingerprint", [F.desc("sort_date"), F.asc("price"), F.asc("id")]
    )
    rejected = judged.where(F.col("reason").isNotNull()).select("id", "title", "reason")
    for repeats in (repeated_ids, reposts):
        rejected = rejected.unionByName(
            repeats.select("id", "title", F.lit(str(RejectionReason.DUPLICATE)).alias("reason"))
        )
    return accepted.drop("reason"), rejected


def _newest_copy() -> list[Column]:
    """Latest date, then lowest price, then the other fields: the order of _latest_copies()."""
    exact_date = F.when(F.col("date").rlike("^[0-9]{4}"), F.col("date")).otherwise("")
    rest = ("title", "description", "condition", "city", "seller_type")
    return [F.desc(exact_date), F.asc_nulls_last("price"), *map(F.desc, rest)]


def _keep_first(frame: DataFrame, key: str, order: list[Column]) -> tuple[DataFrame, DataFrame]:
    ranked = frame.withColumn("_rank", F.row_number().over(Window.partitionBy(key).orderBy(*order)))
    return (
        ranked.where("_rank = 1").drop("_rank"),
        ranked.where("_rank > 1").drop("_rank"),
    )


def price_stats_frame(accepted: DataFrame) -> DataFrame:
    """Quartiles of adjusted used prices for every group, at all three match levels."""
    in_market = ~F.col("condition").isin(str(Condition.NEW), str(Condition.DAMAGED))
    with_gpu = accepted.where(in_market & (F.col("gpu") != UNKNOWN))
    used = with_gpu.where(F.col("exact_cpu") == 1)
    with_model = used.where(F.col("model") != UNKNOWN)
    exact = _stats(with_model, ["model", "gpu", "cpu", "condition_band"], MatchLevel.EXACT)
    pairs = _stats(used, ["gpu", "cpu"], MatchLevel.GPU_CPU)
    by_family = with_gpu.where(F.col("cpu_family").isNotNull()).withColumn("cpu", F.col("cpu_family"))
    families = _stats(by_family, ["gpu", "cpu"], MatchLevel.FAMILY)
    return exact.unionByName(pairs).unionByName(families)


def _stats(frame: DataFrame, keys: list[str], level: MatchLevel) -> DataFrame:
    price = "adjusted_price"

    def sellers(kind: SellerType) -> Any:
        return F.sum((F.col("seller_type") == str(kind)).cast("int")).alias(f"{kind}_count")

    grouped = frame.groupBy(*keys).agg(
        F.count(price).alias("ad_count"),
        F.percentile(price, F.lit(0.25)).alias("q1"),
        F.percentile(price, F.lit(0.5)).alias("median"),
        F.percentile(price, F.lit(0.75)).alias("q3"),
        sellers(SellerType.SHOP),
        sellers(SellerType.PRIVATE),
    )
    for name in ("model", "condition_band"):
        if name not in keys:
            grouped = grouped.withColumn(name, F.lit(""))
    return grouped.withColumn("match_level", F.lit(str(level))).select(*STATS_COLUMNS)
