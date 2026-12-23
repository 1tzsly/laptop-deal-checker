"""CPU names, normalised to the full part number when the ad gives one."""

from __future__ import annotations

import re

from src.extract.resolve import Extraction, resolve
from src.normalize import fold

_INTEL_I = re.compile(
    r"(?<![a-z0-9])i ?([3579])[ \-/]*(1?\d{4})(g[1-7])?[ \-]?"
    r"(?:(hx|hk|hq|hs|hf|kf|ks|mq|qm|h|u|p|k|f|m|y)(?![a-z0-9]|\.\d)|(?![a-z0-9]|[.,]\d| ?(?:mhz|mt|go|gb)))"
)
_INTEL_ULTRA = re.compile(r"(?<![a-z0-9])ultra ?([579])[ \-]*(\d{3}) ?(hx|hk|h|u|v|k)(?![a-z0-9])")
_INTEL_CORE = re.compile(r"(?<![a-z0-9])core ?([3579])[ \-]*(\d{3}) ?(hx|h|u)(?![a-z0-9])")
_RYZEN_AI = re.compile(
    r"(?<![a-z0-9])ryzen ?(?:ai ?([579])|([579]) ?ai) ?(?:(hx) ?)?(\d{3})(?![a-z0-9]|[.,]\d)"
)
_RYZEN = re.compile(
    r"(?<![a-z0-9])(?:ryzen ?|r)([3579])(?: ?pro)?[ \-]*(\d{4}|2[1-7]0) ?"
    r"(?:(hx3d|hx|hs|h|u|x|g)(?![a-z0-9]|\.\d)|(?![a-z0-9]|[.,]\d| ?(?:mhz|mt|go|gb)))"
)
_GEN = r"(\d{1,2}) ?(?:eme|ieme|th|e|er|nd|rd)? ?(?:gen|generation)\b"
_INTEL_GEN_AFTER = re.compile(rf"(?<![a-z0-9])i ?([3579])(?: de| -|,)? ?(?:la )?{_GEN}")
_INTEL_ORDINAL_AFTER = re.compile(r"(?<![a-z0-9])i ?([3579]) (\d{1,2})(?:eme|ieme|th|e)\b")
_INTEL_GEN_BEFORE = re.compile(rf"{_GEN} (?:intel )?(?:core )?i ?([3579])(?![a-z0-9])")
# "i510gh": i5, 10th generation, H series.
_INTEL_GEN_GLUED = re.compile(r"(?<![a-z0-9])i([3579])(1[0-4])g(?:en)?h?(?![a-z0-9])")
_INTEL_FAMILY = re.compile(r"(?<![a-z0-9])i ?([3579])(?![a-z0-9]|[.,]\d)")
_INTEL_CORE_SPACED = re.compile(r"\bcore i ([3579])\b")
_RYZEN_FAMILY = re.compile(r"(?<![a-z0-9])ryzen ?([3579])(?![a-z0-9]|[.,]\d)")
# "Ryzen 7 4060" is a Ryzen 7 next to an RTX 4060, not a Ryzen 7 4060.
_GPU_NUMBERS = re.compile(r"[2345]0[5-9]0")


