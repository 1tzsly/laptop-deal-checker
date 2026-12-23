from __future__ import annotations

import csv
import time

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
        ("MSI Prestige 16 AI Studio", "MSI", "MSI Prestige 16 AI Studio"),
        ("MSI Vector 16 HX AI", "MSI", "MSI Vector 16 HX AI"),
        ("MSI Vector 16 2025HX", "MSI", "MSI Vector 16 HX"),
        ("MSI Pulse 16 AI 9 HX 370", "MSI", "MSI Pulse 16"),  # the AI belongs to the CPU
        ("MSI GP68HX", "MSI", "MSI Vector GP68 HX"),
        ("MSI GE76", "MSI", "MSI Raider GE76"),
        ("Acer Helios Neo 16 AI", "Acer", "Acer Predator Helios Neo 16 AI"),
        ("Medion Erazer Major 16 X1", "Medion", "Medion Erazer Major 16 X1"),
        ("Medion Erazer Major 16", "Medion", "Medion Erazer Major 16"),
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


@pytest.mark.parametrize("short", ["MSI Vector 16", "MSI Vector 16 HX"])
def test_a_shorter_model_name_does_not_contradict_the_full_one(short: str) -> None:
    assert extract_model(short, "Modèle : MSI Vector 16 HX AI").value == "MSI Vector 16 HX AI"
    assert extract_model("MSI Stealth 16 Studio", "Stealth 16 AI Studio").value == "MSI Stealth 16 AI Studio"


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
        ("Dalle WQXGA, soit 1920 x 1200", "unknown", "1920x1200", "unknown"),
        ("Full HD+ 120 Hz", "unknown", "1920x1200", 120),
        ("Intel UHD Graphics, RAM 3200 MHz", "unknown", "unknown", "unknown"),
        ("Idéal pour jeux en 4K", "unknown", "unknown", "unknown"),
        ("Fréquence 144 Hz\nSortie HDMI : 4K à 60 Hz", "unknown", "unknown", 144),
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


def test_a_long_ad_about_gaming_is_read_quickly() -> None:
    started = time.perf_counter()
    extract_screen_resolution(description="gaming jeux " * 700)  # 8 400 characters
    assert time.perf_counter() - started < 1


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
        ("Très bon", "la batterie ne fonctionne plus", "damaged"),
        ("Endommagé", "en très bon état", "unknown"),
        ("unknown", "Écran cassé, sinon aucun problème", "damaged"),
        ("Très bon", "Aucun écran cassé, tout fonctionne", "very_good"),
        ("Très bon", "Pas d'écran cassé ni rayure", "very_good"),
        ("Très bon", "Rien en panne", "very_good"),
        ("Très bon", "Le PC n'est pas en panne", "very_good"),
        ("unknown", "PC pas neuf mais propre", "unknown"),
        ("unknown", "Ce PC coûte 15000 DH neuf", "unknown"),
        ("unknown", "PC acheté 15000 DH neuf à Electroplanet", "unknown"),
        ("unknown", "Acheté il y a 2 semaines, comme neuf", "like_new"),
        ("unknown", "PC acheté hier, neuf sous emballage", "new"),
    ],
)
def test_condition(declared: str, text: str, expected: str) -> None:
    assert extract_condition(declared, "PC portable gamer", text).value == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Batterie HS", "damaged"),
        ("batterie : à remplacer", "damaged"),
        ("the battery is dead", "damaged"),
        ("batterie ne tient plus la charge", "damaged"),
        ("vendu sans batterie", "damaged"),
        ("batterie mayta", "damaged"),
        ("البطارية ميتة", "damaged"),
        ("batterie santé 71%", "good"),
        ("Battery health: 79.5 %", "good"),
        ("72% de batterie", "good"),
        ("batterie fatiguée", "good"),
        ("la batterie ne tient pas longtemps", "good"),
        ("petit souci de batterie", "good"),
        ("batterie 80%", "very_good"),
        ("Batterie 85-90%", "very_good"),
        ("batterie morte remplacée par une neuve", "very_good"),
        ("batterie facile à changer", "very_good"),
        ("aucun problème de batterie", "very_good"),
        ("fonctionne aussi sans batterie", "very_good"),
        ("batterie : charge rapide 50% en 30 min", "very_good"),
        ("batterie limitée à 60% par le logiciel", "very_good"),
        ("batterie ne charge pas plus de 80%, réglage du constructeur", "very_good"),
        ("batterie 6 cellules 70 Wh", "very_good"),
        ("écran 72% NTSC, batterie correcte", "very_good"),
    ],
)
def test_battery_changes_the_condition(text: str, expected: str) -> None:
    assert extract_condition("Très bon", "PC portable gamer", text).value == expected


def test_a_worn_battery_only_lowers_the_condition() -> None:
    assert extract_condition("Correct", "", "batterie 60%").value == "fair"
    assert extract_condition("Neuf", "", "batterie 60%").value == "good"
    assert extract_condition("unknown", "", "batterie 60%").value == "unknown"
    assert extract_condition("unknown", "", "batterie morte").value == "damaged"


def test_screen_typos_and_short_forms() -> None:
    assert extract_screen_hz("", "écran 165g hz").value == "unknown"
    assert extract_screen_hz("", "écran 165d Hz").value == 165
    assert extract_screen_hz("", "bus 120 MHz, 100k Hz").value == "unknown"
    assert extract_screen_size("", "Écran : 18 WQXGA").value == 18.0
    assert extract_screen_size("", "Écran 16 (2560x1600)").value == 16.0
    assert extract_screen_size("", "Écran 16 millions de couleurs").value == "unknown"
