"""Text normalisation for ads mixing French, Arabic, Darija and English.

``fold`` lowercases, strips accents and symbols, converts Arabic digits and maps
Arabic-script and Latin-script Darija words onto the French words the extractors
look for. It is idempotent, so extractors can call it on raw or folded text.
"""

from __future__ import annotations

import html
import re
import unicodedata
from functools import lru_cache

_CHAR_MAP = str.maketrans(
    {
        "™": "", "®": "", "©": "", "\u0640": "",
        "″": '"', "”": '"', "“": '"', "„": '"', "«": '"', "»": '"', "״": '"',
        "’": "'", "‘": "'", "`": "'", "′": "'",
        "–": "-", "—": "-", "‑": "-", "−": "-",
        "×": "x", "_": " ", "→": " ",
        "•": "\n", "·": "\n", "|": "\n",
        "،": ",", "؛": ";", "٫": ".",
    }
)  # fmt: skip
# Spelling variants of the same Arabic letter. Applied to the word list below too.
_ARABIC_LETTERS = str.maketrans("أإآىڭگ", "ااايكك")

_AR = r"(?<![\u0621-\u064a]){}(?![\u0621-\u064a])"

# Order matters: longer phrases first.
_ARABIC_WORDS: tuple[tuple[str, str], ...] = (
    (r"(?:باغي|بغيت) نشري|كنقلب على|نقلب على|ابحث عن|مطلوب", "je cherche"),
    (r"(?:بحال|كانه|شبه) (?:ال)?جديد", "comme neuf"),
    (r"(?:ب|في )?(?:ال)?حالة (?:جد )?(?:ممتازة|ممتاز|جيدة جدا)", "excellent etat"),
    (r"(?:ب|في )?(?:ال)?حالة (?:جيدة|مزيانة)", "bon etat"),
    (r"(?:لابتوب|لاب توب|حاسوب محمول|كمبيوتر محمول|بيسي بورتابل)", "pc portable"),
    (r"(?:ال)?(?:جيمينج|كيمينغ|غيمنغ|جيمنج|جيمر|كيمر|قيمنق|العاب)", "gamer"),
    (r"(?:كارت|كارط|بطاقة) (?:غرافيك|جرافيك|كرافيك|الرسوميات|الشاشة)", "carte graphique"),
    (r"(?:ال)?(?:جيجا|غيغا|جيغا|جيكا|كيكا)(?:بايت)?", "go"),
    (r"(?:ال)?تيرا(?:بايت)?", "to"),
    (r"(?:ال)?(?:رام|ذاكرة عشوائية)", "ram"),
    (r"(?:ال)?(?:معالج|بروسيسور)", "processeur"),
    (r"(?:درهم|دراهم|درهما)", "dh"),
    (r"(?:ال)?(?:ثمن|سعر)", "prix"),
    (r"(?:بوصة|انش|بوس)", "pouces"),
    (r"(?:ال)?شاشة", "ecran"),
    (r"(?:ال)?(?:هارد|هارديسك)", "hdd"),
    (r"(?:ال)?(?:شاحن|شارجور)", "chargeur"),
    (r"(?:ال)?كرسي|كراسي", "chaise"),
    (r"(?:ال)?جديدة?", "neuf"),
    (r"(?:ال)?مستعملة?", "d'occasion"),
    (r"للبيع", "a vendre"),
    (r"(?:في الشهر|للشهر|شهريا)", "par mois"),
    (r"(?:ب)?(?:ال)?تقسيط", "mensualite"),
    (r"(?:ال)?(?:تبادل|تبديل|نبدل)", "echange"),
    (r"خاسرة?|معطلة?", "en panne"),
)

_DARIJA_WORDS: tuple[tuple[str, str], ...] = (
    (r"(?:kan9?a?l+e?b|kanqalleb|ka?n9elleb) 3la|b(?:gh|ghi)it (?:n[ce]?h?ri|nechri|nchri)", "je cherche"),
    (r"(?:b7al|bhal|b7el) (?:l?jdid|jdida)", "comme neuf"),
    (r"(?:ba9i|baqi) (?:jdide?|jdida)", "encore neuf"),
    (r"\bjdida?e?\b", "neuf"),
    (r"\b(?:mosta3mal|mesta3mel|mst3ml)\b", "d'occasion"),
    (r"\b(?:khasser|khaser|khasra)\b", "en panne"),
    (r"\b(?:f|fi) ch(?:h)?ar\b", "par mois"),
    (r"\b(?:tabdil|nbeddel|nbadel)\b", "echange"),
    (r"\bdrhem|derhem\b", "dh"),
)  # fmt: skip

_ARABIC_RULES = [(re.compile(_AR.format(f"(?:{src.translate(_ARABIC_LETTERS)})")), dst) for src, dst in _ARABIC_WORDS]
_DARIJA_RULES = [(re.compile(src), dst) for src, dst in _DARIJA_WORDS]


@lru_cache(maxsize=4096)
def fold(text: str) -> str:
    text = html.unescape(text).replace("**", " ").translate(_CHAR_MAP)
    # A superscript would otherwise merge with a neighbouring number under NFKC.
    text = unicodedata.normalize("NFKC", text).translate(_CHAR_MAP).translate(_ARABIC_LETTERS).lower()
    out: list[str] = []
    for char in unicodedata.normalize("NFD", text):
        category = unicodedata.category(char)
        if category in ("Mn", "Cf", "Me"):
            continue
        if category == "Nd":
            out.append(str(unicodedata.decimal(char)))
        elif category in ("So", "Sk", "Co", "Cn") and char not in "^":
            out.append("\n")  # emoji are used as bullet points
        else:
            out.append(char)
    text = unicodedata.normalize("NFC", "".join(out))
    for pattern, replacement in _ARABIC_RULES:
        text = pattern.sub(replacement, text)
    for pattern, replacement in _DARIJA_RULES:
        text = pattern.sub(replacement, text)
    text = re.sub(r"''", '"', text)
    text = re.sub(r"[^\S\n]+", " ", text)
    return re.sub(r" ?\n[ \n]*", "\n", text).strip()


def fingerprint_text(text: str) -> str:
    """Letters and digits only, for spotting reposts with cosmetic edits."""
    return " ".join(re.findall(r"[^\W_]+", fold(text)))
