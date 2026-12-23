"""GPU name, GPU power limit, and the VRAM sizes used to tell VRAM from RAM."""

from __future__ import annotations

import re
from typing import Final

from src.extract.lookup import find_sku_specs
from src.extract.resolve import Extraction, resolve
from src.models import UNKNOWN
from src.normalize import fold

# Laptop GPUs and the VRAM sizes they were sold with.
LAPTOP_VRAM_GB: Final[dict[str, frozenset[int]]] = {
    name: frozenset(sizes)
    for name, sizes in {
        "GTX 950": (2, 4), "GTX 960": (2, 4), "GTX 965": (2, 4), "GTX 970": (3, 6),
        "GTX 980": (4, 8), "GTX 1050": (2, 3, 4), "GTX 1050 Ti": (4,), "GTX 1060": (3, 6),
        "GTX 1070": (8,), "GTX 1080": (8,), "GTX 1650": (4,), "GTX 1650 Ti": (4,),
        "GTX 1660 Ti": (6,),
        "RTX 2050": (4,), "RTX 2060": (6,), "RTX 2070": (8,), "RTX 2070 Super": (8,),
        "RTX 2080": (8,), "RTX 2080 Super": (8,),
        "RTX 3050": (4, 6), "RTX 3050 Ti": (4,), "RTX 3060": (6,), "RTX 3070": (8,),
        "RTX 3070 Ti": (8,), "RTX 3080": (8, 16), "RTX 3080 Ti": (16,),
        "RTX 4050": (6,), "RTX 4060": (8,), "RTX 4070": (8,), "RTX 4080": (12,), "RTX 4090": (16,),
        "RTX 5050": (8,), "RTX 5060": (8,), "RTX 5070": (8, 12), "RTX 5070 Ti": (12,),
        "RTX 5080": (16,), "RTX 5090": (24,),
    }.items()
}  # fmt: skip
_BY_NUMBER: Final[dict[str, str]] = {
    name.split()[1]: name.split()[0] for name in LAPTOP_VRAM_GB
}

_SUFFIX = r"(?: ?(ti|super))?"
_GEFORCE = re.compile(rf"(?<![a-z0-9])(?:rtx|gtx)[ \-]*(\d{{3,4}}) ?m?{_SUFFIX}(?![0-9])")
_OLD_GEFORCE = re.compile(r"(?<![a-z0-9])gtx[ \-]*([78]\d0) ?m?(?![0-9])")
# "4070rtx", "980 nvidia"
_REVERSED = re.compile(rf"(?<![a-z0-9.])(\d{{3,4}}){_SUFFIX} ?(?:rtx|gtx|nvidia)(?![a-z])")
# "NVIDIA 4050", "GPU 1650", "GeForce 3060"
_NO_PREFIX = re.compile(
    rf"(?:nvidia|geforce|gpu|carte graphique)[ :\-]*(\d{{4}}){_SUFFIX}(?![0-9]| ?(?:mhz|go|gb))"
)
_RADEON = re.compile(r"(?<![a-z0-9])rx[ \-]*(\d{4}) ?(xt|m|s)?(?![a-z0-9])")
_LAPTOP_RADEON = {"5300", "5500", "5600", "5700", "6300", "6500", "6550", "6600", "6650", "6700", "6800", "6850", "7600", "7700", "7900"}  # fmt: skip
_WORKSTATION = re.compile(
    r"(?<![a-z0-9])(?:(quadro) ?((?:rtx|t|p|m|k)?[ \-]?\d{3,4}m?)|rtx (quadro) (\d{4})|"
    r"rtx[ \-]*(a\d{3,4}|pro \d{3,4})|(t\d{3,4})(?= ?(?:\d ?go|\d ?gb|graphi|gpu|nvidia)))(?![a-z0-9])"
)
_LOW_END = re.compile(
    r"(?<![a-z0-9])(?:(mx) ?(\d{3})|(?:geforce|nvidia|gt)[ \-]*(?:gt[ \-]*)?([6-9][1-4]0) ?(mx?)?|radeon (?:r[5-9] )?(m?[56]\d0)m?)(?![a-z0-9])"
)
_INTEGRATED = re.compile(
    r"iris ?xe|iris plus|intel (?:u?hd |arc )?graphi|uhd graphi|(?:u?hd) \d{3,4}\b|"
    r"radeon (?:graphics|vega|r[4-7]\b|\d{3}m)|carte graphique integree"
)
_DESKTOP_ONLY = re.compile(
    r"(?<![a-z0-9])(?:(?:rtx|gtx)[ \-]*(?:3060 ?ti|4060 ?ti|4070 ?ti|4070 ?super|4080 ?super|"
    r"3090|2060 ?super|1650 ?super|1660 ?super|1660(?! ?ti))|rx ?(?:4[678]0|5[5-9]0|6[79]00 ?xt|7[89]00))(?![0-9])"
)
_COMPARISON = re.compile(
    r"(?:superieure?s? aux?|mieux que|meilleure?s? que|equivalente?s? aux?|plus puissante?s? que|depasse\w*)\b"
    r"[^\n.]*|(?:contre(?: une?)?|vs) (?:nvidia |geforce )*(?:rtx|gtx|rx)[ \-]*\d{3,4}(?: ?ti)?"
)


