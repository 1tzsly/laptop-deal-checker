"""A CPU the ad leaves out is filled in only when it is certain, and listed apart otherwise."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.clean.pipeline import clean_one
from src.compare.matching import gpu_cpu_key
from src.config import MODEL_CPUS_CSV, Settings
from src.extract.cpu_table import CpuRow, complete_cpu, read_cpu_table
from src.extract.gpu import LAPTOP_VRAM_GB
from src.extract.model import extract_model
from src.extract.specs import extract_specs
from src.models import CleanAd, CpuSource, LaptopSpecs
from tests.conftest import make_ad

I5, I7 = "Intel Core i5-13420H", "Intel Core i7-13620H"
SOURCE = ("https://example.com/spec",)
HEADER = "reference,model,gpu,cpus,full_list,sources,checked_on\n"


def row(*cpus: str, full_list: bool = True, reference: str = "") -> CpuRow:
    return CpuRow(reference, "MSI Cyborg 15", "RTX 4050", cpus, full_list, SOURCE)


def complete(text: str, *table: CpuRow) -> LaptopSpecs:
    return complete_cpu(extract_specs(text, ""), text, table)


def test_the_only_possible_cpu_is_filled_and_tagged() -> None:
    specs = complete("MSI Cyborg 15 RTX 4050", row(I7))
    assert (specs.cpu, specs.cpu_source, specs.likely_cpus) == (I7, CpuSource.TABLE, ())


def test_one_cpu_from_an_incomplete_list_is_only_likely() -> None:
    specs = complete("MSI Cyborg 15 RTX 4050", row(I7, full_list=False))
    assert (specs.cpu, specs.cpu_source, specs.likely_cpus) == ("unknown", CpuSource.UNKNOWN, (I7,))


def test_several_cpus_are_likely_even_if_the_ad_narrows_them_to_one() -> None:
    assert complete("MSI Cyborg 15 RTX 4050", row(I5, I7)).likely_cpus == (I5, I7)
    specs = complete("MSI Cyborg 15 i7 RTX 4050", row(I5, I7))
    assert (specs.cpu, specs.cpu_source, specs.likely_cpus) == ("Intel Core i7", CpuSource.AD, (I7,))


@pytest.mark.parametrize(
    "text",
    [
        "MSI Cyborg 15 i7-12650H RTX 4050",  # stated: the table has no say
        "MSI Cyborg 15 Ryzen 7 RTX 4050",  # the ad rules out every CPU of the table
        "MSI Cyborg 15 RTX 4060",  # another GPU
        "MSI Cyborg 15",  # GPU unknown
        "MSI RTX 4050",  # model unknown
        "MSI Cyborg 15 RTX 4050 i5-12450H i7-12650H",  # the ad contradicts itself
    ],
)
def test_nothing_is_added(text: str) -> None:
    before = extract_specs(text, "")
    assert complete_cpu(before, text, (row(I7),)) == before


def test_a_reference_in_the_ad_picks_its_own_row() -> None:
    table = (row(I5, full_list=False, reference="a12ve"), row(I7, full_list=False, reference="a13ve"), row(I5, I7))
    assert complete("MSI Cyborg 15 A13VE-218 RTX 4050", *table).likely_cpus == (I7,)
    assert complete("MSI Cyborg 15 RTX 4050", *table).likely_cpus == (I5, I7)
    assert complete("MSI Cyborg 15 RTX 4050", *table[:2]).likely_cpus == ()


def test_likely_cpus_are_never_used_to_match(settings: Settings) -> None:
    ad = clean_one(make_ad("MSI GF63 Thin 10UC", "i5 10eme gen, RTX 3050, 16 Go RAM"), settings)
    assert isinstance(ad, CleanAd)
    assert ad.specs.likely_cpus == ("Intel Core i5-10500H",)
    assert ad.specs.cpu == "Intel Core i5 gen 10"
    assert gpu_cpu_key(ad.specs) is None


def test_bundled_table_is_valid() -> None:
    rows = read_cpu_table(MODEL_CPUS_CSV)
    assert rows
    for entry in rows:
        assert entry.gpu in LAPTOP_VRAM_GB, entry
        assert extract_model(entry.model).value == entry.model, entry


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (f",MSI Cyborg 15,RTX 4050,{I7},yes,,2026-12-23", "source link"),
        (",MSI Cyborg 15,RTX 4050,Intel Core i7,yes,https://example.com,2026-12-23", "not a full CPU name"),
        (f",MSI Cyborg 15,RTX 4050,{I7},maybe,https://example.com,2026-12-23", "yes or no"),
        (f",,RTX 4050,{I7},yes,https://example.com,2026-12-23", "required"),
    ],
)
def test_bad_rows_are_refused(line: str, message: str, tmp_path: Path) -> None:
    path = tmp_path / "cpus.csv"
    path.write_text(f"{HEADER}{line}\n", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        read_cpu_table(path)


def test_model_names_are_spelled_the_way_the_extractor_spells_them() -> None:
    names = {row.model for row in read_cpu_table(MODEL_CPUS_CSV)}
    assert {name: extract_model(name).value for name in names} == {name: name for name in names}
