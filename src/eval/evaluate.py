"""Scores the extractors against hand-labelled ads.

    python -m src.eval.evaluate
    python -m src.eval.evaluate data/labeled/my_ads.json --pages data/raw --errors
    python -m src.eval.evaluate data/labeled/my_ads.csv --rows 51-100
    python -m src.eval.evaluate --template 200 --pages data/raw > data/labeled/my_ads.json

A labelled ad carries its own text, or just the ``id`` of an ad in ``--pages``.
Fields left out (or ``null``) are not scored; ``"unknown"`` means the ad really
does not say, which is how guessing gets caught. Only what the ad states is scored:
CPUs from ``model_cpus.csv`` are not.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.config import PROJECT_ROOT
from src.extract.specs import extract_specs
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.ingest.source import SourceError
from src.models import SPEC_FIELDS, UNKNOWN, RawAd

DEFAULT_LABELS = PROJECT_ROOT / "data" / "labeled" / "sample_labeled.json"
_NUMERIC = {"gpu_wattage", "ram_gb", "storage_gb", "screen_size", "screen_hz"}


@dataclass(frozen=True, slots=True)
class LabeledAd:
    id: str
    title: str
    description: str
    condition: str
    expected: dict[str, Any]


@dataclass(slots=True)
class FieldScore:
    """Counts for one field.

    ``precision``: of the values the extractor gave, how many were right.
    ``recall``: of the values the ad states, how many were found.
    ``accuracy``: right answers over all labelled ads, counting a correct "unknown".
    """

    labeled: int = 0
    correct: int = 0
    predicted: int = 0
    predicted_correct: int = 0
    stated: int = 0
    guessed: int = 0  # extractor gave a value although the ad does not say
    errors: list[tuple[str, Any, Any]] = field(default_factory=list)

    def add(self, ad_id: str, expected: Any, actual: Any) -> None:
        right = _same(expected, actual)
        self.labeled += 1
        self.correct += right
        self.stated += expected != UNKNOWN
        if actual != UNKNOWN:
            self.predicted += 1
            self.predicted_correct += right
            self.guessed += expected == UNKNOWN
        if not right:
            self.errors.append((ad_id, expected, actual))

    @property
    def accuracy(self) -> float | None:
        return _ratio(self.correct, self.labeled)

    @property
    def precision(self) -> float | None:
        return _ratio(self.predicted_correct, self.predicted)

    @property
    def recall(self) -> float | None:
        return _ratio(self.predicted_correct, self.stated)


def _ratio(part: int, whole: int) -> float | None:
    return part / whole if whole else None


def _same(expected: Any, actual: Any) -> bool:
    if isinstance(expected, str) and isinstance(actual, str):
        return expected.strip().casefold() == actual.strip().casefold()
    return bool(expected == actual)


def _label(name: str, value: Any) -> Any:
    """Labels typed in a spreadsheet arrive as text: "16" must equal 16."""
    if name in _NUMERIC and value != UNKNOWN:
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ValueError(f"label {name}={value!r} must be a number or 'unknown'") from None
    return str(value).strip()


def load_labels(path: Path, pages: Path | None = None) -> list[LabeledAd]:
    rows: list[dict[str, Any]]
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = [
                {**row, "expected": {n: row[n] for n in SPEC_FIELDS if row.get(n)}}
                for row in csv.DictReader(handle)
            ]
    else:
        rows = json.loads(path.read_text(encoding="utf-8"))["ads"]
    source = {ad.id: ad for ad in AvitoNextDataHtmlSource(pages).read()} if pages else {}

    labels: list[LabeledAd] = []
    for row in rows:
        ad_id = str(row["id"])
        if unexpected := set(row["expected"]) - set(SPEC_FIELDS):
            raise ValueError(f"ad {ad_id}: unknown label fields {sorted(unexpected)}")
        if not row.get("title"):
            if ad_id not in source:
                raise ValueError(f"ad {ad_id}: no title in the label file and not found in --pages")
            ad = source[ad_id]
            row = {**row, "title": ad.title, "description": ad.description, "declared_condition": ad.condition}
        labels.append(
            LabeledAd(
                id=ad_id,
                title=row["title"],
                description=row.get("description") or "",
                condition=row.get("declared_condition") or UNKNOWN,
                expected={n: _label(n, v) for n, v in row["expected"].items() if v not in (None, "")},
            )
        )
    return labels


def parse_rows(text: str) -> slice:
    """ "51-100" means the 51st to the 100th ad of the label file, both included."""
    first, dash, last = text.partition("-")
    if not (dash and first.isdecimal() and last.isdecimal() and 1 <= int(first) <= int(last)):
        raise argparse.ArgumentTypeError(f"{text!r} is not a range such as 1-50")
    return slice(int(first) - 1, int(last))


def evaluate(labels: Iterable[LabeledAd]) -> dict[str, FieldScore]:
    scores = {name: FieldScore() for name in SPEC_FIELDS}
    for label in labels:
        specs = extract_specs(label.title, label.description, label.condition)
        for name, expected in label.expected.items():
            scores[name].add(label.id, expected, getattr(specs, name))
    return scores


def render(scores: dict[str, FieldScore], ads: int, show_errors: bool = False) -> str:
    def percent(value: float | None) -> str:
        return "     -" if value is None else f"{value:>6.1%}"

    lines = [
        f"{ads} labelled ads",
        f"{'field':<18} {'labels':>6} {'accuracy':>8} {'precision':>9} {'recall':>7} {'guessed':>7}",
    ]
    for name, s in scores.items():
        lines.append(
            f"{name:<18} {s.labeled:>6} {percent(s.accuracy):>8} {percent(s.precision):>9} "
            f"{percent(s.recall):>7} {s.guessed:>7}"
        )
    if show_errors:
        lines += ["", "errors:"]
        lines += [
            f"  {name:<18} ad {ad_id}: expected {expected!r}, got {actual!r}"
            for name, s in scores.items()
            for ad_id, expected, actual in s.errors
        ] or ["  none"]
    return "\n".join(lines)


def template(ads: Sequence[RawAd], count: int, seed: int = 0) -> dict[str, Any]:
    """A label file to fill in by hand. Every label starts empty, so none is biased."""
    unique = list({ad.id: ad for ad in ads}.values())
    chosen = random.Random(seed).sample(unique, min(count, len(unique)))
    return {
        "ads": [
            {
                "id": ad.id,
                "title": ad.title,
                "description": ad.description,
                "declared_condition": ad.condition,
                "expected": dict.fromkeys(SPEC_FIELDS),
            }
            for ad in chosen
        ]
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m src.eval.evaluate", description="Score the spec extractors.")
    parser.add_argument("labels", type=Path, nargs="?", default=DEFAULT_LABELS, help=".json or .csv label file")
    parser.add_argument("--pages", type=Path, help="saved pages to look up ads that are labelled by id only")
    parser.add_argument("--rows", type=parse_rows, metavar="A-B", help="score only these ads, in file order (e.g. 51-100)")
    parser.add_argument("--errors", action="store_true", help="list every wrong value")
    parser.add_argument("--template", type=int, metavar="N", help="print an empty label file for N ads from --pages")
    parser.add_argument("--out", type=Path, help="write the template to this UTF-8 file instead of printing it")
    args = parser.parse_args(argv)
    try:
        if args.template:
            if not args.pages:
                parser.error("--template needs --pages")
            ads = list(AvitoNextDataHtmlSource(args.pages).read())
            text = json.dumps(template(ads, args.template), ensure_ascii=False, indent=2)
            if not args.out:
                print(text)
                return 0
            with args.out.open("x", encoding="utf-8") as handle:  # never overwrite filled-in labels
                handle.write(text + "\n")
            return 0
        labels = load_labels(args.labels, args.pages)[args.rows or slice(None)]
    except (SourceError, OSError, ValueError, KeyError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(render(evaluate(labels), len(labels), args.errors))
    return 0


if __name__ == "__main__":
    sys.exit(main())
