from __future__ import annotations

import pytest

from src.extract.cpu import extract_cpu, is_exact_cpu
from src.extract.gpu import extract_gpu, extract_gpu_wattage


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Intel® Core™ i7-13620H (13e gén)", "Intel Core i7-13620H"),
        ("core i7 13620h", "Intel Core i7-13620H"),
        ("i7 8750 H", "Intel Core i7-8750H"),
        ("core i 5 12500H", "Intel Core i5-12500H"),
        ("i7-1165G7 2.80GHz", "Intel Core i7-1165G7"),
        ("Intel Core Ultra 9 275HX", "Intel Core Ultra 9 275HX"),
        ("ULTRA 9-185H", "Intel Core Ultra 9 185H"),
        ("Intel Core 7 240H", "Intel Core 7 240H"),
        ("AMD Ryzen™ 7 7840HS", "AMD Ryzen 7 7840HS"),
        ("Ryzen 9-5900HX", "AMD Ryzen 9 5900HX"),
        ("R7-8845HS", "AMD Ryzen 7 8845HS"),
        ("Ryzen AI 9 HX 375", "AMD Ryzen AI 9 HX 375"),
        ("Ryzen AI 7 350", "AMD Ryzen AI 7 350"),
        ("Ryzen 7 260", "AMD Ryzen 7 260"),
        ("i7 12ème génération", "Intel Core i7 gen 12"),
        ("11th Gen Intel Core i5", "Intel Core i5 gen 11"),
        ("Core i7, très rapide", "Intel Core i7"),
        ("معالج i5 12450H", "Intel Core i5-12450H"),
        ("RTX 3050 ,I7 1360P,32go ram", "Intel Core i7-1360P"),
        ("ryzen 5 5600h,16go", "AMD Ryzen 5 5600H"),
        ("i7 12700h,2.3 ghz", "Intel Core i7-12700H"),
        ("Rayzen 7 5800H", "AMD Ryzen 7 5800H"),
        ("Processeur : i511gH", "Intel Core i5 gen 11"),
        ("i5 16g ram", "Intel Core i5"),  # RAM, not a generation
        ("Ryzen 7 4060", "AMD Ryzen 7"),  # a GPU number, not a CPU number
        ("i7 3200 MHz", "Intel Core i7"),  # RAM speed
        ("PC gamer puissant", "unknown"),
    ],
)
def test_cpu(text: str, expected: str) -> None:
    assert extract_cpu(description=text).value == expected


def test_cpu_part_number_refines_a_vague_title() -> None:
    assert extract_cpu("MSI i7", "Intel Core i7-12700H").value == "Intel Core i7-12700H"
    assert extract_cpu("PC i7 12ème gen", "i7-12700H").value == "Intel Core i7-12700H"
    assert extract_cpu("Laptop i9", "Core Ultra 9 185H").value == "Intel Core Ultra 9 185H"


@pytest.mark.parametrize(
    ("title", "description"),
    [("PC i7", "Intel Core i5-12450H"), ("PC i7 11eme gen", "i7-12700H"), ("i7-12700H", "i7-13620H")],
)
def test_cpu_conflict_is_unknown_and_reported(title: str, description: str) -> None:
    result = extract_cpu(title, description)
    assert result.value == "unknown"
    assert result.conflict is not None
    assert result.conflict.startswith("cpu: title says")


def test_exact_cpu() -> None:
    assert is_exact_cpu("Intel Core i7-12700H")
    assert is_exact_cpu("AMD Ryzen AI 7 350")
    assert not is_exact_cpu("Intel Core i7 gen 12")
    assert not is_exact_cpu("Intel Core i7")
    assert not is_exact_cpu("unknown")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("NVIDIA GeForce RTX™ 4060 8GB", "RTX 4060"),
        ("rtx4050", "RTX 4050"),
        ("4070rtx", "RTX 4070"),
        ("RTX 3050ti", "RTX 3050 Ti"),
        ("RTX 5070 Ti Laptop GPU", "RTX 5070 Ti"),
        ("NVIDIA 4050", "RTX 4050"),
        ("GPU 1650", "GTX 1650"),
        ("Gtx 965m 2gb", "GTX 965"),
        ("Radeon RX 6800M", "RX 6800M"),
        ("Quadro T1000 4 Go", "Quadro T1000"),
        ("RTX A1000", "RTX A1000"),
        ("Intel UHD Graphics", "unknown"),
        ("RTX", "unknown"),
        ("RTX 9999", "unknown"),
        ("RTX 2060, performances supérieures aux GTX 1660 Ti", "RTX 2060"),
    ],
)
def test_gpu(text: str, expected: str) -> None:
    assert extract_gpu(description=text).value == expected


def test_gpu_from_a_reference_with_one_fixed_spec() -> None:
    assert extract_gpu("MSI Cyborg 15 A13VF-1473XMA").value == "RTX 4060"
    assert extract_gpu("ASUS TUF FX505DT").value == "GTX 1650"


def test_gpu_is_not_guessed_from_a_model_sold_with_several() -> None:
    assert extract_gpu("MSI Cyborg 15").value == "unknown"
    assert extract_gpu("Acer Nitro 5 AN515").value == "unknown"


def test_gpu_conflict_between_title_and_description() -> None:
    result = extract_gpu("Strix G16 RTX 5060", "Carte graphique RTX 4060")
    assert result.value == "unknown"
    assert result.conflict == "gpu: title says RTX 5060, description says RTX 4060"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("RTX 3060 140W 6GB", 140),
        ("RTX 4070 Laptop GPU 8GB GDDR6 (140W)", 140),
        ("TGP 105W", 105),
        ("RTX 5070 8 Go\nPuissance graphique maximale : 115 W avec Dynamic Boost", 115),
        ("RTX 5080 (16 Go GDDR7, version pleine puissance, 150 W)", 150),
        ("RTX 3050 4 Go, chargeur 180W", "unknown"),
        ("RTX 4060\nChargeur d'origine 230W", "unknown"),
        ("Alimentation 240 W", "unknown"),
        ("RTX 4060", "unknown"),
    ],
)
def test_gpu_wattage_is_never_the_charger(text: str, expected: object) -> None:
    assert extract_gpu_wattage(description=text).value == expected
