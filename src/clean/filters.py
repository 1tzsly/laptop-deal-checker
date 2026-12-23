"""Decides whether an ad is one gaming laptop with a usable asking price."""

from __future__ import annotations

import re

from src.config import Settings
from src.extract.cpu import extract_cpu
from src.extract.gpu import is_gaming_gpu, mentions_desktop_gpu, mentions_integrated_only, states_gpu
from src.extract.model import extract_model, is_gaming_family, is_non_gaming_family
from src.models import UNKNOWN, LaptopSpecs, RawAd, RejectionReason
from src.normalize import fold

_LAPTOP = re.compile(
    r"(?<![a-z])(?:(?:pc|ordinateurs?|ordi) ?(?:portables?|laptops?|portatifs?)|laptt?ops?|portables? gamer|notebook|"
    r"pc gamer portable|gaming laptop)(?![a-z])"
)
_PC_GAMER = re.compile(r"(?<![a-z])(?:pc|ordinateur) (?:gamer|gaming)")
_GAMER = re.compile(r"(?<![a-z])(?:gam+(?:er|ers|ing)|gaming|jeux|rtx|gtx)(?![a-z])")

_ACCESSORY = re.compile(
    r"(?<![a-z])(?:chargeurs?|adaptateurs?|bloc d'alimentation|alimentation|clavier|keyboard|souris|mouse|casque|"
    r"ecouteurs?|enceintes?|haut-parleurs?|sac(?: a dos)?|sacoche|housse|refroidisseurs?|support|station d'accueil|dock|"
    r"ecran|moniteur|ram|barrettes?|ssd|disque(?: dur)?|carte mere|carte graphique|batterie|dalle|coque|charniere|"
    r"table|bureau|chaise|fauteuil|pate thermique|metal liquide|volant|manette|gamepad|kit|tapis|webcam|micro|hub|"
    r"ventilateurs?|cable|reseau|livraison|geforce|combo|pack gaming|cloud iii|controller|headset|charger|backpack|cooler)(?![a-z])"
)  # fmt: skip
# What comes just before an accessory that is only an extra: "avec sa souris", "+ sacoche".
_EXTRA = re.compile(r"(?:\b(?:avec|plus|et)|\+) ?(?:\w+ )?\Z")
_DESKTOP = tuple(
    re.compile(p)
    for p in (
        r"unite centrale|\bpc (?:de )?bureau\b|\bpc fixe\b|\bdesktop\b|\btour (?:gamer|pc)\b",
        r"\bboitier\b(?! et)|\bmid ?tower\b|mag forge|\borion\b",
        r"\bpsu\b|cooler master|alim(?:entation)?\b[^\n]{0,20}\d{3} ?w|\brm\d{3}|80 ?\+ ?(?:bronze|gold|plus)",
        r"carte mere\b[^\n]{0,20}\b[abhxz]\d{3}m?\b|\b[abhxz][4-8][1-9]0m?\b",
        r"watercooling|aio \d{3}|ventirad",
        r"i[3579][ \-]?\d{4,5}(?:f|kf|k|ks)\b",
        r"(?<![a-z0-9])(?:ryzen ?|r)[3579][ \-]*\d{4} ?(?:x3d|xt|x|gt|g)\b",
        # Desktops that carry the name of a laptop family.
        r"\b(?:omen|victus) ?\d\d ?l\b|\baurora\b|\blegion (?:tower|t\d)\b|\bnitro 50\b|\bmsi (?:trident|aegis|codex)\b",
    )
)
# Sellers write "je cherche à vendre" and "je cherche un échange" too.
_LOOKING_FOR = r"(?:re)?cherche\b(?! (?:a vendre|(?:une? )?(?:bon )?(?:echange|acheteur|acquereur)))"
_WANTED = re.compile(
    rf"\A(?:je )?{_LOOKING_FOR}|\A(?:wanted|wtb|looking for)\b|\bje {_LOOKING_FOR}(?= (?:une?|a acheter|pc|laptop))|"
    # "Achète PC portable", but not "Acheté il y a 6 mois": both lose their accents.
    r"\A(?:j'|je )?(?:achete|achat)(?: (?:de|des|d'une?|une?|vos|votre|tout|tous))* (?:pc|laptops?|ordinateurs?|portables?)\b|"
    r"\bbesoin d'un (?:pc|laptop|ordinateur)|\bje (?:veux|souhaite|voudrais) acheter|\b(?:want|looking) to buy"
)
_OTHER_GOODS = re.compile(
    r"(?<![a-z])(?:ps[345]|playstation ?\d?|xbox|nintendo|iphone|ipad|samsung s\d+|television|smart tv|velo|moto|trottinette)(?![a-z])"
)
_SEVERAL_LAPTOPS = re.compile(
    r"(?:\A|\n|(?:vends|vendre|vend|j'ai|lot de) )(?:[2-9]|deux|trois|quatre) (?:pc|laptops|ordinateurs)\b|"
    r"\b(?:plusieurs|differents) (?:pc|laptops|ordinateurs)\b|"
    r"(?:notre|une) (?:selection|gamme|large choix) (?:de|d') ?(?:pc|laptop|ordinateur)|"
    r"\bpc portables (?:gamers? )?(?:neufs|occasion|disponibles|a partir)|tous les modeles|"
    r"\bpc portable 1\b[\s\S]*\bpc portable 2\b"
)
# "14000 DH : RTX 3070 ..." then "8000 DH : RTX 3050 ...": a price list.
_PRICE_HEADING = re.compile(r"^\W*(\d{1,2}[ .]?\d{3}) ?(?:dhs?|mad) ?:", re.MULTILINE)
_AMOUNT = r"(\d{1,3}(?:[ .]\d{3})+|\d{3,6})"
_PER_MONTH = re.compile(
    rf"{_AMOUNT} ?(?:dhs?|mad)? ?(?:/|par|le|au|chaque) ?mois\b|mensualites? (?:de|:|a)? ?{_AMOUNT}"
)
_MONTHLY_TITLE = re.compile(r"par mois|/ ?mois|mensualite|mensuel")


