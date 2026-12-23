from __future__ import annotations

from dataclasses import replace

import pytest

from src.clean.pipeline import CleanResult, clean_ads, clean_one
from src.clean.price_text import find_asking_price
from src.config import Settings
from src.models import CleanAd, RawAd, RejectionReason
from tests.conftest import make_ad

R = RejectionReason


@pytest.mark.parametrize(
    ("title", "description", "price", "reason"),
    [
        ("Chargeur PC portable gamer Asus", "", 500, R.ACCESSORY),
        ("Asus Chargeur Adaptateur PC portable", "", 500, R.ACCESSORY),
        ("Sac à dos gaming pour PC portable", "", 900, R.ACCESSORY),
        ("Ram DDR5 32GB", "pour PC portable", 2700, R.ACCESSORY),
        ("كرسي جيمنج", "", 1400, R.ACCESSORY),
        ("Recherche PC gamer", "", 4000, R.WANTED),
        ("PC portable gamer", "Je cherche un pc portable gamer RTX 3060", 4000, R.WANTED),
        ("kan9leb 3la pc gamer", "", 4000, R.WANTED),
        ("Achète PC portable gamer", "", 4000, R.WANTED),
        ("J'achète vos pc gamer portable", "RTX 3060 minimum", 4000, R.WANTED),
        ("Achat pc portable gamer", "", 4000, R.WANTED),
        ("PC gamer", "RTX 3060, boitier NZXT, alimentation 650W", 7000, R.NOT_A_LAPTOP),
        ("PC gamer RTX 2060 Super", "", 4500, R.NOT_A_LAPTOP),
        ("PC gamer Ryzen 5 5600X RTX 3060", "", 7000, R.NOT_A_LAPTOP),
        ("HP Omen 25L RTX 3070", "i7 12700, 16 Go", 9000, R.NOT_A_LAPTOP),
        ("HP Victus 15L RTX 3060", "", 8000, R.NOT_A_LAPTOP),
        ("Alienware Aurora R13 RTX 3080", "", 15000, R.NOT_A_LAPTOP),
        ("Lenovo Legion Tower 5 RTX 3070", "", 9000, R.NOT_A_LAPTOP),
        ("MSI Katana 15 chargeur 240W", "Original", 900, R.ACCESSORY),
        ("Carte graphique Asus TUF RTX 3070", "", 3500, R.ACCESSORY),
        ("Clavier et souris gamer Asus TUF", "", 900, R.ACCESSORY),
        ("PS5 et PC portable gamer", "", 9000, R.BUNDLE),
        ("2 PC portables gamer", "", 9000, R.MULTI_LAPTOP),
        ("PC gamer", "Plusieurs PC portables gamer disponibles", 9000, R.MULTI_LAPTOP),
        ("PC portable gamer", "15000 DH : RTX 4070, i7\n\n9000 DH : RTX 4050, i5", 9000, R.MULTI_LAPTOP),
        ("Livraison partout au Maroc", "PC portable gamer", 9000, R.ACCESSORY),
        ("HP Victus 15 RTX 4050", "", None, R.MISSING_PRICE),
        ("HP Victus 15 RTX 4050", "", 1, R.FAKE_PRICE),
        ("HP Victus 15 RTX 4050", "", 1111, R.FAKE_PRICE),
        ("HP Victus 15 RTX 4050", "", 12345, R.FAKE_PRICE),
        ("HP Victus 15 RTX 4050", "", 999999, R.FAKE_PRICE),
        ("HP Victus 15 RTX 4050", "900 DH par mois", 900, R.MONTHLY_INSTALMENT),
        ("HP Victus 15 RTX 4050 1200dh/mois", "", 1200, R.MONTHLY_INSTALMENT),
        ("Lenovo ThinkPad T14", "i7-10510U", 3000, R.NON_GAMING),
        ("PC portable gamer", "Quadro T1000", 5700, R.NON_GAMING),
        ("PC portable gamer", "i7-1165G7, Intel Iris Xe", 3000, R.NON_GAMING),
    ],
)
def test_rejections(
    title: str, description: str, price: int | None, reason: R, settings: Settings
) -> None:
    assert clean_one(make_ad(title, description, price), settings) == reason


@pytest.mark.parametrize(
    ("title", "description"),
    [
        ("Asus TUF F15 16 Go RAM RTX 3050", "chargeur original, souris et sac offerts"),
        ("HP Victus 15 RTX 4050", "Pour ceux qui recherchent la puissance"),
        ("HP Victus 15 RTX 4050", "Échange possible contre PC portable + 2000 DH"),
        ("HP Victus 15 RTX 4050", "Facilité de paiement 700 DH par mois"),
        ("HP Victus 15 RTX 4050", "Utilisé 10 mois, garantie 2 mois"),
        ("Acer Nitro 5 PC portable gamer", "RTX 3060"),
        ("PC portable gamer", "très bonne machine"),
        ("Livraison gratuite PC HP Victus 15", "RTX 4050"),
        ("HP Victus 15 RTX 4050", "8000 DH : dernier prix"),
        ("HP Victus 15 RTX 4050", "Acheté il y a 6 mois chez Electroplanet, facture disponible"),
        ("Acheté neuf : HP Victus 15 RTX 4050", ""),
        ("HP Victus 15 RTX 4050", "Je cherche un échange contre un PC fixe"),
        ("PC portable gamer", "Je cherche à vendre mon PC, RTX 3060"),
        ("MSI Katana 15 RTX 4060", "i7 13ème génération, alimentation 200W d'origine"),
        ("HP Victus 15 RTX 4050", "Support Cooler Master offert"),
        ("MSI Katana 15 processeur i7 carte graphique RTX 4060", ""),
        ("Asus TUF RTX 3050 avec souris", ""),
        ("Lenovo Legion i7-12700H RTX 3060 + sacoche", ""),
        ("MSI GE66 Ryzen 9 7945HX3D RTX 4090", ""),
    ],
)
def test_traps_that_must_be_kept(title: str, description: str, settings: Settings) -> None:
    outcome = clean_one(make_ad(title, description), settings)
    assert isinstance(outcome, CleanAd)
    assert outcome.price == 8000


