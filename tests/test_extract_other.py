from __future__ import annotations

import csv

import pytest

from src.config import MODEL_SPECS_CSV
from src.extract.condition import extract_condition
from src.extract.gpu import LAPTOP_VRAM_GB
from src.extract.lookup import load_sku_table
from src.extract.model import extract_brand, extract_model
from src.extract.screen import extract_screen_hz, extract_screen_resolution, extract_screen_size


@pytest.mark.parametrize(
    ("text", "brand", "model"),
    [
        ("MSI Katana 15 HX B14WGK", "MSI", "MSI Katana 15 HX"),
        ("msi katana15", "MSI", "MSI Katana 15"),
        ("Asus Tuf Gaming F15", "ASUS", "ASUS TUF Gaming F15"),
        ("PC Asus ROG STRIXG16", "ASUS", "ASUS ROG Strix G16"),
        ("HP Victus 15 fa2013dx", "HP", "HP Victus 15"),
        ("HPOMEN 16", "HP", "HP Omen 16"),
        ("HP OMEN MAX 16", "HP", "HP Omen Max 16"),
        ("Lenovo Legion 5 Pro", "Lenovo", "Lenovo Legion 5 Pro"),
        ("Lenovo Legion Pro 5", "Lenovo", "Lenovo Legion Pro 5"),
        ("Legion 5", "Lenovo", "Lenovo Legion 5"),
        ("Acer Nitro V15", "Acer", "Acer Nitro V 15"),
        ("Predator Helios 300", "Acer", "Acer Predator Helios 300"),
        ("PC Gamer Dell G15 5511", "Dell", "Dell G15"),
        ("Alienware M17 R5", "Dell", "Alienware M17"),
        ("ASUS ROG Strix G713QM", "ASUS", "ASUS ROG Strix G17"),
        ("ROG STRIX\nG16\nRTX 4070", "ASUS", "ASUS ROG Strix G16"),
        ("ROG Strix Scar, G16 et G18 en stock", "ASUS", "unknown"),
        ("ASUS FX505DT", "ASUS", "ASUS TUF Gaming FX505"),
        ("Asus FX507ZM", "ASUS", "ASUS TUF Gaming F15"),
        ("ASUS GL553VE", "ASUS", "ASUS ROG GL553"),
        ("Asus G751JT", "ASUS", "ASUS ROG G751"),
        ("Asus X550VX", "ASUS", "ASUS X550"),
        ("Asus Vivobook 16X", "ASUS", "ASUS Vivobook 16X"),
        ("Asus Vivobook Pro 15", "ASUS", "ASUS Vivobook Pro 15"),
        ("Lenovo LOQ 82XV", "Lenovo", "Lenovo LOQ 15"),
        ("IdeaPad L340-17IRH", "Lenovo", "Lenovo IdeaPad L340"),
        ("Lenovo IdeaPad 5 Pro 14", "Lenovo", "Lenovo IdeaPad 5 Pro 14"),
        ("MSI Alpha 15", "MSI", "MSI Alpha 15"),
        ("MSI Prestige 16 AI Studio", "MSI", "MSI Prestige 16 Studio"),
        ("HP Omen X2S", "HP", "HP Omen X 2S"),
        ("Mechrevo Yaoshi 16 Pro", "Mechrevo", "Mechrevo Yaoshi 16 Pro"),
        ("Asus ROG Strix", "ASUS", "unknown"),  # a family, not a model
        ("PC gamer HP Omen", "HP", "unknown"),
        ("PC portable gamer", "unknown", "unknown"),
    ],
)
def test_brand_and_model(text: str, brand: str, model: str) -> None:
    assert extract_brand(text).value == brand
    assert extract_model(text).value == model


def test_strix_g15_is_not_a_dell_g15() -> None:
    assert extract_model("ROG Strix G15 Ryzen 9").value == "ASUS ROG Strix G15"


def test_more_precise_model_name_wins() -> None:
    assert extract_model("MSI Katana 15 i7", "Modèle : MSI Katana 15 HX").value == "MSI Katana 15 HX"


