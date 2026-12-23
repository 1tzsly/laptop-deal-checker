"""Condition of the laptop, from the seller's dropdown and from the text."""

from __future__ import annotations

import re

from src.extract.resolve import Extraction
from src.models import UNKNOWN, Condition
from src.normalize import fold

_DROPDOWN = {
    "neuf": Condition.NEW,
    "comme neuf": Condition.LIKE_NEW,
    "tres bon": Condition.VERY_GOOD,
    "bon": Condition.GOOD,
    "correct": Condition.FAIR,
    "endommage": Condition.DAMAGED,
}
# "Batterie neuve", "acheté 9000 DH neuf", "neuf à 1500 €", "pas neuf": the laptop is not new today.
_OTHER_THINGS_NEW = re.compile(
    r"(?:batterie|chargeur|clavier|souris|ecran|ssd|disque|sacoche|ram|casque|tapis|manette|alim\w*)"
    r"(?: \w+){0,2} neu(?:f|ve)s?\b|(?:achete\w*(?: \w+)?|reinitialise\w*|remis) (?:a )?neuf\b|neuf a \d+|prix (?:du |en )?neuf|"
    r"\b(?:pas|plus|non) neuf\b|"
    r"\b(?:achete|cout|vaut|valait|valeur)\w*(?:(?! (?:comme|presque|quasi|pratiquement|etat)\b)[^\n.,;]){0,30} neuf\b"
)
_SEALED = re.compile(
    r"sous (?:emballage|blister|scelle)|(?<!le )\bscelle(?:e|s|es)?\b|sealed|brand new|jamais (?:utilise|servi)|"
    r"(?:encore |toujours )?dans (?:sa |son )?(?:boite|carton|emballage)(?: d'origine)?(?=[^\n]{0,25}neuf)|"
    r"neuf[^\n.]{0,25}dans (?:sa |son )?(?:boite|carton|emballage)|etat ?:? ?neuf\b"
)
_LIKE_NEW = re.compile(
    r"(?:comme|presque|quasi(?:ment)?|pratiquement|etat|\d\d ?%) ?(?:un |a l'etat )?neu(?:f|ve)|like new|open box"
)
# "Neuf" about the laptop itself, not about a mouse further down the list.
_STATED_NEW = re.compile(
    r"\A[^\n]*\bneuf\b|\n ?neuf\b|"
    r"(?:\bpc|laptop|portable|ordinateur|gamer|produit|machine)\b[^\n.,;]{0,40}\bneuf\b"
)
_USED = re.compile(
    r"\butilise (?:seulement|pendant|\d|quelques|tres|rarement)|(?:peu|legerement|rarement) utilise|"
    r"utilisation legere|d'occasion\b|seconde main|1 ?ere main|aucune rayure|quelques rayures|tres propre|"
    r"achete il y a|ca fait \d+ (?:mois|jours|semaines)|\d+ (?:mois|semaines) d'utilisation"
)
_DAMAGED = re.compile(
    r"en panne|pour (?:les )?pieces|hors service|ne (?:s'allume|demarre|fonctionne) (?:pas|plus)|"
    r"(?:ecran|carte mere|charniere) (?:est )?(?:casse|cassee|fissure|hs|mort)\w*|a reparer"
)
# A dead key or webcam lowers the price but the laptop still works.
_MINOR_FAULT = re.compile(
    r"(?:chargeur|touche|webcam|camera|haut[ -]parleur|lecteur|port|souris)s?\b[^\n.;]{0,40}"
    r"(?:en panne|hors service|ne (?:fonctionne|marche)\w* (?:pas|plus)|a reparer)"
)
_NOT_DAMAGED = re.compile(
    r"(?:aucune?|sans|zero|0|pas de|jamais) (?:\w+ )?(?:panne|fissure|probleme|en panne)|(?:pas|rien) en panne|"
    r"(?:aucune? |sans |pas d(?:e |')|ni )(?:ecran|carte mere|charniere) (?:casse|fissure|hs|mort)\w*"
)
_BATTERY = r"(?:batt?er(?:ie|y)|بطاري[ةه])"
_DEAD_BATTERY = re.compile(
    rf"{_BATTERY} ?:? ?(?:(?:est|is) )?(?:completement |totalement )?"
    r"(?:morte?\b|dead\b|hs\b|h\.s\b|foutue|grillee|en panne|hors service|mayta|khasra|ميتة|خاسرة|"
    r"(?:a|doit etre) (?:changer|remplacer|changee|remplacee)\b|"
    r"ne (?:fonctionne|marche|charge|tient) (?:pas|plus)(?! (?:longtemps|beaucoup|plus|que|au dela)))"
    r"(?![^\n.;]{0,30}(?:remplacee|changee) par)|"
    r"vendue? sans batterie\b"
)
_NO_BATTERY_FAULT = re.compile(rf"(?:aucune?|sans|zero|0|pas de|jamais) (?:probleme|souci|panne) (?:de |avec )(?:la )?{_BATTERY}")
_WEAK_BATTERY = re.compile(
    rf"{_BATTERY} ?:? ?(?:(?:est|is|un peu) )*(?:faible|fatiguee|usee|weak|ne tient (?:pas|plus) (?:longtemps|beaucoup))"
    rf"|(?:probleme|souci) (?:de |avec )(?:la )?{_BATTERY}"
)
# "Batterie : santé 75%". "Charge rapide 50% en 30 min" and "chargée à 60%" are not wear.
_BATTERY_HEALTH = re.compile(
    rf"{_BATTERY}(?![^\n%]{{0,30}}(?:charge|limite|bloque|perd|perte|usure|wear|srgb|ntsc))[^\n%\d]{{0,30}}(\d{{1,3}})(?:[.,]\d+)?(?: ?[-–‑] ?\d+)? ?%"
    rf"|(?<![\d.,])(\d{{1,3}})(?:[.,]\d+)? ?% (?:de |d'etat |sante |health )*(?:la )?{_BATTERY}"
)
WORN_BATTERY_BELOW_PERCENT = 80
_GRADES: tuple[tuple[re.Pattern[str], Condition], ...] = (
    (re.compile(r"(?:tres bon|excellent|parfait|impeccable)(?:ne)? etat|etat ?:? ?(?:tres bon|excellent|parfait|impeccable)"), Condition.VERY_GOOD),
    (re.compile(r"(?<!tres )bon(?:ne)? etat|etat ?:? ?bon\b"), Condition.GOOD),
    (re.compile(r"etat (?:correct|moyen|passable)|etat ?:? ?correct"), Condition.FAIR),
)  # fmt: skip


