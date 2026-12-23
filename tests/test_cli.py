from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest

from src.cli import main
from tests.conftest import FIXTURES
from tests.fixtures.build_pages import KATANAS, next_data, page

KATANA = (
    "MSI Katana 15 gamer\nIntel Core i7-12650H, RTX 4060 8 Go, 32 Go RAM, 1 To SSD, très bon état"
)


@pytest.fixture
def references(tmp_path: Path) -> list[str]:
    new = tmp_path / "new.csv"
    new.write_text(
        "model,cpu,gpu,ram_gb,storage_gb,price_dh,shop,date\n"
        "MSI Katana 15,Intel Core i7-12650H,RTX 4060,16,512,13000,Shop 1,2026-12-01\n"
        "MSI Katana 15,Intel Core i7-12650H,RTX 4060,16,512,14000,Shop 2,2026-12-10\n",
        encoding="utf-8",
    )
    parts = tmp_path / "parts.csv"
    parts.write_text(
        "component,capacity_gb,price_dh,shop,date\n"
        "ram,8,600,Shop,2026-12-01\nram,16,1200,Shop,2026-12-01\n"
        "ssd,512,650,Shop,2026-12-01\nssd,1024,1150,Shop,2026-12-01\n",
        encoding="utf-8",
    )
    return ["--market", str(FIXTURES), "--new-prices", str(new), "--ram-ssd-prices", str(parts)]


