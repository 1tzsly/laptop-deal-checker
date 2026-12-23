from __future__ import annotations

import pytest

from src.normalize import fingerprint_text, fold


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Mémoire Vive : 16 Go", "memoire vive : 16 go"),
        ("RTX™ 4060", "rtx 4060"),
        ("13ᵉ génération", "13e generation"),
        ("Écran 15,6″", 'ecran 15,6"'),
        ("8 Go × 2", "8 go x 2"),
        ("🎮 RTX 4060 💾 16 Go", "rtx 4060\n16 go"),
        ("16GB DDR5&#x20;", "16gb ddr5"),
        ("رام ١٦ جيجا", "ram 16 go"),
        ("الثمن 7500 درهم", "prix 7500 dh"),
        ("لابتوب كيمر للبيع", "pc portable gamer a vendre"),
        ("بحال الجديد", "comme neuf"),
        ("كنقلب على لابتوب", "je cherche pc portable"),
        ("kan9leb 3la pc gamer", "je cherche pc gamer"),
        ("laptop bhal jdid", "laptop comme neuf"),
        ("pc ba9i jdid", "pc encore neuf"),
    ],
)
def test_fold(raw: str, expected: str) -> None:
    assert fold(raw) == expected
    assert fold(expected) == expected  # idempotent


def test_arabic_words_are_only_replaced_whole() -> None:
    assert "ram" not in fold("برامج")  # "programmes" contains the letters of "رام"


def test_fingerprint_ignores_cosmetic_edits() -> None:
    assert fingerprint_text("🔥 MSI Katana 15 !!") == fingerprint_text("msi  KATANA-15")
