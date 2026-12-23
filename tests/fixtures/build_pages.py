"""Writes the synthetic saved pages used by the tests.

    python -m tests.fixtures.build_pages

Every ad here is invented. The JSON mirrors the layout of a real Avito search page,
including the seller block, so that the tests can prove it is dropped. The phone
number is from a deliberately impossible range (all zeros).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
PAGES = [HERE / "synthetic_page_1.html", HERE / "synthetic_page_2.html"]
SELLER_NAME = "Vendeur Fictif"
FAKE_PHONE = "0600000000"

_LABELS = {"PRIVATE": "Particulier", "STORE": "Boutique"}


def ad(
    ad_id: int, title: str, description: str, price: int | None,
    condition: str | None = "Très bon", seller: str = "PRIVATE", day: int = 10, city: str = "Rabat",
) -> dict[str, Any]:  # fmt: skip
    return locals()


# Six used Katana 15 with one configuration each, so the exact match has data.
_KATANA = "Processeur : Intel Core i7-12650H\nCarte graphique : NVIDIA GeForce RTX 4060 8 Go GDDR6\n"
KATANAS = [
    ad(1001, "PC portable gamer MSI Katana 15", _KATANA + "RAM : 16 Go DDR5\nStockage : 512 Go SSD NVMe\nJamais eu de souci, annonce A", 9000, day=1),
    ad(1002, "MSI Katana 15 RTX 4060", _KATANA + "Mémoire vive : 32 Go DDR5\nSSD NVMe 1 To\nVendu avec sa sacoche, annonce B", 10500, day=2, seller="STORE"),
    ad(1003, "MSI Katana 15 i7 16Go 512Go", _KATANA + "16 Go de RAM\nSSD : 512 Go\nÉcran 15,6 pouces Full HD 144 Hz, annonce C", 8800, day=3),
    ad(1004, "Laptop gamer MSI Katana 15", _KATANA + "RAM 8 Go DDR5\nSSD 512 Go\nPeu utilisé, annonce D", 8000, "Bon", day=4),
    ad(1005, "MSI Katana 15 gaming", _KATANA + "RAM: 16GB, Storage: 1TB SSD\nTGP 105W, annonce E", 9600, day=5, seller="STORE"),
    ad(1006, "PC gamer MSI Katana 15 comme neuf", _KATANA + "16 Go RAM / 512 Go SSD\nQuelques rayures sur le capot, annonce F", 9200, None, day=6),
]  # fmt: skip

# Same chips in other machines: only the wider gpu+cpu level can use these.
_CHIPS = "Core i5-11400H, RTX 3050 4 Go VRAM, 16 Go RAM, 512 Go SSD. "
SAME_CHIPS = [
    ad(1101, "HP Victus 16 i5 RTX 3050", _CHIPS + "Premier propriétaire, vente cause double emploi.", 6500, day=1),
    ad(1102, "Acer Nitro 5 i5 RTX 3050", _CHIPS + "Batterie en bon état, chargeur d'origine 180W.", 6200, day=2),
    ad(1103, "Dell G15 5511 RTX 3050", _CHIPS + "Très propre, visible à Agdal.", 6400, day=3),
    ad(1104, "ASUS TUF Gaming F15 RTX 3050", _CHIPS + "Clavier rétroéclairé, prix négociable.", 6800, day=4),
    ad(1105, "MSI GF63 Thin RTX 3050", _CHIPS + "Utilisé 10 mois, facture disponible.", 6000, day=5, seller="STORE"),
]  # fmt: skip

OTHERS = [
    ad(1201, "MSI Katana 15 neuf sous emballage", _KATANA + "16 Go DDR5, 512 Go SSD. Neuf, garantie 1 an.", 13500, "Neuf", "STORE", 7),
    ad(1202, "PC portable gamer HP Omen 16", "Ryzen 7 7840HS, RTX 4070 8 Go, 32 Go RAM, SSD 1 To", 14000, day=8),
    # Not usable, one for each rejection reason.
    ad(1301, "Chargeur PC portable gamer Asus 180W", "Chargeur d'origine", 450, "Neuf", "STORE"),
    ad(1302, "Dell XPS 13 i7-1165G7", "Intel Iris Xe, 16 Go RAM, 512 Go SSD", 6500),
    ad(1303, "Recherche PC portable gamer RTX 3060", "Budget 6000 DH", 6000, None),
    ad(1304, "PC portable gamer Lenovo Legion 5", "RTX 3060, prix à discuter en privé", None),
    ad(1305, "Acer Nitro 5 RTX 3060", "i7-11800H, 16 Go RAM. Prix sur demande", 1111),
    ad(1306, "HP Victus 15 RTX 4050 à crédit", "900 DH par mois pendant 12 mois, i5-12450H", 900, "Neuf", "STORE"),
    ad(1307, "3 PC portables gamer", "MSI, Asus et HP, lot complet", 15000),
    ad(1308, "PC gamer complet", "Ryzen 5 5600, RTX 3060, boitier Corsair, alimentation 650W", 7000),
    ad(1309, "PS5 et PC portable gamer", "Pack console et laptop", 9000),
    # The same laptop posted again later, cheaper: the newer one must win.
    ad(1310, "MSI Katana 15 RTX 4060 URGENT", _KATANA + "16 Go de RAM\nSSD : 512 Go\nÉcran 15,6 pouces Full HD 144 Hz, annonce C", 8600, day=9),
]  # fmt: skip


def _listed(item: dict[str, Any]) -> dict[str, Any]:
    price = item["price"]
    condition = item["condition"]
    return {
        "id": str(item["ad_id"]),
        "listId": str(item["ad_id"] + 50000),
        "subject": item["title"],
        "description": item["description"],
        "seller": {
            "id": "1", "type": item["seller"], "name": SELLER_NAME,
            "phone": {"number": FAKE_PHONE, "verified": True},
        },
        "price": {} if price is None else {"value": price, "currency": "DH"},
        "params": {
            "secondary": [{"key": "misc_condition", "label": "État", "value": condition}] if condition else []
        },
        "location": item["city"],
        "date": "il y a 2 semaines",
        "isShop": item["seller"] == "STORE",
    }  # fmt: skip


def _detail(item: dict[str, Any]) -> dict[str, Any]:
    price = item["price"]
    condition = item["condition"]
    return {
        "adId": str(item["ad_id"]),
        "listId": str(item["ad_id"] + 50000),
        "title": item["title"],
        "description": item["description"],
        "price": None if price is None else {"withCurrency": f"{price} DH", "withoutCurrency": price},
        "params": {
            "secondary": [{"id": "misc_condition", "name": "État", "textValue": condition}] if condition else None
        },
        "seller": {"accountId": "1", "name": SELLER_NAME, "phone": {"number": FAKE_PHONE}},
        "sellerType": item["seller"],
        "location": {"city": {"id": "1", "name": item["city"]}, "area": None},
        "listTime": f"2026-12-{item['day']:02d}T10:00:00Z",
    }


def next_data(ads: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "props": {
            "pageProps": {
                "componentProps": {
                    "ads": {"ads": [_listed(a) for a in ads], "totalListingAds": len(ads)},
                    "facetedSearchResponse": {"ads": {"details": [_detail(a) for a in ads]}},
                }
            }
        }
    }


def page(data: dict[str, Any]) -> str:
    # "</" is escaped as on the real site, or a description could close the tag.
    payload = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return (
        "<!DOCTYPE html>\n<!-- Synthetic test page: every ad is invented. -->\n"
        '<html lang="fr"><head><title>Page de test</title></head><body>\n'
        f'<script id="__NEXT_DATA__" type="application/json">{payload}</script>\n</body></html>\n'
    )


def main() -> None:
    PAGES[0].write_text(page(next_data([*KATANAS, *OTHERS[:7]])), encoding="utf-8")
    # The second page repeats one ad of the first, as real result pages do.
    PAGES[1].write_text(page(next_data([*SAME_CHIPS, *OTHERS[7:], KATANAS[0]])), encoding="utf-8")


if __name__ == "__main__":
    main()