def _is_accessory(title: str, text: str) -> bool:
    """An accessory is named before any laptop: "Chargeur PC portable Asus"."""
    accessory = _ACCESSORY.search(title)
    if accessory is None:
        return False
    before = title[: accessory.start()]
    if _LAPTOP.search(before) or _PC_GAMER.search(before) or is_mobile_text(before):
        return False
    # "MSI Katana 15 ... carte graphique RTX 4060" and "Asus TUF RTX 3050 avec souris" sell the
    # laptop. "MSI Katana 15 chargeur" does not, and says nothing about the CPU or GPU.
    names_laptop = _names_model(before) or (is_gaming_family(before) and _EXTRA.search(before))
    if names_laptop and (states_gpu(text) or extract_cpu(text).value != UNKNOWN):
        return False
    # "Livraison PC HP Pavilion" sells the PC; "Livraison partout au Maroc" sells nothing yet.
    if accessory[0] == "livraison" and re.search(r"(?<![a-z])(?:pc|laptop)(?![a-z])", title):
        return False
    # "Asus TUF F15 16 Go RAM 512 SSD" lists its parts; "Ram DDR5 32GB" is a part.
    parts_list = accessory[0] in ("ram", "ssd", "disque", "disque dur", "ecran", "batterie", "geforce")
    return not (parts_list and accessory.start() > 3)


def _names_model(title: str) -> bool:
    return extract_model(title).value != UNKNOWN


def _is_monthly(ad: RawAd, title: str, text: str) -> bool:
    """True when the asking price is an instalment, not when instalments are on offer."""
    if _MONTHLY_TITLE.search(title):
        return True
    amounts = {
        int(re.sub(r"\D", "", group))
        for match in _PER_MONTH.finditer(text)
        for group in match.groups()
        if group
    }
    return ad.price is not None and ad.price in amounts


