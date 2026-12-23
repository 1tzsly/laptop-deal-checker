"""Finds the asking price in the text of a pasted ad.

Saved pages carry the price as a field, so this is only used by the CLI when no
``--price`` is given. Amounts tied to an exchange, a discount or a month are not
the price, and two different candidates are reported rather than picked from.
"""

from __future__ import annotations

import re

from src.extract.resolve import Extraction
from src.models import UNKNOWN
from src.normalize import fold

_AMOUNT = r"(\d{1,3}(?:[ .,]\d{3})+|\d{3,6})(?!\d)(?:[.,]00)?"
_CURRENCY = r"(?:dhs?|mad|dirhams?)\b"
# "Meilleur prix PC gamer RTX 4060": the number is a part number, not an amount.
_CHIP = r"(?:rtx|gtx|rx|mx|geforce|nvidia|radeon|ryzen|core|i[3579]\b)"
_NOT_DIRHAMS = r"(?! ?(?:€|euros?|\$|go\b|gb\b|to\b|tb\b|hz\b|ssd\b|ram\b))"
_LABELLED = re.compile(rf"\bprix\b(?:(?!{_CHIP})[^\d\n]){{0,25}}{_AMOUNT}{_NOT_DIRHAMS}(?: ?{_CURRENCY})?")
_WITH_CURRENCY = re.compile(rf"(?<![\d.,]){_AMOUNT} ?{_CURRENCY}")
# The words just before or after an amount that make it something else.
_NOT_PRICE_BEFORE = re.compile(
    r"(?:echange|reprise|troc|\+|plus|au lieu de|avant|ancien|reduction(?: de)?|remise(?: de)?|"
    r"livraison|a partir de|commande\w*|neuf a|achete a|valeur|supplement|avance(?: de)?|"
    r"prix (?:du |en |a |de )?(?:neuf|d'achat|achat|d'origine|magasin|boutique|marche|officiel))[^\d\n.;]{0,30}$"
)
_NOT_PRICE_AFTER = re.compile(
    r"^ ?(?:/|par|le|chaque) ?mois|^ ?(?:de )?(?:reduction|remise|de plus|de difference|livraison)"
)


def find_asking_price(text: str) -> Extraction[int]:
    folded = fold(text)
    for pattern in (_LABELLED, _WITH_CURRENCY):
        amounts: list[int] = []
        for match in pattern.finditer(folded):
            start, end = match.start(1), match.end()
            if _NOT_PRICE_BEFORE.search(folded[max(0, start - 45) : start]):
                continue
            if _NOT_PRICE_AFTER.search(folded[end : end + 25]):
                continue
            amounts.append(int(re.sub(r"\D", "", match[1])))
        distinct = list(dict.fromkeys(amounts))
        if len(distinct) == 1:
            return Extraction(distinct[0])
        if distinct:
            return Extraction(UNKNOWN, f"price: ad mentions {' / '.join(map(str, distinct))} DH")
    return Extraction(UNKNOWN)
