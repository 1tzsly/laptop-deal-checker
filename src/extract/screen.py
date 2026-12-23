"""Screen size, resolution and refresh rate."""

from __future__ import annotations

import re

from src.extract.lookup import find_sku_specs
from src.extract.resolve import Extraction, resolve
from src.models import UNKNOWN
from src.normalize import fold

_SIZE = re.compile(
    r"(?<![\d.,])(1[3-8])(?:[.,](\d))?\d? ?(?:\"|''|'|pouces?\b|pouce|inch(?:es)?\b|in\b|po\b)"
)
_SIZE_AFTER_LABEL = re.compile(
    r"(?:ecran|screen|dalle|display)[ :\-]*(1[3-8])[.,](\d)(?!\d)"
)
# "Écran : 16 QHD": a whole number counts only between the label and the resolution.
_SIZE_BEFORE_RESOLUTION = re.compile(
    r"(?:ecran|screen|dalle|display)[ :\-]*(1[3-8]) ?(?=w?qhd|w?uxga|wqxga|fhd|full ?hd|\(?\d{4} ?[x*] ?\d{4})"
)
# "RTX 3060, 15.6 144hz": these diagonals are unambiguous even without a unit.
_BARE_DIAGONAL = re.compile(r"(?<![\d.,])(13|15|16|17)[.,]((?<=13.)3|(?<=15.)6|(?<=16.)1|(?<=17.)3) ?(?=\d{2,3} ?hz|fhd|full ?hd|w?qhd|ips|oled)")
_WXH = re.compile(r"(?<!\d)(\d{4}) ?[x*] ?(\d{4})(?!\d)")
_KNOWN = {
    (1920, 1080), (1920, 1200), (2560, 1440), (2560, 1600), (2880, 1800),
    (3072, 1920), (3200, 2000), (3840, 2160), (3840, 2400),
}  # fmt: skip
# Marketing names with exactly one meaning on laptops. "2K" and "3K" have several.
_NAMES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"wqxga|qhd ?(?:\+|plus)"), "2560x1600"),
    (re.compile(r"wuxga|(?:fhd|full ?hd) ?(?:\+|plus)"), "1920x1200"),
    (re.compile(r"(?<![a-z])w?qhd(?! ?(?:\+|plus))"), "2560x1440"),
    (re.compile(r"(?<![a-z])(?:fhd|full ?hd|1080p)(?! ?(?:\+|plus))"), "1920x1080"),
    (re.compile(r"(?:ecran|dalle|resolution|affichage|oled|ips)[^\n,;]{0,20}(?<![a-z])(?:4k|uhd)(?! ?graphi)"), "3840x2160"),
)  # fmt: skip
# Named right after the screen or its size, so it is the panel whatever the sentence is about.
_PANEL = re.compile(
    r"(?:(?<![a-z])(?:ecran|dalle|affichage|screen|display)(?! ?(?:externe|port))[^\n.;,\d]{0,12}|\d ?(?:\"|''|pouces?) ?)"
    r"(?:w?qhd|fhd|full ?hd|1080p|wqxga|wuxga)(?: ?(?:\+|plus))?"
)
# "Idéal pour jeux en 4K", "webcam 1080p"
_CLAUSE = re.compile(r"[^\n.;]+")
_NOT_THE_SCREEN = re.compile(r"gaming|jeux?|jouer|webcam|camera|hdmi|streaming|ecran externe|moniteur")
_ANY_RESOLUTION = re.compile(r"fhd|full ?hd|1080p|qhd|4k")
# "HDMI 2.1, 8K à 60 Hz" describes the port.
_VIDEO_OUTPUT = re.compile(
    r"(?:hdmi|display ?port)[^\n]{0,40}?\d{2,3} ?hz|\b[48]k ?(?:a|@)? ?\d{2,3} ?hz"
)
# One stray letter ("144f Hz") is a typo, but k, m, g and t are units.
_HZ = re.compile(r"(?<!\d)(?<!\d[.,])(\d{2,3})(?:[a-fh-jlnp-su-vx-z])? ?(?:hz|hertz)\b")
# "144 Hz, much smoother than 60 Hz"
_COMPARED_RATE = re.compile(r"\b(?:than|superieure?s? aux?|que les?)\b[^\d\n]{0,20}\d{2,3} ?hz")


def _sizes_in(text: str) -> list[float]:
    folded = fold(text)
    return [
        float(f"{m[1]}.{m[2] or 0}") for p in (_SIZE, _SIZE_AFTER_LABEL, _BARE_DIAGONAL) for m in p.finditer(folded)
    ] + [float(m[1]) for m in _SIZE_BEFORE_RESOLUTION.finditer(folded)]


def extract_screen_size(title: str = "", description: str = "") -> Extraction[float]:
    """Inches. "15 pouces" is accepted as a rounded way of writing 15.6."""
    result = resolve(
        "screen_size",
        _sizes_in(title),
        _sizes_in(description),
        lambda vague, precise: vague == int(precise) and precise != int(precise),
    )
    if result.value == UNKNOWN and result.conflict is None:
        sku = find_sku_specs(fold(f"{title}\n{description}"))
        if sku and sku.screen_size:
            return Extraction(sku.screen_size)
    return result


def _without_other_screens(folded: str) -> str:
    def clean(clause: re.Match[str]) -> str:
        other = _NOT_THE_SCREEN.search(clause[0])
        return " " if other and _ANY_RESOLUTION.search(clause[0], other.end()) else clause[0]

    return _CLAUSE.sub(clean, folded)


def _resolutions_in(text: str) -> list[str]:
    folded = fold(text)
    explicit = [
        f"{m[1]}x{m[2]}" for m in _WXH.finditer(folded) if (int(m[1]), int(m[2])) in _KNOWN
    ]
    if explicit:
        return explicit
    panel = [m[0] for m in _PANEL.finditer(folded)]
    folded = " ; ".join(panel) if panel else _without_other_screens(folded)
    return [name for pattern, name in _NAMES if pattern.search(folded)]


def _resolution_refines(vague: str, precise: str) -> bool:
    # Sellers write "Full HD" for 1920x1200 and "QHD" for 2560x1600 panels.
    return (vague, precise) in {("1920x1080", "1920x1200"), ("2560x1440", "2560x1600")}


def extract_screen_resolution(title: str = "", description: str = "") -> Extraction[str]:
    return resolve(
        "screen_resolution",
        _resolutions_in(title),
        _resolutions_in(description),
        _resolution_refines,
    )


def _rates_in(text: str) -> list[int]:
    folded = _COMPARED_RATE.sub(" ", _VIDEO_OUTPUT.sub(" ", fold(text)))
    return [int(m[1]) for m in _HZ.finditer(folded) if 60 <= int(m[1]) <= 480]


def extract_screen_hz(title: str = "", description: str = "") -> Extraction[int]:
    return resolve("screen_hz", _rates_in(title), _rates_in(description))