def test_model_conflict() -> None:
    result = extract_model("HP Victus 15", "HP Victus 16 en bon état")
    assert result.value == "unknown"
    assert result.conflict is not None


def test_lookup_table_is_well_formed() -> None:
    with MODEL_SPECS_CSV.open(encoding="utf-8", newline="") as handle:
        assert len(load_sku_table()) == len(list(csv.DictReader(handle)))
    for sku in load_sku_table().values():
        assert not sku.gpu or sku.gpu in LAPTOP_VRAM_GB, sku
        assert sku.gpu or sku.model or sku.screen_size, sku
        assert not sku.model or extract_model(sku.model).value == sku.model, sku


@pytest.mark.parametrize(
    ("text", "size", "resolution", "hz"),
    [
        ('Écran 15,6" FHD 144 Hz', 15.6, "1920x1080", 144),
        ("17.3 pouces QHD 165Hz", 17.3, "2560x1440", 165),
        ("16 pouces WQXGA 2560 x 1600 240 Hz", 16.0, "2560x1600", 240),
        ("16 IPS WQXGA (1920 x 1200)", "unknown", "1920x1200", "unknown"),
        ("Full HD+ 120 Hz", "unknown", "1920x1200", 120),
        ("Intel UHD Graphics, RAM 3200 MHz", "unknown", "unknown", "unknown"),
        ("Idéal pour jeux en 4K", "unknown", "unknown", "unknown"),
        ("Fréquence 144 Hz\nHDMI 2.1 compatible 4K à 60 Hz", "unknown", "unknown", 144),
        ("RTX 3060, 15.6 144hz", 15.6, "unknown", 144),
        ("Taux de rafraîchissement.165 hz", "unknown", "unknown", 165),
        ("écran 100 Hertz", "unknown", "unknown", 100),
        ("144 Hz, much smoother than 60 Hz", "unknown", "unknown", 144),
        ('PC gaming (17,3" QHD 240 Hz)', 17.3, "2560x1440", 240),
        ("PC gaming avec un écran Full HD 144 Hz", "unknown", "1920x1080", 144),
        ("écran 2K", "unknown", "unknown", "unknown"),  # 2K has several meanings
    ],
)
def test_screen(text: str, size: object, resolution: str, hz: object) -> None:
    assert extract_screen_size(description=text).value == size
    assert extract_screen_resolution(description=text).value == resolution
    assert extract_screen_hz(description=text).value == hz


def test_rounded_screen_size_does_not_conflict() -> None:
    assert extract_screen_size("PC 15 pouces", "écran 15.6 pouces").value == 15.6


@pytest.mark.parametrize(
    ("declared", "text", "expected"),
    [
        ("Neuf", "", "new"),
        ("Très bon", "", "very_good"),
        ("Correct", "", "fair"),
        ("unknown", "", "unknown"),
        ("unknown", "Neuf sous emballage", "new"),
        ("unknown", "jamais utilisé, neuf", "new"),
        ("unknown", "PC comme neuf", "like_new"),
        ("unknown", "bhal jdid", "like_new"),
        ("unknown", "En très bon état", "very_good"),
        ("unknown", "حالة ممتازة", "very_good"),
        ("unknown", "الحالة جيدة", "good"),
        ("unknown", "PC en panne pour pièces", "damaged"),
        ("unknown", "En bon état, aucune panne", "good"),
        ("Très bon", "Neuf sous emballage", "new"),  # must not enter the used market
        ("Neuf", "utilisé 2 mois", "like_new"),
        ("Très bon", "Batterie neuve", "very_good"),
        ("Très bon", "Acheté neuf à 15000 DH", "very_good"),
        ("Très bon", "la batterie ne fonctionne plus", "very_good"),
        ("Endommagé", "en très bon état", "unknown"),
    ],
)
def test_condition(declared: str, text: str, expected: str) -> None:
    assert extract_condition(declared, "PC portable gamer", text).value == expected