@pytest.mark.parametrize(("price", "kept"), [(9999, True), (99999, False), (8888, False), (9998, True)])
def test_9999_is_a_shop_price_and_not_a_placeholder(price: int, kept: bool, settings: Settings) -> None:
    assert isinstance(clean_one(make_ad("HP Victus 15 RTX 4050", price=price), settings), CleanAd) == kept


def test_every_rejection_is_counted(raw_ads: list[RawAd], cleaned: CleanResult) -> None:
    assert cleaned.total == len(raw_ads) == 24
    assert cleaned.rejection_counts() == {
        "duplicate_or_repost": 2, "accessory": 1, "bundle_with_other_goods": 1, "fake_price": 1,
        "missing_price": 1, "monthly_instalment": 1, "multi_laptop": 1, "non_gaming_laptop": 1,
        "not_a_laptop": 1, "wanted_ad": 1,
    }  # fmt: skip


def test_the_latest_repost_is_kept(cleaned: CleanResult) -> None:
    kept = {ad.id: ad.price for ad in cleaned.accepted}
    assert kept["1310"] == 8600
    assert "1003" not in kept


def test_an_old_copy_does_not_outlive_a_change_to_the_ad(settings: Settings) -> None:
    title = "HP Victus 15 RTX 4050"
    old = make_ad(title, price=8000, date="2026-12-01T00:00:00Z")
    for changed in (replace(old, price=1), replace(old, price=None), replace(old, title="Cherche " + title)):
        result = clean_ads([old, replace(changed, date="2026-12-20T00:00:00Z")], settings)
        assert result.accepted == []
        assert R.DUPLICATE in {ad.reason for ad in result.rejected}


def test_the_copy_that_is_kept_does_not_depend_on_reading_order(settings: Settings) -> None:
    copies = [
        make_ad("HP Victus 15 RTX 4050", text, price, condition=condition)
        for text in ("i5-12450H", "i5-13420H", "i7-13620H")
        for price in (8000, 7500, None)
        for condition in ("Bon", "Très bon")
    ]
    orders = (copies, copies[::-1], copies[4:] + copies[:4])
    assert len({clean_ads(order, settings).accepted[0].specs for order in orders}) == 1
    assert clean_ads(copies, settings).accepted[0].price == 7500


def test_short_ads_are_not_merged_as_reposts(settings: Settings) -> None:
    text = "RTX 3060 16 Go RAM"
    ads = [make_ad("PC portable gamer", text, 7000, id="1"), make_ad("PC portable gamer", text, 7500, id="2")]
    assert len(clean_ads(ads, settings).accepted) == 2


def test_one_shop_text_under_several_laptops_is_not_a_repost(settings: Settings) -> None:
    text = "Garantie 6 mois. Livraison partout au Maroc, paiement à la livraison. Derb Ghallef, Casablanca."
    ads = [
        make_ad("MSI Katana 15 i7-12650H RTX 4060 16 Go RAM", text, 9500, id="1"),
        make_ad("HP Victus 15 i5-12450H RTX 3050 8 Go RAM", text, 6000, id="2"),
        make_ad("MSI Katana 15 i7-12650H RTX 4060 16 Go RAM PROMO", text, 9200, id="3"),
    ]
    result = clean_ads(ads, settings)
    assert {ad.id for ad in result.accepted} == {"2", "3"}  # 3 is 1 posted again, cheaper
    assert [(ad.id, ad.reason) for ad in result.rejected] == [("1", R.DUPLICATE)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Prix : 7 800 DH", 7800),
        ("HP Victus 8500dh", 8500),
        ("15.000 DH prix fixe", 15000),
        ("الثمن ٧٥٠٠ درهم", 7500),
        ("8000 DH, échange possible contre PC + 2000 DH", 8000),
        ("24 500 DH au lieu de 27 900 DH", 24500),
        ("Échange contre PC + 2000 DH", "unknown"),
        ("900 DH par mois", "unknown"),
        ("RTX 4060 16 Go 512 Go", "unknown"),
        ("7000 DH ou 8000 DH", "unknown"),
        ("Meilleur prix PC gamer RTX 4060 16 Go RAM 9500 DH", 9500),
        ("Prix choc RTX 3050 6500 DH", 6500),
        ("Prix i5 12450H 7000 DH", 7000),
        ("Prix HP Victus 15 512 Go 9000 DH", 9000),
        ("Meilleur prix PC gamer RTX 4060", "unknown"),
        ("Prix neuf : 15000 DH, je le vends à 9000 DH", 9000),
        ("Prix d'achat 14 000 DH\nVendu 9 000 DH", 9000),
        ("Prix en magasin 15 000 DH, je vends 9 500 DH", 9500),
        ("Prix 9500 DH (neuf 14000 DH)", 9500),
        ("Prix d'achat 14 000 DH", "unknown"),
        ("Prix pour ce PC neuf 9500 DH", 9500),
    ],
)
def test_asking_price_in_text(text: str, expected: object) -> None:
    assert find_asking_price(text).value == expected
