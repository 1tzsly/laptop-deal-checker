"""Spark schemas for raw and clean ads."""

from __future__ import annotations

from pyspark.sql.types import (
    ArrayType,
    DoubleType,
    IntegerType,
    StringType,
    StructField,
    StructType,
)

_TEXT, _INT = StringType(), IntegerType()

RAW_SCHEMA = StructType(
    [
        StructField("id", _TEXT, nullable=False),
        StructField("title", _TEXT, nullable=False),
        StructField("description", _TEXT, nullable=False),
        StructField("price", _INT),
        StructField("city", _TEXT),
        StructField("date", _TEXT),
        StructField("condition", _TEXT),
        StructField("seller_type", _TEXT),
    ]
)

# What the cleaning function returns for one ad: either a reason, or the clean fields.
CLEANED_SCHEMA = StructType(
    [
        StructField("reason", _TEXT),
        StructField("brand", _TEXT),
        StructField("model", _TEXT),
        StructField("cpu", _TEXT),
        StructField("gpu", _TEXT),
        StructField("gpu_wattage", _INT),
        StructField("ram_gb", _INT),
        StructField("storage_gb", _INT),
        StructField("storage_type", _TEXT),
        StructField("screen_size", DoubleType()),
        StructField("screen_resolution", _TEXT),
        StructField("screen_hz", _INT),
        StructField("condition", _TEXT),
        StructField("conflicts", ArrayType(_TEXT)),
        StructField("cpu_source", _TEXT),
        StructField("likely_cpus", ArrayType(_TEXT)),
        StructField("condition_band", _TEXT),
        StructField("fingerprint", _TEXT),
        StructField("sort_date", _TEXT),
        StructField("adjusted_price", _INT),
        StructField("exact_cpu", IntegerType()),
        StructField("cpu_family", _TEXT),
    ]
)
