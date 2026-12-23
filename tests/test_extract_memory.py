from __future__ import annotations

import pytest

from src.extract.capacity import extract_ram, extract_storage


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("16 Go DDR5", 16),
        ("RAM : 32 Go", 32),
        ("Mémoire Vive (RAM) : 16 Go", 16),
        ("RAM installée 16,0 Go", 16),
        ("16 ram", 16),
        ("32gbram", 32),
        ("DDR4 16GB", 16),
        ("16 Go DDR5 (8 Go x 2)", 16),
        ("RAM 2x8 Go DDR4", 16),
        ("24 Go RAM (16 Go + 8 Go)", 24),
        ("16/512", 16),
        ("32/1tb", 32),
        ("رام 16 جيجا", 16),
        ("RAM 8 Go extensible jusqu'à 64 Go", 8),
        ("i7/16ddr4/512gb", 16),
        ("RTX 2060 Max-Q 16 Go RAM", 16),  # "Max-Q" is a kind of GPU, not a maximum
        ("GTX 1650 Max Q, 8Go/512Go", 8),
        ("RAM max 64 Go", "unknown"),
        ("RAM 8+8 Go DDR4", 16),
        ("RAM : 8 Go + 8 Go", 16),
        ("16 Go (8+8) RAM", 16),
        ("RTX 3050 4 Go + 16 Go RAM", 16),
        ("RTX 4060 8 Go + 8 Go RAM", 8),
        ("RAM 16 Go + 8 Go DDR5", 24),
        ("RTX 4060 8 Go/512 Go SSD/16 Go RAM", 16),  # 8 Go is the GPU's own memory
        ("RTX 4060 16/512", 16),
        ("RTX 3050 8/512", 8),
        ("i5-12450H/8GB/512GB SSD/RTX 3050", 8),
        ("i7/16/512/RTX 4060", 16),
        ("RTX 4060/16Go RAM/1To SSD", 16),
        ("8/16 Go RAM", "unknown"),  # a choice of two sizes
        ("Asus TUF, RAM 8/16 Go", "unknown"),
        ("GTX 1650 RAM 8+8 Go", 16),
        ("RTX3050 8+8 Go ram 512", 16),
        ("RAM (8+8 Go)", 16),
        ("RAM 16 Go + 4 Go VRAM", 16),
        ("RAM 16 Go + 4 Go carte graphique", 16),
        ("RAM DDR4, 512 Go SSD", "unknown"),
        ("512 Go SSD", "unknown"),
    ],
)
def test_ram(text: str, expected: object) -> None:
    assert extract_ram(description=text).value == expected


@pytest.mark.parametrize(
    "text",
    [
        "RTX 3060 6 Go GDDR6\n16 Go RAM",
        "RTX 4060 (8 Go VRAM), RAM 16 Go",
        "VRAM : 8 Go\nRAM : 16 Go",
        "RTX 4070 8Go / 16 Go DDR5",
        "RTX 5080 16 Go GDDR7 et 16 Go DDR5",
        "16 Go de RAM, 6 Go de mémoire vidéo",
        "RTX 5060, 8GB de mémoire graphique, 16GB DDR5",
        "GTX 1650 4GB 16GB RAM",
        "RTX 5070, 8 Go de mémoire dédiée\nRAM : 16 Go",
        "RAM 16 Go\nCarte graphique de 4 Go de mémoire",
        "RAM 16GB DDR5, RTX 4060 8GB DDR6",
    ],
)
def test_vram_is_not_ram(text: str) -> None:
    result = extract_ram(description=text)
    assert (result.value, result.conflict) == (16, None)


def test_vram_alone_leaves_ram_unknown() -> None:
    assert extract_ram("RTX 4060 8 Go").value == "unknown"
    assert extract_ram("RTX 5080 16 Go").value == "unknown"  # that GPU does have 16 GB


def test_unlabelled_size_is_ram_only_when_the_gpu_rules_vram_out() -> None:
    assert extract_ram("HP Victus 15 i7 RTX 3050 16Go").value == 16
    assert extract_ram("PC gamer 16Go").value == "unknown"


def test_ram_conflict() -> None:
    result = extract_ram("PC gamer 32 Go RAM", "RAM : 16 Go")
    assert result.value == "unknown"
    assert result.conflict == "ram_gb: title says 32, description says 16"


@pytest.mark.parametrize(
    ("text", "size", "kind"),
    [
        ("512 Go SSD NVMe", 512, "ssd"),
        ("Double SSD (512 Go & 256 Go)", 768, "ssd"),
        ("NVMe SSD : 256 Go\nSSD 2 : 512 Go", 768, "ssd"),
        ("SSD NVMe M.2 PCIe Gen4 x4 1 To", 1024, "ssd"),
        ("SSD NVMe PCIe 1 To", 1024, "ssd"),
        ("Disque dur : 512Gb SSD", 512, "ssd"),
        ("SSD 477 Go", 512, "ssd"),
        ("1000GB SSD", 1024, "ssd"),
        ("512SSD", 512, "ssd"),
        ("HDD 1 To", 1024, "hdd"),
        ("256 Go SSD + 1 To HDD", 256, "ssd+hdd"),
        ("SSD 256 Go + HDD 1 To", 256, "ssd+hdd"),
        ("1T HDD_500 SSD", 512, "ssd+hdd"),
        ("256GB SSD NVMe 1TB SSD", 1280, "ssd"),
        ("1 To SSD\nplus 2 To SSD\ncapacité totale de 3 To SSD", 3072, "ssd"),
        ("Stockage 1 To", 1024, "unknown"),
        ("Disque dur 500 Go", 512, "unknown"),  # "disque dur" is used for SSDs too
        ("SSD et HDD", "unknown", "ssd+hdd"),
        ("SSD + HDD, environ 1,26 To au total", "unknown", "ssd+hdd"),
        ("Disque dur 1 To + SSD 256 Go", 256, "ssd+hdd"),
        ("SSD 256 Go et disque dur 1 To", 256, "ssd+hdd"),
        ("Disque dur 512 Go SSD", 512, "ssd"),
        ("Disque dur 1 To", 1024, "unknown"),
        ("3 To au total (3,12 TB SSD/HDD)", "unknown", "ssd+hdd"),
        ("16 Go RAM", "unknown", "unknown"),
        ("1 To + 256 Go SSD", 256, "ssd"),  # the label belongs to the size next to it
        ("512 Go + 1 To HDD", 512, "ssd+hdd"),  # the other drive of a named HDD is the SSD
        ("1 To HDD", 1024, "hdd"),
        ("Double SSD (512 Go + 512 Go)", 1024, "ssd"),
        ("1 To SSD (512 Go + 512 Go)", 1024, "ssd"),
        ("512 Go SSD x4", 512, "ssd"),
        ("2 x 512 Go SSD", 1024, "ssd"),
        ("2x1To SSD NVMe", 2048, "ssd"),
        ("SSD 1 To + SSD 1 To", 2048, "ssd"),
        ("1 To SSD + 1 To HDD", 1024, "ssd+hdd"),
        ("1 To + 1 To HDD", 1024, "ssd+hdd"),
    ],
)
def test_storage(text: str, size: object, kind: str) -> None:
    storage_gb, storage_type = extract_storage(description=text)
    assert (storage_gb.value, storage_type.value) == (size, kind)


def test_storage_conflict() -> None:
    size, kind = extract_storage("PC gamer 1 To SSD", "Stockage : 512 Go SSD")
    assert (size.value, kind.value) == ("unknown", "ssd")
    assert size.conflict == "storage_gb: title says 1024, description says 512"
