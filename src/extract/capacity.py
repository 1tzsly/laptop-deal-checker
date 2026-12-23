"""RAM and storage. Every "N Go" in an ad is VRAM, RAM, SSD, HDD or noise.

Sizes are claimed in order of how clearly they are labelled, and a claimed size
is removed from the text so that nothing is counted twice:

1. noise (clock speeds, caches, "extensible jusqu'à 64 Go")
2. VRAM ("8 Go GDDR6", "VRAM 6 Go")
3. RAM ("16 Go DDR5", "RAM : 32 Go", "16/512")
4. storage ("512 Go SSD", "HDD 1 To")
5. an unlabelled "RTX 3050 16Go" is RAM only if that GPU never had 16 GB of VRAM
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.extract.gpu import LAPTOP_VRAM_GB, extract_gpu
from src.extract.resolve import Extraction, resolve
from src.models import UNKNOWN
from src.normalize import fold

# A unit may be glued to the word it measures: "32gbram", "1tbssd".
_UNIT_END = r"(?:(?![a-z0-9])|(?=ram|ddr|ssd|hdd|nvme))"
_G = rf"(?:go|gb|gib|gigas?|g){_UNIT_END}"
_T = rf"(?:to|tb|tera|t){_UNIT_END}"
_RAM_SIZES = frozenset({4, 6, 8, 12, 16, 18, 20, 24, 32, 36, 40, 48, 64, 96, 128})
_RAM_WORD = r"(?:ram|memoire vive|memoire ram|ddr|memory)"
# Where a size may start. "8/16 Go RAM" offers a choice, so its 16 is not a claim, but the
# slash in "i5-12450H/16 Go RAM" only separates two parts.
_START = r"(?<![\d.,])(?<![^a-z0-9]\d/)(?<![^a-z0-9]\d\d/)(?<!\A\d/)(?<!\A\d\d/)"
_DISK_NUMBERS = r"(?:118|120|128|240|250|256|480|500|512|1000|1024|2000|2048)"

_NOISE = [
    re.compile(p)
    for p in (
        r"\d{3,5} ?(?:mhz|mt/?s?|mb/s|mo/s|go/s|gb/s|hz)\b",
        r"(?<=ddr)[ \-]\d{4}\b",
        r"cache[^\n,;]{0,25}?\d+ ?(?:mo|mb)\b|\d+ ?(?:mo|mb)\b",
        rf"pcie(?: ?express)?(?: ?r)?(?: ?gen)?(?: ?[345](?! ?{_T})(?:\.\d)?)?(?: ?x ?\d)?",
        r"gen ?\d(?:\.\d)?(?: ?x ?\d)?",
        r"\bm\.?2\b(?: 22\d0)?",
        # "RAM max 64 Go", but not "RTX 2060 Max-Q 16 Go"
        rf"(?:(?:extensible|evolutif|evolutive|upgradable|maximum|max(?!(?: ?- ?| )?[qp]\b))[^\d\n]{{0,20}}|jusqu ?'?a |up to )\d+ ?(?:{_G}|{_T})",
        r"\b(?:emplacement|slot|port)s?\b[^\n,;]{0,30}(?:ssd|hdd|nvme|ram)",
        r"windows ?1[01]",
    )
]
# System RAM is never plain DDR6: "RTX 4060 8GB DDR6" is video memory.
_VIDEO_DDR = re.compile(r"(?<![a-z])ddr ?6(?!\d)")
# The digit of "DDR4" must never be read as a size.
_DDR = re.compile(r"(?<![a-z])(?:lp ?)?ddr ?[345]?[lx]?(?![a-z])")
# "16 Go (8+8) RAM", "1 To SSD (512 Go + 512 Go)": the total is already stated.
_BREAKDOWN = re.compile(
    rf"(\d ?(?:{_G}|{_T})(?: \w+){{0,3}}) ?\( ?\d+ ?(?:{_G})? ?\+ ?\d+ ?(?:{_G})? ?\)"
)
# "RAM 8+8 Go" is two sticks. "RTX 4060 8 Go + 8 Go RAM" is video memory, then RAM.
_TWO_STICKS = re.compile(
    rf"(?:(?P<gpu>\b(?:rtx|gtx|rx|mx) ?\d{{3,4}}(?:(?!{_RAM_WORD})[^\d\n]){{0,12}})|(?P<label>(?<![a-z]){_RAM_WORD}\b[^\d\n;,]{{0,12}}))?"
    rf"{_START}(?P<first>\d{{1,2}}) ?(?P<unit>{_G})? ?\+ ?(?P<second>\d{{1,2}}) ?{_G}"
    r"(?! ?(?:de )?(?:v ?ram|gddr|dedie|video|memoire (?:video|graphi)|graphi|carte|gpu|rtx|gtx|rx|nvidia|geforce|radeon))"
)
# "1 To + 1 To", "SSD 1 To + SSD 1 To", but not "1 To + 1 To HDD"
_TWO_DRIVES = re.compile(
    rf"(?<!\d)(\d) ?{_T}(?: ssd)? ?(?:plus|et|\+) ?(?:ssd )?(\d) ?{_T}(?! ?(?:hdd|hhd|disque))"
)
# "double SSD (500 Go & 256 Go)", or "NVMe SSD: 256 Go" then "SSD 2: 500 Go" on the next line
_DOUBLE_SSD = re.compile(
    rf"(?:(?:double|deux|2) ssd ?\(?|ssd ?\() ?(\d{{3,4}}) ?{_G} ?(?:&|\+|et|,|/) ?(\d{{3,4}}) ?{_G}"
)
_SECOND_SSD = re.compile(r"(?<=[a-z0-9])[^\w\n]*\n[^\w\n]*(?:ssd|nvme) ?2 ?:")
# "2x8 Go", "2 x 512 Go SSD", "2x1 To"
_KIT_BEFORE = re.compile(rf"(?<!\d)([1-4]) ?[x*] ?(?:(\d{{1,4}}) ?{_G}|(\d) ?{_T})")
_KIT_AFTER = re.compile(rf"(?<!\d)(\d{{1,2}}) ?{_G} ?[x*] ?([1-4])(?!\d)")

_VRAM = [
    re.compile(p)
    for p in (
        rf"(?<![\d.,])(\d{{1,2}}) ?(?:{_G})? ?(?:de )?(?:v ?ram\b|(?:memoire )?gddr\w*|(?:memoire )?dediee?s?\b|memoire (?:video|graphique)|graphi\w+)",
        rf"(?:\bv ?ram|memoire (?:video|graphique)|gddr\d?x?)\b[^\d\n,;]{{0,15}}(\d{{1,2}}) ?{_G}",
        # "Carte graphique de 4 Go de memoire"
        rf"(?:gpu|carte graphique)\b[^\d\n]{{0,25}}(\d{{1,2}}) ?{_G} (?:de )?memoire\b(?! (?:vive|ram))",
    )
]
_RAM = [
    re.compile(p)
    for p in (
        rf"{_START}(\d{{1,3}})(?:\.0)? ?(?:{_G})? ?(?:de |of )?(?:memoire )?\(? ?{_RAM_WORD}(?![a-z])",
        rf"(?<![\d.,])(\d{{1,2}}) ?(?:{_G})? ?ddr(?![a-z])",
        rf"(?<![a-z]){_RAM_WORD}\b[^\d\n;,]{{0,25}}(\d{{1,3}})(?:\.0)?(?![\d.]|/\d| ?{_T}| ?(?:x|pouce|\"))(?: ?{_G})?",
        rf"(?<![a-z])memoire\b[^\d\n;,]{{0,12}}(\d{{1,3}}) ?{_G}",
        rf"{_START}(\d{{1,3}}) ?{_G} (?:de )?memoire\b",
    )
]
# "16/512", "16Go/512Go", "32/1tb"
_SHORTHAND = re.compile(
    rf"{_START}(\d{{1,2}}) ?(?:{_G})? ?/ ?(?=(?:{_DISK_NUMBERS}(?!\d)|[124] ?{_T}))"
)
# In "RTX 4060 8 Go/512 Go SSD/16 Go RAM" the first size is video memory, not RAM.
_ENDS_WITH_GPU = re.compile(r"\b(?:rtx|gtx|rx|mx) ?\d{3,4}[^\d\n]{0,12}\Z")
# "i5 12500H/16/RTX 3050"
_BETWEEN_SLASHES = re.compile(r"(?<=[a-z])/(8|16|24|32|64)/(?=[a-z ])")
_BARE_SIZE = re.compile(rf"(?<![\d.,])(\d{{1,3}}) ?{_G}")

_SSD_WORD = r"(?:ssd|sdd|ssfd|nvme|nvm)"
_LABEL = re.compile(
    rf"(?<![a-z])(?:(?P<ssd>{_SSD_WORD}(?:[ \-/(,]*{_SSD_WORD})*)|(?P<hdd>hdd|hhd|disque mecanique))(?![a-z])"
)
_SIZE = re.compile(
    rf"(?<![\d.,])(?:(?P<tb>\d(?:[.,]\d+)?) ?{_T}|(?P<gb>\d{{3,4}}) ?{_G}|"
    rf"(?P<bare>{_DISK_NUMBERS})(?![\d.,]|[ ]?(?:nits|x|w\b|v\b|dh|cm|go|gb)))"
)
# "SSD + HDD, 1,26 To au total" gives neither drive's size.
_COMBINED_TOTAL = re.compile(rf"\d+(?:[.,]\d+)? ?(?:{_T}|{_G}) au total")
_SHARED_LABEL = re.compile(rf"\d+(?:[.,]\d+)? ?(?:{_T}|{_G}) (?:ssd ?/ ?hdd|hdd ?/ ?ssd)")
# "Disque dur" alone is used for SSDs too; next to a separate SSD it is the HDD.
_HARD_DISK_AND_SSD = re.compile(
    rf"disque dur ?:? ?(?=\d+ ?(?:{_T}|{_G}) ?(?:\+|et|plus|,|/|avec) ?(?:un )?{_SSD_WORD})"
    rf"|(?<=ssd)([^\n;]{{0,14}}(?:\+|et|plus|,|/) ?(?:un )?)disque dur(?= ?:? ?(?:de )?\d+ ?(?:{_T}|{_G})(?! ?{_SSD_WORD}))"
)
_SEGMENT = re.compile(r"\n|;|,(?!\d)|\. ")


@dataclass(frozen=True, slots=True)
class Disk:
    size_gb: int | None
    kind: str  # "ssd", "hdd" or "unknown"


@dataclass(frozen=True, slots=True)
class Capacities:
    ram: tuple[int, ...]
    bare: tuple[int, ...]
    disks: tuple[Disk, ...]


def _snap(size: float) -> int:
    """Windows shows a 512 GB drive as 476 Go and makers sell 1 TB as 1000 GB."""
    for low, high, nominal in (
        (117, 128, 128), (230, 256, 256), (465, 512, 512),
        (920, 1024, 1024), (1800, 2048, 2048), (3600, 4096, 4096),
    ):  # fmt: skip
        if low <= size <= high:
            return nominal
    return round(size)


def _kit_total(match: re.Match[str]) -> str:
    count, gigabytes, terabytes = match.groups()
    return f"{int(count) * int(gigabytes)} go" if gigabytes else f"{int(count) * int(terabytes)} to"


def _sticks_total(match: re.Match[str]) -> str:
    total = int(match["first"]) + int(match["second"])
    # Two different sizes with no "RAM" before them may be video memory and RAM.
    two_sticks = match["label"] or match["first"] == match["second"]
    video_memory_first = match["gpu"] and match["unit"]
    if video_memory_first or not two_sticks or total not in _RAM_SIZES:
        return match[0]
    return f"{match['gpu'] or match['label'] or ''}{total} go"


def read_capacities(text: str) -> Capacities:
    rest = _DDR.sub("ddr", _VIDEO_DDR.sub("gddr", fold(text)))
    for pattern in _NOISE:
        rest = pattern.sub(" ", rest)
    rest = _TWO_STICKS.sub(_sticks_total, _BREAKDOWN.sub(r"\1 ", rest))
    rest = _TWO_DRIVES.sub(lambda m: f"{int(m[1]) + int(m[2])} to", rest)
    rest = _DOUBLE_SSD.sub(lambda m: f"ssd {_snap(int(m[1])) + _snap(int(m[2]))} go", rest)
    rest = _SECOND_SSD.sub(" + ssd ", rest)
    rest = _KIT_BEFORE.sub(_kit_total, rest)
    rest = _KIT_AFTER.sub(lambda m: f"{int(m[1]) * int(m[2])} go", rest)
    for pattern in _VRAM:
        rest = pattern.sub(" ; ", rest)

    ram: list[int] = []
    ram_or_vram: list[int] = []  # used only when no other size is claimed as RAM

    def claim(match: re.Match[str]) -> str:
        if int(match[1]) not in _RAM_SIZES:
            return match[0]
        after_gpu = match.re is _SHORTHAND and _ENDS_WITH_GPU.search(match.string[: match.start()])
        (ram_or_vram if after_gpu else ram).append(int(match[1]))
        return " , "

    for pattern in (_SHORTHAND, _BETWEEN_SLASHES, *_RAM):
        rest = pattern.sub(claim, rest)
    bare = [int(m[1]) for m in _BARE_SIZE.finditer(rest) if int(m[1]) in _RAM_SIZES]
    return Capacities(tuple(ram or ram_or_vram), tuple(bare), tuple(_read_disks(rest)))


def _read_disks(text: str) -> list[Disk]:
    text = _HARD_DISK_AND_SSD.sub(lambda m: f"{m[1] or ''}hdd ", text)
    if len({m.lastgroup for m in _LABEL.finditer(text)}) > 1:
        text = _SHARED_LABEL.sub(" ssd hdd ", _COMBINED_TOTAL.sub(" ", text))
    disks: list[Disk] = []
    for segment in _SEGMENT.split(text):
        disks += _read_segment(segment)
    return disks


def _read_segment(segment: str) -> list[Disk]:
    labels = [(m.start(), m.end(), "ssd" if m["ssd"] else "hdd") for m in _LABEL.finditer(segment)]
    sizes = [(m.start(), m.end(), _size_of(m), m["bare"] is not None) for m in _SIZE.finditer(segment)]
    if re.search(r"au total|total de", segment) and len({kind for *_, kind in labels}) > 1:
        sizes = []
    free = list(labels)
    # "SSD 512 Go + HDD 1 To" puts the label first, "512 Go SSD + 1 To HDD" last.
    label_first = bool(labels and sizes and labels[0][0] < sizes[0][0])
    disks: list[Disk] = []
    for index, (start, end, size, bare) in enumerate(sizes):
        reach = 6 if bare else 30
        # In "1 To + 256 Go SSD" the label belongs to 256 Go: it cannot jump over a size.
        previous_end = max((s[1] for s in sizes[:index] if not s[3]), default=0)
        next_start = min((s[0] for s in sizes[index + 1 :] if not s[3]), default=len(segment))
        before = [x for x in free if x[0] >= previous_end and 0 <= start - x[1] <= reach]
        after = [x for x in free if x[1] <= next_start and 0 <= x[0] - end <= min(reach, 15)]
        choice = (before[-1:] or after[:1]) if label_first else (after[:1] or before[-1:])
        if choice:
            free.remove(choice[0])
            disks.append(Disk(size, choice[0][2]))
        elif not bare:
            disks.append(Disk(size, "unknown"))
    if [disk.kind for disk in disks].count("unknown") == 1 and "hdd" in {disk.kind for disk in disks}:
        # "512 Go + 1 To HDD": the drive that is not the hard disk is the SSD.
        disks = [Disk(d.size_gb, "ssd") if d.kind == "unknown" else d for d in disks]
    ssds = {disk.size_gb or 0 for disk in disks if disk.kind == "ssd"}
    if len(ssds) > 1 and not re.search(r"\bou\b|\bor\b", segment):
        # "256 Go SSD NVMe + 1 To SSD": two drives in the same laptop.
        total = _stated_total(ssds) or sum(ssds)
        disks = [d for d in disks if d.kind != "ssd"] + [Disk(total, "ssd")]
    claimed = {disk.kind for disk in disks}
    disks += [Disk(None, kind) for kind in {x[2] for x in free} - claimed]
    return disks


def _stated_total(sizes: set[int]) -> int | None:
    """3 To when an ad lists "1 To", "2 To" and "capacité totale de 3 To"."""
    ordered = sorted(sizes)
    return ordered[-1] if len(ordered) > 2 and ordered[-1] == sum(ordered[:-1]) else None


def _size_of(match: re.Match[str]) -> int:
    if match["tb"]:
        return _snap(float(match["tb"].replace(",", ".")) * 1024)
    return _snap(float(match["gb"] or match["bare"]))


def extract_ram(title: str = "", description: str = "") -> Extraction[int]:
    in_title, in_description = read_capacities(title), read_capacities(description)
    if in_title.ram or in_description.ram:
        return resolve("ram_gb", in_title.ram, in_description.ram)
    gpu = extract_gpu(title, description).value
    vram = LAPTOP_VRAM_GB.get(gpu)
    if vram is None:
        return Extraction(UNKNOWN)

    def not_vram(sizes: tuple[int, ...]) -> list[int]:
        return [s for s in sizes if s >= 16 and s not in vram]

    return resolve("ram_gb", not_vram(in_title.bare), not_vram(in_description.bare))


def _storage_type(disks: tuple[Disk, ...]) -> list[str]:
    kinds = {disk.kind for disk in disks} - {"unknown"}
    if kinds == {"ssd", "hdd"}:
        return ["ssd+hdd"]
    return sorted(kinds)


def _storage_sizes(disks: tuple[Disk, ...], kind: str) -> list[int]:
    """Size of the drive that sets the price: the SSD whenever there is one."""
    wanted = "hdd" if kind == "hdd" else "ssd"
    labelled = [d.size_gb for d in disks if d.kind == wanted and d.size_gb]
    sizes = labelled or [d.size_gb for d in disks if d.kind == "unknown" and d.size_gb]
    total = _stated_total(set(sizes))
    return [total] if total else sizes


def extract_storage(title: str = "", description: str = "") -> tuple[Extraction[int], Extraction[str]]:
    """``(storage_gb, storage_type)``. For "ssd+hdd" the size is the SSD's."""
    in_title, in_description = read_capacities(title).disks, read_capacities(description).disks
    kind = resolve(
        "storage_type",
        _storage_type(in_title),
        _storage_type(in_description),
        lambda vague, precise: vague in precise.split("+"),
    )
    size = resolve(
        "storage_gb",
        _storage_sizes(in_title, kind.value),
        _storage_sizes(in_description, kind.value),
    )
    return size, kind
