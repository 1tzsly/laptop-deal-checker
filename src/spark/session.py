"""A small local Spark session, enough for a few hundred ads."""

from __future__ import annotations

import os
import sys

from pyspark.sql import SparkSession

from src.config import PROJECT_ROOT


def local_session() -> SparkSession:
    # Without this, workers start whichever "python3" is first on PATH, which is
    # not the one of the active virtual environment.
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    return (
        SparkSession.builder.master("local[2]")
        .appName("morocco-tech-price-tracker")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.enabled", "false")
        .config("spark.executorEnv.PYTHONPATH", str(PROJECT_ROOT))
        .getOrCreate()
    )