def _cpus_in(text: str) -> list[str]:
    folded = _INTEL_CORE_SPACED.sub(r"core i\1", fold(text)).replace("\n", " ; ").replace("rayzen", "ryzen")
    found: list[str] = []
    for m in _INTEL_I.finditer(folded):
        digits, graphics, suffix = m[2], m[3] or "", m[4] or ""
        if not suffix and not graphics and _GPU_NUMBERS.fullmatch(digits):
            continue
        found.append(f"Intel Core i{m[1]}-{digits}{(graphics or suffix).upper()}")
    found += [f"Intel Core Ultra {m[1]} {m[2]}{m[3].upper()}" for m in _INTEL_ULTRA.finditer(folded)]
    found += [f"Intel Core {m[1]} {m[2]}{m[3].upper()}" for m in _INTEL_CORE.finditer(folded)]
    for m in _RYZEN_AI.finditer(folded):
        # AMD writes "Ryzen AI 9 HX 375" but "Ryzen AI 7 350".
        found.append(f"AMD Ryzen AI {m[1] or m[2]} {'HX ' if m[3] else ''}{m[4]}")
    for m in _RYZEN.finditer(folded):
        if not m[3] and _GPU_NUMBERS.fullmatch(m[2]):
            continue
        found.append(f"AMD Ryzen {m[1]} {m[2]}{(m[3] or '').upper()}")
    found += [f"Intel Core i{m[1]} gen {int(m[2])}" for m in _INTEL_GEN_AFTER.finditer(folded)]
    found += [f"Intel Core i{m[1]} gen {int(m[2])}" for m in _INTEL_ORDINAL_AFTER.finditer(folded)]
    found += [f"Intel Core i{m[1]} gen {int(m[2])}" for m in _INTEL_GEN_GLUED.finditer(folded)]
    found += [f"Intel Core i{m[2]} gen {int(m[1])}" for m in _INTEL_GEN_BEFORE.finditer(folded)]
    found += [f"Intel Core i{m[1]}" for m in _INTEL_FAMILY.finditer(folded)]
    found += [f"AMD Ryzen {m[1]}" for m in _RYZEN_FAMILY.finditer(folded)]
    return found


def is_exact_cpu(cpu: str) -> bool:
    """True for a part number, False for "Intel Core i7" or "Intel Core i7 gen 12"."""
    return bool(re.search(r"\d{3}", cpu))


def _intel_generation(cpu: str) -> int | None:
    if m := re.search(r"gen (\d+)$", cpu):
        return int(m[1])
    if m := re.match(r"Intel Core i\d-(\d{4,5})(G\d)?", cpu):
        digits = m[1]
        return int(digits[:2]) if len(digits) == 5 or digits[0] == "1" else int(digits[0])
    return None


def cpu_family(cpu: str) -> str | None:
    """Family and generation, such as "Intel Core i7 gen 12" or "AMD Ryzen 7 7000 series".

    ``None`` when the generation is not known, as in a bare "Intel Core i7".
    """
    if m := re.match(r"Intel Core i\d", cpu):
        generation = _intel_generation(cpu)
        return None if generation is None else f"{m[0]} gen {generation}"
    if m := re.match(r"(Intel Core (?:Ultra )?\d) (\d)\d\d", cpu):
        return f"{m[1]} series {m[2]}"
    if m := re.match(r"(AMD Ryzen AI \d) (?:HX )?(\d)\d\d", cpu):
        return f"{m[1]} {m[2]}00 series"
    if m := re.match(r"(AMD Ryzen \d) (\d)(\d{2,3})", cpu):
        return f"{m[1]} {m[2]}{'0' * len(m[3])} series"
    return None


def cpu_refines(vague: str, precise: str) -> bool:
    if is_exact_cpu(vague):
        # "i7-9750" is a sloppy way to write "i7-9750H".
        return re.fullmatch(re.escape(vague) + r"[A-Z]+\d?", precise) is not None
    if bare := re.fullmatch(r"Intel Core i(\d)", vague):
        # Sellers still say "i9" for a Core Ultra 9 and "i7" for a Core 7.
        if re.match(rf"Intel Core (?:Ultra )?{bare[1]} ", precise):
            return True
    tier = re.match(r"(Intel Core i\d|AMD Ryzen \d)", vague)
    same_tier = tier is not None and re.match(re.escape(tier[1]) + r"(?!\d)", precise) is not None
    if tier and precise.startswith("AMD Ryzen AI"):
        same_tier = precise.split()[3] == tier[1][-1] and tier[1].startswith("AMD")
    if not same_tier:
        return False
    generation = _intel_generation(vague)
    return generation is None or generation == _intel_generation(precise)


def extract_cpu(title: str = "", description: str = "") -> Extraction[str]:
    in_description = _cpus_in(description)
    # Keyword lists ("i5 i7 i9 gamer") lose to an actual part number.
    in_description = [c for c in in_description if is_exact_cpu(c)] or in_description
    return resolve("cpu", _cpus_in(title), in_description, cpu_refines)
