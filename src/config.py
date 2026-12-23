"""Tunable settings, read from ``config/settings.json``."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"
NEW_PRICES_CSV = REFERENCE_DIR / "new_laptop_prices.csv"
RAM_SSD_CSV = REFERENCE_DIR / "ram_ssd_prices.csv"
MODEL_SPECS_CSV = REFERENCE_DIR / "model_specs.csv"
MODEL_CPUS_CSV = REFERENCE_DIR / "model_cpus.csv"


@dataclass(frozen=True, slots=True)
class Settings:
    min_comparables: int = 5
    poor_value_threshold: float = 0.20
    min_plausible_price_dh: int = 800
    max_plausible_price_dh: int = 100_000
    baseline_ram_gb: int = 16
    baseline_storage_gb: int = 512

    def __post_init__(self) -> None:
        if self.min_comparables < 1:
            raise ValueError("min_comparables must be at least 1")
        if not 0 <= self.poor_value_threshold < 1:
            raise ValueError("poor_value_threshold must be in [0, 1), e.g. 0.20 for 20%")


def load_settings(path: Path = DEFAULT_SETTINGS_PATH) -> Settings:
    values = json.loads(path.read_text(encoding="utf-8"))
    allowed = {field.name for field in fields(Settings)}
    if unexpected := set(values) - allowed:
        raise ValueError(f"{path}: unknown settings {sorted(unexpected)}")
    return Settings(**values)