def is_fake_price(price: int, settings: Settings) -> bool:
    if not settings.min_plausible_price_dh <= price <= settings.max_plausible_price_dh:
        return True
    digits = str(price)
    # 1111, 99999, 12345: typed to get past the form. Round prices such as 5000 are fine,
    # and so is 9999, the usual shop price just under 10 000.
    return price != 9_999 and (len(set(digits)) == 1 or digits in "123456789")


def reject_before_specs(ad: RawAd, settings: Settings) -> RejectionReason | None:
    """Checks that only need the text and the price."""
    title, description = fold(ad.title), fold(ad.description)
    text = f"{title}\n{description}"
    if _WANTED.search(title) or _WANTED.search(description):
        return RejectionReason.WANTED
    if _is_accessory(title, text):
        return RejectionReason.ACCESSORY
    laptop_in_title = bool(_LAPTOP.search(title)) or _names_model(title)
    desktop_signals = sum(bool(p.search(text)) for p in _DESKTOP) + mentions_desktop_gpu(text)
    if desktop_signals >= (2 if laptop_in_title else 1) and not is_mobile_text(text):
        return RejectionReason.NOT_A_LAPTOP
    if _OTHER_GOODS.search(title):
        return RejectionReason.BUNDLE
    headings = {re.sub(r"\D", "", price) for price in _PRICE_HEADING.findall(description)}
    if _SEVERAL_LAPTOPS.search(text) or len(headings) > 1:
        return RejectionReason.MULTI_LAPTOP
    if ad.price is None or ad.price == 0:
        return RejectionReason.MISSING_PRICE
    if _is_monthly(ad, title, text):
        return RejectionReason.MONTHLY_INSTALMENT
    if is_fake_price(ad.price, settings):
        return RejectionReason.FAKE_PRICE
    return None


def is_mobile_text(text: str) -> bool:
    """A mobile-only CPU suffix proves a laptop whatever else the ad mentions."""
    return bool(re.search(r"(?<![a-z0-9])(?:i[3579][ \-]?)?\d{4,5} ?(?:hx|hs|hq|hk|hf|h|u)(?![a-z0-9])", text))


def reject_after_specs(ad: RawAd, specs: LaptopSpecs) -> RejectionReason | None:
    """Checks that need the extracted parts."""
    title, text = ad.title, f"{ad.title}\n{ad.description}"
    folded = fold(text)
    several = sum("ad mentions" in c and c.count(" / ") >= 2 for c in specs.conflicts if c[:3] in ("cpu", "gpu"))
    if several == 2:
        return RejectionReason.MULTI_LAPTOP
    family = is_gaming_family(text)
    has_specs = specs.gpu != UNKNOWN or specs.cpu != UNKNOWN or specs.model != UNKNOWN
    in_title = fold(title)
    says_laptop = bool(
        _LAPTOP.search(in_title)
        or _PC_GAMER.search(in_title)
        or _LAPTOP.search(fold(ad.description)[:200])
    )
    if not has_specs and not family and not says_laptop and not is_non_gaming_family(text):
        return RejectionReason.NOT_A_LAPTOP
    if specs.gpu != UNKNOWN:
        return None if is_gaming_gpu(specs.gpu) else RejectionReason.NON_GAMING
    if any(c.startswith("gpu:") for c in specs.conflicts):
        return None  # a gaming laptop whose exact GPU is disputed
    if is_non_gaming_family(text) and not is_gaming_family(title):
        return RejectionReason.NON_GAMING
    if family:
        return None
    if mentions_integrated_only(text) or re.search(r"\d(?:U|G\d)$", specs.cpu):
        return RejectionReason.NON_GAMING
    claims_gaming = _GAMER.search(in_title) or re.search(r"(?<![a-z])(?:rtx|gtx)(?![a-z])", folded)
    return None if claims_gaming else RejectionReason.NON_GAMING


