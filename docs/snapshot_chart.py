"""Draws the README picture from one day of saved pages. Needs matplotlib.

    python -m src.cli pages data/raw --json > snapshot.json
    python docs/snapshot_chart.py snapshot.json 2026-12-23

Only totals are drawn: no ad text and nothing about a seller.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

BLUE, INK, MUTED, GRID, SURFACE = "#2a78d6", "#0b0b0b", "#52514e", "#e4e3df", "#fcfcfb"
MIN_ADS = 5  # the same minimum the verdicts use


def bars(axis: Any, labels: list[str], values: list[float], texts: list[str], title: str) -> None:
    drawn = axis.barh(labels, values, height=0.65, color=BLUE)
    axis.bar_label(drawn, labels=texts, padding=4, color=INK, fontsize=9)
    axis.set_title(title, loc="left", color=INK, fontsize=11, fontweight="bold")
    axis.invert_yaxis()
    axis.set_xlim(0, max(values) * 1.25)
    axis.xaxis.set_visible(False)
    axis.tick_params(length=0, labelcolor=MUTED, labelsize=9)
    axis.set_facecolor(SURFACE)
    for side, spine in axis.spines.items():
        spine.set_visible(side == "left")
        spine.set_color(GRID)


def main(report: str, day: str) -> None:
    reports = json.loads(Path(report).read_text(encoding="utf-8"))["reports"]
    prices: dict[str, list[int]] = {}
    for ad in reports:
        specs = ad["specs"]
        if specs["condition"] != "new" and specs["gpu"] != "unknown":
            prices.setdefault(specs["gpu"], []).append(ad["asking_price_dh"])
    gpus = sorted(
        ((median(p), gpu, len(p)) for gpu, p in prices.items() if len(p) >= MIN_ADS), reverse=True
    )
    verdicts = Counter(ad["verdict"] for ad in reports).most_common()

    figure, (left, right) = plt.subplots(
        1, 2, figsize=(11, 5.4), width_ratios=[1.35, 1], facecolor=SURFACE
    )
    bars(
        left,
        [gpu for _, gpu, _ in gpus],
        [value for value, _, _ in gpus],
        [f"{value:,.0f} DH  ({count} ads)" for value, _, count in gpus],
        f"Median asking price of used laptops by GPU\n(GPUs with {MIN_ADS} ads or more)",
    )
    bars(
        right,
        [verdict for verdict, _ in verdicts],
        [count for _, count in verdicts],
        [str(count) for _, count in verdicts],
        f"Verdicts for {len(reports)} gaming laptop ads\n(used and new)",
    )
    figure.suptitle(
        f"Snapshot of saved Avito pages, {day}. One day, so no trend.",
        x=0.01, ha="left", color=INK, fontsize=13,
    )  # fmt: skip
    figure.text(0.01, 0.015, "Asking prices, not sale prices. Drawn with matplotlib.", color=MUTED, fontsize=9)
    figure.tight_layout(rect=(0, 0.04, 1, 0.95), w_pad=3)
    figure.savefig(Path(__file__).parent / "images" / f"snapshot-{day}.png", dpi=150)


if __name__ == "__main__":
    main(*sys.argv[1:])
