from __future__ import annotations

import copy
import subprocess
from pathlib import Path
from typing import Any

import pytest

from src.config import PROJECT_ROOT
from src.ingest.avito_html import AvitoNextDataHtmlSource, parse_page
from src.ingest.privacy import redact_contacts
from src.ingest.source import AdSource, SourceError, SourceFormatError
from src.models import RawAd, SellerType
from tests.fixtures import build_pages as build


def test_source_implements_the_abstract_interface() -> None:
    assert issubclass(AvitoNextDataHtmlSource, AdSource)
    with pytest.raises(TypeError):
        AdSource()  # type: ignore[abstract]


def test_committed_pages_match_their_generator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rebuilt = [tmp_path / page.name for page in build.PAGES]
    committed = [page.read_text(encoding="utf-8") for page in build.PAGES]
    monkeypatch.setattr(build, "PAGES", rebuilt)
    build.main()
    assert [page.read_text(encoding="utf-8") for page in rebuilt] == committed


def test_reads_every_field(raw_ads: list[RawAd]) -> None:
    ad = next(ad for ad in raw_ads if ad.id == "1002")
    assert (ad.title, ad.price, ad.city) == ("MSI Katana 15 RTX 4060", 10500, "Rabat")
    assert ad.date == "2026-12-02T10:00:00Z"  # the exact date, not "il y a 2 semaines"
    assert ad.condition == "Très bon"
    assert ad.seller_type == SellerType.SHOP


def test_missing_price_and_condition_are_not_invented(raw_ads: list[RawAd]) -> None:
    assert next(ad for ad in raw_ads if ad.id == "1304").price is None
    assert next(ad for ad in raw_ads if ad.id == "1303").condition == "unknown"


def test_seller_identity_never_leaves_the_reader(raw_ads: list[RawAd]) -> None:
    assert build.SELLER_NAME in build.PAGES[0].read_text(encoding="utf-8")
    everything = repr(raw_ads)
    assert build.SELLER_NAME not in everything
    assert build.FAKE_PHONE not in everything


@pytest.mark.parametrize(
    "text",
    ["0600000000", "06 00 00 00 00", "06.00.00.00.00", "+212600000000", "+212 6 00 00 00 00",
     "00212 600-000000", "٠٦٠٠٠٠٠٠٠٠", "vendeur@example.com", "https://wa.me/212600000000",
     "(06)00000000", "06_00_00_00_00", "06*00*00*00*00", "06/00/00/00/00"],
)  # fmt: skip
def test_contact_details_are_redacted(text: str) -> None:
    redacted = redact_contacts(f"Appelez {text} merci")
    assert text not in redacted
    assert redacted.startswith(("Appelez [", "Appelez (["))
    assert redacted.endswith("] merci")


@pytest.mark.parametrize("word", ["Tel", "whatsapp", "هاتف"])
def test_a_phone_glued_to_a_word_is_redacted(word: str) -> None:
    assert redact_contacts(f"{word}0600000000") == f"{word}[phone]"


@pytest.mark.parametrize("text", [
    "prix 7500 DH", "RTX 5060 i7-13620H 16Go", "FX506LHB-0512", "3 400 DH 512 Go",
    "RTX 3060 512 16 144", "i7-10750H 16 512 144", "RTX 2070 8 16 512 144", "GTX 1060 6 16 256 1000",
])  # fmt: skip
def test_specs_and_prices_are_not_mistaken_for_phones(text: str) -> None:
    assert redact_contacts(text) == text


@pytest.mark.parametrize("path", [
    ("props", "pageProps", "componentProps"),
    ("props", "pageProps", "componentProps", "ads", "ads"),
    ("props", "pageProps", "componentProps", "facetedSearchResponse", "ads", "details"),
])  # fmt: skip
def test_a_moved_json_path_fails_with_its_name(path: tuple[str, ...]) -> None:
    data: dict[str, Any] = copy.deepcopy(build.next_data(build.KATANAS))
    node = data
    for key in path[:-1]:
        node = node[key]
    node["renamed"] = node.pop(path[-1])
    with pytest.raises(SourceFormatError) as error:
        parse_page(build.page(data), origin="saved.html")
    assert "saved.html" in str(error.value)
    assert f"'{path[-1]}' is missing under '{'.'.join(path[:-1])}'" in str(error.value)


def test_a_renamed_ad_field_fails_instead_of_reading_blanks() -> None:
    data = build.next_data(build.KATANAS)
    details = data["props"]["pageProps"]["componentProps"]["facetedSearchResponse"]["ads"]["details"]
    details[0]["price_v2"] = details[0].pop("price")
    with pytest.raises(SourceFormatError, match="no 'price' field"):
        parse_page(build.page(data))


def test_other_unreadable_inputs(tmp_path: Path) -> None:
    with pytest.raises(SourceFormatError, match="__NEXT_DATA__"):
        parse_page("<html></html>")
    with pytest.raises(SourceFormatError, match="not valid JSON"):
        parse_page('<script id="__NEXT_DATA__">{broken</script>')
    with pytest.raises(SourceError, match="file not found"):
        list(AvitoNextDataHtmlSource(tmp_path / "missing.html").read())
    with pytest.raises(SourceError, match=r"no saved \.html pages"):
        list(AvitoNextDataHtmlSource(tmp_path).read())


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, check=False)


@pytest.mark.skipif(not (PROJECT_ROOT / ".git").exists(), reason="needs a git checkout")
def test_git_refuses_saved_pages_and_dumps() -> None:
    for path in ("data/raw/page-01.html", "page.html", "data/raw/x.json", "data/labeled/mine.json",
                 "data/processed/ads.csv", "ads.jsonl", ".env"):  # fmt: skip
        assert _git("check-ignore", "-q", path).returncode == 0, f"{path} is not ignored"
    tracked = _git("ls-files", "*.html", "data/raw").stdout.split()
    assert set(tracked) <= {"data/raw/.gitkeep", *(f"tests/fixtures/{p.name}" for p in build.PAGES)}