def test_report_shows_everything_behind_the_verdict(
    references: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", *references, "--price", "9500", KATANA]) == 0
    out = capsys.readouterr().out
    # Market: 9000, 8800 -> 8600 repost, 8000+600, 10500-1200-500, 9600-500, 9200.
    for expected in (
        "VERDICT: GOOD DEAL",
        "Asking price        9,500 DH",
        "RAM adjustment      -1,200 DH",
        "Storage adjustment  -500 DH",
        "Adjusted price      7,800 DH",
        "Match level         model+gpu+cpu",
        "Used median         8,900 DH",
        "IQR range           8,650 to 9,075 DH",
        "Compared ads        6 (2 shop, 4 private)",
        "New price           13,500 DH (median of 2 offers, same CPU, 2026-12-01 to 2026-12-10)",
        "Unknown specs       gpu_wattage, screen_size, screen_resolution, screen_hz",
    ):
        assert expected in out
    assert "CAUTION" not in out


@pytest.mark.parametrize(
    ("price", "verdict"),
    [
        (9500, "good deal"),
        (10600, "fair"),
        (10800, "overpriced"),  # above Q3 of the used market, although 20% below new
        (13500, "overpriced"),  # the price of a new one
    ],
)
def test_verdicts(price: int, verdict: str, references: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", *references, "--json", "--price", str(price), KATANA]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == verdict


def test_new_price_rules_apply_without_a_used_market(
    references: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    base = ["check", *references, "--market", str(empty), "--json"]
    verdicts = []
    for price in ("9000", "12000", "13500"):
        assert main([*base, "--price", price, KATANA]) == 0
        captured = capsys.readouterr()
        assert "no used market" in captured.err
        verdicts.append(json.loads(captured.out)["verdict"])
    assert verdicts == ["not enough data", "poor value", "overpriced"]


def test_wider_match_level_is_reported(references: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    ad = "PC portable gamer Lenovo LOQ 15 i5-11400H RTX 3050 16 Go RAM 512 Go SSD"
    assert main(["check", *references, "--price", "6300", ad]) == 0
    out = capsys.readouterr().out
    assert "VERDICT: FAIR" in out
    assert "Match level         gpu+cpu (model+gpu+cpu: 0, gpu+cpu: 5, gpu+cpu family: 5)" in out
    assert "New price           not on file" in out


def test_rough_verdict_is_marked(references: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    ad = "PC portable gamer Lenovo LOQ 15 i5-11500H RTX 3050 16 Go RAM 512 Go SSD"
    assert main(["check", *references, "--price", "6300", ad]) == 0
    out = capsys.readouterr().out
    assert "VERDICT: FAIR (rough)" in out
    assert "Match level         gpu+cpu family" in out
    assert "Rough verdict" in out
    assert main(["check", *references, "--price", "6300", "--json", ad]) == 0
    assert json.loads(capsys.readouterr().out)["rough"] is True


def test_likely_cpu_is_shown_apart_from_the_stated_one(
    references: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    ad = ["check", *references, "--price", "9000", "MSI Cyborg 15 A13VE, 16 Go RAM"]
    assert main(ad) == 0
    out = capsys.readouterr().out
    assert "Likely CPU          Intel Core i5-13420H or Intel Core i7-13620H (not stated in the ad" in out
    assert "Unknown specs       cpu," in out
    assert main([*ad, "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["specs"]["cpu"] == report["cpu_source"] == "unknown"
    assert report["likely_cpus"] == ["Intel Core i5-13420H", "Intel Core i7-13620H"]


def test_price_and_text_can_come_from_standard_input(
    references: list[str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(KATANA + "\nPrix : 9 500 DH\nTel 06 00 00 00 00"))
    assert main(["check", *references, "--json"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["asking_price_dh"] == 9500
    assert "00 00 00" not in out


@pytest.mark.parametrize("layout", ["{title}\n{text}", "{title} {text}", "{title}\n10 500 DH\nRabat\n{text}\nil y a 2 jours"])
def test_a_pasted_ad_is_not_compared_with_its_own_copy_in_the_saved_pages(
    layout: str, references: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    ad = KATANAS[1]
    pasted = layout.format(title=ad["title"], text=ad["description"])
    assert main(["check", *references, "--price", "10500", "--condition", "Très bon", "--json", pasted]) == 0
    assert json.loads(capsys.readouterr().out)["match_counts"]["model+gpu+cpu"] == 5  # 6 with its own copy


def test_ad_file_and_redirected_output_work_on_windows(
    references: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Notepad may start the file with a byte order mark, and Windows opens "> report.txt" as cp1252.
    ad = tmp_path / "ad.txt"
    ad.write_text("Achète PC portable gamer", encoding="utf-8-sig")
    assert main(["check", *references, "--price", "9500", "--file", str(ad)]) == 1  # a wanted ad
    page_file = tmp_path / "page.html"
    page_file.write_text(page(next_data([KATANAS[0] | {"title": "MSI Katana 15 🔥 حاسوب"}])), encoding="utf-8")
    redirected = io.BytesIO()
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(redirected, encoding="cp1252"))
    assert main(["pages", *references, str(page_file)]) == 0
    sys.stdout.flush()
    assert "MSI Katana 15 🔥 حاسوب" in redirected.getvalue().decode("utf-8")


def test_missing_price_is_an_error(references: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", *references, KATANA + "\nEchange contre RTX 4070 + 3000 DH"]) == 2
    assert "--price" in capsys.readouterr().err


def test_filtered_ad_gets_no_verdict(references: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", *references, "--price", "300", "Chargeur PC portable gamer Asus"]) == 1
    assert "accessory" in capsys.readouterr().out


def test_pages_lists_each_ad_and_the_rejections(
    references: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["pages", *references, str(FIXTURES)]) == 0
    out = capsys.readouterr().out
    assert "13 gaming laptops kept, 11 rejected" in out
    assert "duplicate_or_repost" in out
    assert main(["pages", *references, "--json", str(FIXTURES)]) == 0
    assert len(json.loads(capsys.readouterr().out)["reports"]) == 13


def test_bundled_sample_prices_are_flagged(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", "--market", str(FIXTURES), "--price", "9500", KATANA]) == 0
    assert "invented SAMPLE prices" in capsys.readouterr().out


def test_unreadable_page_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    page = tmp_path / "page.html"
    page.write_text("<html></html>", encoding="utf-8")
    assert main(["summary", str(page)]) == 2
    assert "__NEXT_DATA__" in capsys.readouterr().err