def _is_battery_dead(text: str) -> bool:
    return bool(_DEAD_BATTERY.search(_NO_BATTERY_FAULT.sub(" ", text)))


def _is_battery_worn(text: str) -> bool:
    text = _NO_BATTERY_FAULT.sub(" ", text)
    health = [int(m[1] or m[2]) for m in _BATTERY_HEALTH.finditer(text)]
    return bool(_WEAK_BATTERY.search(text)) or any(h < WORN_BATTERY_BELOW_PERCENT for h in health)


def _from_text(title: str, description: str) -> Condition | None:
    text = _OTHER_THINGS_NEW.sub(" ", fold(f"{title}\n{description}"))
    if _is_battery_dead(text) or _DAMAGED.search(_MINOR_FAULT.sub(" ", _NOT_DAMAGED.sub(" ", text))):
        return Condition.DAMAGED
    without_like_new = _LIKE_NEW.sub(" ", text)
    used = bool(_USED.search(text))
    almost = re.search(r"(?:comme|presque|quasi\w*|pratiquement|%) ?neu|like new|open box", text)
    if not used and not almost:
        if _SEALED.search(text) or _STATED_NEW.search(without_like_new):
            return Condition.NEW
    if _LIKE_NEW.search(text) or _STATED_NEW.search(without_like_new):
        return Condition.LIKE_NEW
    for pattern, grade in _GRADES:
        if pattern.search(text):
            return grade
    return None


def extract_condition(
    declared: str = UNKNOWN, title: str = "", description: str = ""
) -> Extraction[str]:
    """Condition of the whole laptop, battery included.

    A dead battery makes it damaged. A worn one caps the grade at good, and leaves
    an unstated grade unstated.
    """
    result = _grade(declared, title, description)
    better_than_good = result.value in (Condition.NEW, Condition.LIKE_NEW, Condition.VERY_GOOD)
    if better_than_good and _is_battery_worn(fold(f"{title}\n{description}")):
        return Extraction(str(Condition.GOOD))
    return result


def _grade(declared: str, title: str, description: str) -> Extraction[str]:
    """Combine the dropdown with the text.

    The dropdown is trusted except where the text is explicit: a "Neuf" ad that
    describes use is downgraded to like-new, and a used grade on a sealed laptop is
    raised to new, so that neither pollutes the used market.
    """
    stated = _DROPDOWN.get(fold(declared))
    text = _from_text(title, description)
    if stated is None:
        return Extraction(str(text) if text else UNKNOWN)
    if stated == Condition.NEW:
        used = _USED.search(fold(f"{title}\n{description}"))
        if text == Condition.LIKE_NEW or (used and text != Condition.NEW):
            return Extraction(str(Condition.LIKE_NEW))
        if text == Condition.DAMAGED:
            return Extraction(UNKNOWN, "condition: declared new, but the text describes damage")
        return Extraction(str(stated))
    if text == Condition.NEW:
        # A lone "neuf" next to a used grade is enthusiasm; "sous emballage" is not.
        sealed = _SEALED.search(_OTHER_THINGS_NEW.sub(" ", fold(f"{title}\n{description}")))
        return Extraction(str(Condition.NEW if sealed else Condition.LIKE_NEW))
    if stated == Condition.DAMAGED and text not in (None, Condition.DAMAGED):
        return Extraction(UNKNOWN, f"condition: declared damaged, but the text says {text}")
    if text == Condition.DAMAGED:
        return Extraction(str(Condition.DAMAGED))
    return Extraction(str(stated))