def _gpus_in(text: str) -> list[str]:
    folded = _COMPARISON.sub(" ", fold(text))
    found: list[str] = []
    for m in _WORKSTATION.finditer(folded):
        if m[1] or m[3]:
            found.append(f"Quadro {(m[2] or 'rtx ' + m[4]).strip().upper()}")
        elif m[5]:
            found.append(f"RTX {m[5].upper()}")
        else:
            found.append(f"Quadro {m[6].upper()}")
    folded = _WORKSTATION.sub(" ; ", folded)
    for pattern in (_GEFORCE, _REVERSED, _NO_PREFIX):
        for m in pattern.finditer(folded):
            if name := _geforce_name(m[1], m[2]):
                found.append(name)
    found += [f"GTX {m[1]}" for m in _OLD_GEFORCE.finditer(folded)]
    for m in _RADEON.finditer(folded):
        if m[1] in _LAPTOP_RADEON and m[2] != "xt":
            found.append(f"RX {m[1]}{(m[2] or '').upper()}")
    for m in _LOW_END.finditer(folded):
        if m[1]:
            found.append(f"MX{m[2]}")
        elif m[3]:
            found.append(f"GeForce {m[3]}{(m[4] or 'm').upper()}")
        else:
            found.append(f"Radeon {m[5].upper()}")
    return found


def _geforce_name(number: str, suffix: str | None) -> str | None:
    prefix = _BY_NUMBER.get(number)
    if prefix is None:
        return None
    name = f"{prefix} {number}" + (f" {suffix.capitalize()}" if suffix else "")
    return name if name in LAPTOP_VRAM_GB else None


def is_gaming_gpu(gpu: str) -> bool:
    if gpu.startswith("GTX"):
        return True
    return bool(re.match(r"RTX \d{4}|RX \d{4}", gpu))


def states_gpu(text: str) -> bool:
    return bool(_gpus_in(text))


def mentions_integrated_only(text: str) -> bool:
    return not _gpus_in(text) and bool(_INTEGRATED.search(fold(text)))


def mentions_desktop_gpu(text: str) -> bool:
    return bool(_DESKTOP_ONLY.search(fold(text)))


def _refines(vague: str, precise: str) -> bool:
    return vague.startswith("RX") and precise in (f"{vague}M", f"{vague}S")


def extract_gpu(title: str = "", description: str = "") -> Extraction[str]:
    result = resolve("gpu", _gpus_in(title), _gpus_in(description), _refines)
    if result.value == UNKNOWN and result.conflict is None:
        sku = find_sku_specs(fold(f"{title}\n{description}"))
        if sku and sku.gpu:
            return Extraction(sku.gpu)
    return result


_GPU_TOKEN = r"(?:rtx|gtx|rx|geforce|nvidia)[ \-]*\d{4}(?: ?(?:ti|super|m))?"
_WATTS_AFTER_GPU = re.compile(
    rf"{_GPU_TOKEN}(?:(?!charg|alim|adapt|batter|\bwh\b|,? ram)[^\n;])" r"{0,45}?(?<![\d.,])(\d{2,3}) ?w(?:atts?)?\b"
)
_WATTS_LABEL = re.compile(r"\b(?:tgp|mgp|tdp gpu|gpu power)\b[^\d\n]{0,15}(\d{2,3}) ?w?\b")
_WATTS_SPELLED_OUT = re.compile(
    r"puissance (?:graphique|gpu|du gpu)\b[^\d\n]{0,20}(\d{2,3}) ?w(?:atts?)?\b"
    r"|version pleine puissance[^\d\n]{0,15}(\d{2,3}) ?w(?:atts?)?\b"
)
_WATTS_BEFORE_LABEL = re.compile(r"(?<![\d.,])(\d{2,3}) ?w(?:atts?)? (?:de )?(?:tgp|mgp)\b")


def _wattages_in(text: str) -> list[int]:
    folded = _COMPARISON.sub(" ", fold(text))
    labelled = [
        int(m[1]) for p in (_WATTS_LABEL, _WATTS_BEFORE_LABEL) for m in p.finditer(folded)
    ]
    labelled += [int(m[1] or m[2]) for m in _WATTS_SPELLED_OUT.finditer(folded)]
    values = labelled or [int(m[1]) for m in _WATTS_AFTER_GPU.finditer(folded)]
    return [w for w in values if 30 <= w <= 200]


def extract_gpu_wattage(title: str = "", description: str = "") -> Extraction[int]:
    """The GPU's own power limit, never the charger's."""
    return resolve("gpu_wattage", _wattages_in(title), _wattages_in(description))
