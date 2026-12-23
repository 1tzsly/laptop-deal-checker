"""Brand and model names.

Only a name that identifies one product line in one size or generation counts as
a model ("MSI Katana 15"). A bare family name ("ROG Strix", "Omen") proves that
the laptop is a gaming one, but the model stays ``"unknown"``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.extract.lookup import find_sku_specs
from src.extract.resolve import Extraction, resolve
from src.models import UNKNOWN
from src.normalize import fold

_BRANDS: tuple[tuple[str, str], ...] = (
    ("ASUS", r"asus(?:pro)?|\brog\b|\btuf\b|vivobook|zenbook"),
    ("MSI", r"msi"),
    ("HP", r"hp|hewlett|omen|victus|elitebook|probook|zbook|omnibook"),
    ("Lenovo", r"lenovo|legion|thinkpad|ideapad|loq"),
    ("Acer", r"acer|predator|nitro"),
    ("Dell", r"dell|alienware|latitude|inspiron"),
    ("Gigabyte", r"gigabyte|aorus"),
    ("Razer", r"razer blade|razer(?! ?(?:viper|huntsman|bal+istik|basilisk|kraken|deathadder))"),
    ("Medion", r"medion|erazer"),
    ("Apple", r"apple|macbook"),
    ("Samsung", r"samsung galaxy book"),
    ("Toshiba", r"toshiba"),
    ("LG", r"lg gram"),
    ("Mechrevo", r"mechrevo"),
    ("Colorful", r"colorful"),
    ("Tulpar", r"tulpar"),
    ("XMG", r"xmg|schenker"),
)
_BRAND_RULES = [(name, re.compile(rf"(?<![a-z0-9])(?:{rx})(?![a-z])")) for name, rx in _BRANDS]


@dataclass(frozen=True, slots=True)
class _Line:
    """A product line. ``name`` may use groups captured by ``pattern``."""

    pattern: re.Pattern[str]
    name: str
    gaming: bool = True


def _line(pattern: str, name: str, *, gaming: bool = True) -> _Line:
    return _Line(re.compile(rf"(?<![a-z0-9]){pattern}(?![a-z0-9])"), name, gaming)


_S = r"[\s\-]*"  # sellers write "Katana 15", "Katana-15" and "Katana15"
# "Vector 16 HX AI" is another machine than "Vector 16 HX". "AI 9 HX 370" is a processor.
_AI = rf"(?:{_S}(ai)(?!{_S}\d))?"
_MODELS: tuple[_Line, ...] = (
    # MSI
    _line(rf"kat ?ana{_S}(15|17){_S}hx", "MSI Katana {0} HX"),
    _line(rf"kat ?ana{_S}(a?1[57])", "MSI Katana {0}"),
    _line(rf"(?:kat ?ana{_S}(?:gf)?|gf)(66|76)(?:{_S}katana)?", "MSI Katana GF{0}"),
    _line(rf"cyborg{_S}(1[4567])", "MSI Cyborg {0}"),
    _line(r"(?:thin )?gf(63|65|75)(?: thin)?", "MSI GF{0} Thin"),
    _line(rf"(?:msi )thin{_S}(15|a15|17)", "MSI Thin {0}"),
    _line(rf"thin{_S}(15|a15) (?:b1[23]|a1[23])\w+", "MSI Thin {0}"),
    _line(rf"stealth{_S}(1[4-8]){_AI}{_S}studio", "MSI Stealth {0} {1} Studio"),
    _line(rf"stealth{_S}(15m|1[4-8])", "MSI Stealth {0}"),
    _line(r"(?:msi )?gs(65|66|75|76|77)", "MSI Stealth GS{0}"),
    _line(r"(?:msi )?ge ?(6[23678]|7[23568])(?: ?(hx))?", "MSI Raider GE{0} {1}"),
    _line(rf"raider{_S}(16|18)", "MSI Raider {0}"),
    _line(rf"raider{_S}(16|18){_S}hx{_AI}", "MSI Raider {0} HX {1}"),
    _line(r"(?:msi )?gp(6[2-8]|7[2-8])(?: ?(hx))?", "MSI Vector GP{0} {1}"),
    _line(r"(?:msi )?gl(6[2-5]|7[2-5])", "MSI GL{0}"),
    _line(r"(?:msi )?gt(7[2-7])(?: ?(hx))?", "MSI Titan GT{0} {1}"),
    _line(rf"titan{_S}(18)", "MSI Titan {0}"),
    _line(rf"titan{_S}(18){_S}hx{_AI}", "MSI Titan {0} HX {1}"),
    _line(rf"vector{_S}(a?1[678])", "MSI Vector {0}"),
    _line(rf"vector{_S}(a?1[678])(?:{_S}20\d\d)?{_S}hx{_AI}", "MSI Vector {0} HX {1}"),
    _line(rf"crosshair{_S}(a?1[5678])", "MSI Crosshair {0}"),
    _line(rf"crosshair{_S}(a?1[5678])(?:{_S}max)?{_S}hx{_AI}", "MSI Crosshair {0} HX {1}"),
    _line(rf"pulse{_S}(1[567]){_AI}", "MSI Pulse {0} {1}"),
    _line(rf"(?:pulse{_S})gl(66|76)", "MSI Pulse GL{0}"),
    _line(rf"bravo{_S}(15|17)", "MSI Bravo {0}"),
    _line(rf"sword{_S}(1[567])", "MSI Sword {0}"),
    _line(rf"(?:msi )?alpha{_S}(1[57])", "MSI Alpha {0}"),
    _line(rf"prestige{_S}(1[3-6])", "MSI Prestige {0}"),
    _line(rf"prestige{_S}(1[3-6]){_AI}{_S}studio", "MSI Prestige {0} {1} Studio"),
    # ASUS
    _line(rf"strix{_S}(g1[5-8]|g17|g18)(?!\d)", "ASUS ROG Strix {0}"),
    _line(rf"strix{_S}scar{_S}(1[5-8])", "ASUS ROG Strix Scar {0}"),
    _line(r"rog (g1[5-8])", "ASUS ROG Strix {0}"),
    _line(rf"zephyrus{_S}(g1[4-6]|m1[56]|s1[57])", "ASUS ROG Zephyrus {0}"),
    _line(rf"tuf{_S}(?:gaming{_S})?dash{_S}(f?15)", "ASUS TUF Dash F15"),
    _line(rf"tuf{_S}(?:gaming{_S})?(?:laptop{_S})?([fa]1[4-8])", "ASUS TUF Gaming {0}"),
    _line(rf"(?:asus{_S})gaming{_S}v16|vivobook{_S}v16", "ASUS Gaming V16"),
    # ASUS chassis codes name the line and size: G713PV is a Strix G17, FX507ZM a TUF F15.
    _line(r"g(?:512|513)[a-z]{1,3}", "ASUS ROG Strix G15"),
    _line(r"g614[a-z]{1,3}", "ASUS ROG Strix G16"),
    _line(r"g(?:712|713)[a-z]{1,3}|g731g[tu]", "ASUS ROG Strix G17"),
    _line(r"g814[a-z]{1,3}", "ASUS ROG Strix G18"),
    _line(r"fx50[67][a-z]{1,3}\d?", "ASUS TUF Gaming F15"),
    _line(r"fa50[67][a-z]{1,3}\d?", "ASUS TUF Gaming A15"),
    _line(r"fx70[67][a-z]{1,3}\d?", "ASUS TUF Gaming F17"),
    _line(r"fa70[67][a-z]{1,3}\d?", "ASUS TUF Gaming A17"),
    _line(r"(fx[57]05)(?:[a-z]{1,2})?", "ASUS TUF Gaming {0}"),
    _line(r"(g(?:75[0-2]|l(?:50[234]|55[23]|70[234])))(?:[a-z]{1,2})?", "ASUS ROG {0}"),
    _line(r"(x550)[a-z]{2,3}", "ASUS {0}"),
    _line(rf"vivobook{_S}(1[4-8]x?)", "ASUS Vivobook {0}"),
    _line(rf"vivobook{_S}pro{_S}(1[4-8]x?)", "ASUS Vivobook Pro {0}"),
    # HP
    _line(rf"omen{_S}x{_S}2{_S}s", "HP Omen X 2S"),
    _line(rf"(?:hp)?victus{_S}(?:by hp{_S})?(1[56])", "HP Victus {0}"),
    _line(rf"(?:hp)?omen{_S}max{_S}(16)", "HP Omen Max {0}"),
    _line(rf"(?:hp)?omen{_S}transcend{_S}(14|16)", "HP Omen Transcend {0}"),
    _line(rf"(?:hp)?omen{_S}(?:gaming laptop{_S})?(?:by hp{_S})?o?(1[5-7])", "HP Omen {0}"),
    _line(rf"pavilion{_S}gaming(?:{_S}laptop)?{_S}(1[567])", "HP Pavilion Gaming {0}"),
    # Lenovo
    _line(rf"legion{_S}pro{_S}(5|7)i?", "Lenovo Legion Pro {0}"),
    _line(rf"legion{_S}(5|7)i?{_S}pro", "Lenovo Legion {0} Pro"),
    _line(rf"legion{_S}slim{_S}(5|7)", "Lenovo Legion Slim {0}"),
    _line(rf"legion{_S}(5|7|9)i?(?!{_S}pro)", "Lenovo Legion {0}"),
    _line(rf"legion{_S}(y\d{{3}}|r[79]000\w?)", "Lenovo Legion {0}"),
    _line(rf"loq{_S}(1[5-7])\w*", "Lenovo LOQ {0}"),
    _line(rf"ideapad{_S}gaming{_S}(3)i?", "Lenovo IdeaPad Gaming {0}"),
    _line(rf"ideapad{_S}(\d){_S}pro{_S}(1[46])", "Lenovo IdeaPad {0} Pro {1}"),
    _line(r"(?:ideapad )?(l340)(?:-1[57]\w*)?", "Lenovo IdeaPad {0}"),
    # Acer
    _line(rf"nitro{_S}v{_S}(1[5-7]){_AI}", "Acer Nitro V {0} {1}"),
    _line(rf"nitro{_S}lite{_S}(16)", "Acer Nitro Lite {0}"),
    _line(rf"nitro{_S}(5|7|1[678])", "Acer Nitro {0}"),
    _line(rf"helios{_S}neo{_S}(1[468]){_AI}", "Acer Predator Helios Neo {0} {1}"),
    _line(rf"helios{_S}(300|500|700|1[68])", "Acer Predator Helios {0}"),
    _line(rf"predator{_S}triton{_S}(\d{{2,3}})", "Acer Predator Triton {0}"),
    # Dell
    _line(r"dell (?:gaming )?(g[357]|g1[56])", "Dell {0}"),
    _line(rf"(g1[56]){_S}(?:55[1-5]\d|7630)", "Dell {0}"),
    _line(rf"alienware{_S}(m1[5-8]|x1[4-7]|1[3-8])(?: ?r\d)?", "Alienware {0}"),
    # Gigabyte
    _line(rf"aorus{_S}master{_S}(1[68])", "Gigabyte Aorus Master {0}"),
    _line(rf"aorus{_S}(?:elite{_S})?(1[5-8]x?)", "Gigabyte Aorus {0}"),
    _line(r"aero x(16)", "Gigabyte Aero X{0}"),
    _line(rf"gigabyte{_S}(g[567])", "Gigabyte {0}"),
    _line(rf"gigabyte{_S}(?:gaming{_S})?(a1[68])", "Gigabyte Gaming {0}"),
    # Others
    _line(rf"yaoshi{_S}(1[5-8])(?:{_S}(pro|ultra))?", "Mechrevo Yaoshi {0} {1}"),
    _line(rf"(?:razer{_S})?blade{_S}(1[4-8])", "Razer Blade {0}"),
    _line(rf"erazer{_S}(crawler|deputy|defender|beast|major){_S}(\w+)", "Medion Erazer {0} {1}"),
    _line(rf"erazer{_S}(crawler|deputy|defender|beast|major){_S}(1[5-8]){_S}([a-z]\d{{1,2}})", "Medion Erazer {0} {1} {2}"),
)  # fmt: skip

# "ROG STRIX" in the title and "G16" alone further down.
_STRIX = re.compile(r"(?<![a-z])strix(?![a-z])")
_STRIX_SIZE = re.compile(r"(?<![a-z0-9])g1[5-8](?![a-z0-9])")
_NOT_PLAIN_STRIX = re.compile(r"scar|zephyrus|dell")

_FAMILIES = re.compile(
    r"(?<![a-z0-9])(?:rog|tuf|strix|zephyrus|katana|cyborg|crosshair|raider|legion|loq|victus|omen|"
    r"predator|helios|alienware|aorus|erazer|razer blade|nitro (?:5|7|v|1[678])|ideapad gaming|"
    r"pavilion gaming|dell g[357]|g15 gaming)(?![a-z])"
)
_NON_GAMING = re.compile(
    r"(?<![a-z0-9])(?:thinkpad|elitebook|probook|zbook|omnibook|latitude|precision|xps|macbook|"
    r"vostro|surface|chromebook|dell pro|travelmate|expertbook|prestige)(?![a-z])"
)
_KEEP_UPPER = re.compile(r"^(?:(?=.*\d)[a-z0-9]+|ai|hx)$")


def is_gaming_family(text: str) -> bool:
    return bool(_FAMILIES.search(fold(text)))


def is_non_gaming_family(text: str) -> bool:
    return bool(_NON_GAMING.search(fold(text)))


def _models_in(text: str) -> list[str]:
    folded = fold(text)
    found: list[str] = []
    for line in _MODELS:
        for match in line.pattern.finditer(folded):
            shown = [
                g.upper() if _KEEP_UPPER.match(g) else g.capitalize() for g in match.groups(default="")
            ]
            found.append(" ".join(line.name.format(*shown).split()))
    if (sku := find_sku_specs(folded)) and sku.model:
        found.append(sku.model)
    return found


def _model_refines(vague: str, precise: str) -> bool:
    return precise.startswith(vague + " ") or (vague != precise and precise.replace(" AI", "") == vague)


def extract_model(title: str = "", description: str = "") -> Extraction[str]:
    result = resolve("model", _models_in(title), _models_in(description), _model_refines)
    if result.value == UNKNOWN and result.conflict is None:
        text = fold(f"{title}\n{description}")
        sizes = set(_STRIX_SIZE.findall(text))
        if len(sizes) == 1 and _STRIX.search(text) and not _NOT_PLAIN_STRIX.search(text):
            return Extraction(f"ASUS ROG Strix {sizes.pop().upper()}")
    # Shops append keyword lists naming other laptops, so a clear title settles it.
    if result.conflict and len(set(_models_in(title))) == 1 and len(set(_models_in(description))) > 1:
        return Extraction(_models_in(title)[0])
    return result


def _brands_in(text: str) -> list[str]:
    folded = fold(text)
    hits = [(m.start(), name) for name, rx in _BRAND_RULES for m in rx.finditer(folded)]
    return list(dict.fromkeys(name for _, name in sorted(hits)))


def extract_brand(title: str = "", description: str = "") -> Extraction[str]:
    model = extract_model(title, description).value
    if model != UNKNOWN:
        maker = "Dell" if model.startswith("Alienware") else model.split()[0]
        return Extraction(maker)
    return resolve("brand", _brands_in(title), _brands_in(description))
