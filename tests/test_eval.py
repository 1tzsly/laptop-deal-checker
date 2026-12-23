from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

import pytest

from src.eval.evaluate import DEFAULT_LABELS, FieldScore, evaluate, load_labels, main, render
from src.models import SPEC_FIELDS
from tests.conftest import FIXTURES
from tests.fixtures.build_pages import KATANAS, next_data, page


def write_labels(path: Path, *ads: dict[str, object]) -> Path:
    path.write_text(json.dumps({"ads": ads}), encoding="utf-8")
    return path


def test_scores_count_guesses_and_misses_separately() -> None:
    score = FieldScore()
    score.add("right", 16, 16)
    score.add("wrong", 16, 8)
    score.add("missed", 16, "unknown")
    score.add("guessed", "unknown", 16)
    score.add("rightly unknown", "unknown", "unknown")
    assert score.accuracy == 2 / 5
    assert score.precision == 1 / 3
    assert score.recall == 1 / 3
    assert score.guessed == 1
    assert [ad_id for ad_id, *_ in score.errors] == ["wrong", "missed", "guessed"]


def test_empty_score_has_no_ratio() -> None:
    assert (FieldScore().accuracy, FieldScore().precision, FieldScore().recall) == (None, None, None)


def test_only_labelled_fields_are_scored(tmp_path: Path) -> None:
    path = write_labels(
        tmp_path / "l.json",
        {"id": 1, "title": "PC gamer RTX 4060, 16 Go RAM", "expected": {"ram_gb": 16, "gpu": "rtx 4060", "cpu": None}},
    )
    scores = evaluate(load_labels(path))
    assert scores["ram_gb"].accuracy == scores["gpu"].accuracy == 1
    assert scores["cpu"].labeled == 0


def test_csv_labels_are_read_like_json(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "title", "description", "declared_condition", "ram_gb", "screen_size", "gpu"])
        writer.writerow(["1", "PC gamer", "16 Go RAM, écran 15,6 pouces", "Bon", "16", "15.6", ""])
    scores = evaluate(load_labels(path))
    assert scores["ram_gb"].accuracy == scores["screen_size"].accuracy == 1
    assert scores["gpu"].labeled == 0


def test_a_range_of_rows_can_be_scored(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ads = [{"id": n, "title": "RAM 16 Go", "expected": {"ram_gb": 16 if n < 3 else 8}} for n in range(1, 5)]
    path = str(write_labels(tmp_path / "l.json", *ads))
    assert main([path, "--rows", "1-2", "--errors"]) == 0
    first = capsys.readouterr().out
    assert first.startswith("2 labelled ads")
    assert "expected" not in first
    assert main([path, "--rows", "3-4", "--errors"]) == 0
    second = capsys.readouterr().out
    assert "ad 3:" in second and "ad 4:" in second and "ad 1:" not in second
    with pytest.raises(SystemExit):
        main([path, "--rows", "4-3"])


def test_table_cpus_are_not_scored_as_read_from_the_ad(tmp_path: Path) -> None:
    ad = {"id": 1, "title": "MSI Cyborg 15 A13VE", "expected": {"cpu": "unknown"}}
    assert evaluate(load_labels(write_labels(tmp_path / "l.json", ad)))["cpu"].accuracy == 1


def test_ads_can_be_labelled_by_id_only(tmp_path: Path) -> None:
    path = write_labels(tmp_path / "l.json", {"id": "1002", "expected": {"ram_gb": 32, "storage_gb": 1024}})
    scores = evaluate(load_labels(path, FIXTURES))
    assert scores["ram_gb"].accuracy == scores["storage_gb"].accuracy == 1
    with pytest.raises(ValueError, match=r"1002.*--pages"):
        load_labels(path)


@pytest.mark.parametrize(
    ("expected", "message"),
    [({"ram": 16}, "unknown label fields"), ({"ram_gb": "16 Go"}, "must be a number")],
)
def test_bad_labels_are_reported(expected: dict[str, object], message: str, tmp_path: Path) -> None:
    path = write_labels(tmp_path / "l.json", {"id": "7", "title": "PC", "expected": expected})
    with pytest.raises(ValueError, match=message):
        load_labels(path)
    assert main([str(path)]) == 2


def test_sample_file_never_shows_a_guess() -> None:
    labels = load_labels(DEFAULT_LABELS)
    scores = evaluate(labels)
    assert len(labels) >= 20
    assert all(score.labeled == len(labels) for score in scores.values())
    assert sum(score.guessed for score in scores.values()) == 0
    assert all((score.precision or 0) >= 0.95 for score in scores.values())
    text = render(scores, len(labels), show_errors=True)
    assert all(name in text for name in SPEC_FIELDS)


def test_template_can_be_redirected_on_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page_file = tmp_path / "page.html"
    page_file.write_text(page(next_data([KATANAS[0] | {"title": "PC portable gamer 🔥"}])), encoding="utf-8")
    redirected = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(redirected, encoding="cp1252"))
    assert main(["--pages", str(page_file), "--template", "1"]) == 0
    sys.stdout.flush()
    assert "🔥" in redirected.getvalue().decode("utf-8")


def test_template_starts_without_labels(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--template", "5", "--pages", str(FIXTURES)]) == 0
    ads = json.loads(capsys.readouterr().out)["ads"]
    assert len({ad["id"] for ad in ads}) == 5
    assert all(set(ad["expected"].values()) == {None} for ad in ads)
