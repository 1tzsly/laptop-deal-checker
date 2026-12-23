"""Command line: judge a pasted ad, or every ad in saved pages.

    python -m src.cli check --price 8500 "MSI Katana 15 i7-12650H RTX 4060 16Go 512Go SSD"
    python -m src.cli pages data/raw/page-01.html
    python -m src.cli summary
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from src.clean.pipeline import CleanResult, clean_ads, clean_one
from src.clean.price_text import find_asking_price
from src.compare.matching import UsedAd, used_market
from src.compare.reference import NewPriceTable, PartsPriceTable
from src.compare.verdict import Report, judge
from src.config import (
    DEFAULT_RAW_DIR,
    DEFAULT_SETTINGS_PATH,
    NEW_PRICES_CSV,
    RAM_SSD_CSV,
    Settings,
    load_settings,
)
from src.console import use_utf8
from src.ingest.avito_html import AvitoNextDataHtmlSource
from src.ingest.privacy import redact_contacts
from src.ingest.source import SourceError
from src.models import SPEC_FIELDS, UNKNOWN, CleanAd, CpuSource, RawAd, RejectionReason, SellerType
from src.normalize import fingerprint_text

_CONDITIONS = ("Neuf", "Comme neuf", "Très bon", "Bon", "Correct", "Endommagé")


@dataclass(frozen=True, slots=True)
class Context:
    """Everything a verdict is measured against."""

    settings: Settings
    parts: PartsPriceTable
    new_prices: NewPriceTable
    saved_ads: list[RawAd]
    market: list[UsedAd]

    def judge(self, ad: CleanAd) -> Report:
        return judge(ad, self.market, self.parts, self.new_prices, self.settings)

    def without(self, pasted_text: str) -> Context:
        """The same context without the saved copy of a pasted ad, or any repost of it.

        A pasted ad has no id, and its lines rarely match the saved page: the website puts
        the price and the city between the title and the description.
        """
        pasted = f" {fingerprint_text(pasted_text)} "
        copies = [ad for ad in self.saved_ads if _is_inside(ad, pasted)]
        cleaned = [ad for copy in copies if isinstance(ad := clean_one(copy, self.settings), CleanAd)]
        ids, fingerprints = {ad.id for ad in cleaned}, {ad.fingerprint for ad in cleaned}
        market = [u for u in self.market if u.ad.id not in ids and u.ad.fingerprint not in fingerprints]
        return replace(self, market=market)


def _is_inside(ad: RawAd, pasted: str) -> bool:
    title, description = fingerprint_text(ad.title), fingerprint_text(ad.description)
    # A short title such as "MSI Katana 15" could be part of somebody else's ad.
    is_distinctive = len(title) + len(description) >= 30 or pasted.strip() == title
    return is_distinctive and f" {title} " in pasted and (not description or f" {description} " in pasted)


def build_context(args: argparse.Namespace) -> Context:
    settings = load_settings(args.settings)
    parts = PartsPriceTable.load(args.ram_ssd_prices)
    saved_ads: list[RawAd] = []
    if args.market.exists() and (args.market.is_file() or any(args.market.glob("*.htm*"))):
        saved_ads = list(AvitoNextDataHtmlSource(args.market).read())
    else:
        print(f"note: no saved pages in {args.market}, so there is no used market to compare with.\n", file=sys.stderr)  # fmt: skip
    market = used_market(clean_ads(saved_ads, settings).accepted, parts, settings)
    return Context(settings, parts, NewPriceTable.load(args.new_prices), saved_ads, market)


def _clean(path: Path, settings: Settings) -> CleanResult:
    return clean_ads(AvitoNextDataHtmlSource(path).read(), settings)


def render(report: Report, context: Context) -> str:
    ad, specs, change = report.ad, report.ad.specs, report.adjustment
    lines = [
        f"VERDICT: {report.verdict.upper()}{' (rough)' if report.rough else ''}",
        *(f"  - {reason}" for reason in report.reasons),
        *(f"  ! {warning}" for warning in report.warnings),
        "",
        f"Asking price        {ad.price:,} DH",
        f"RAM adjustment      {change.ram_dh:+,} DH",
        f"Storage adjustment  {change.storage_dh:+,} DH",
        f"Adjusted price      {report.adjusted_price:,} DH  "
        f"(as if {context.settings.baseline_ram_gb} GB RAM + {context.settings.baseline_storage_gb} GB SSD)",
        *(f"  note: {note}" for note in change.notes),
        "",
    ]
    counts = ", ".join(f"{level}: {count}" for level, count in report.match.counts)
    if report.stats is None:
        lines += [
            f"Match level         none (needs {context.settings.min_comparables} ads; found {counts})",
            "Used median         not enough data",
            "IQR range           not enough data",
            "Compared ads        0 (0 shop, 0 private)",
        ]
    else:
        stats = report.stats
        lines += [
            f"Match level         {report.match.level} ({counts})",
            f"Used median         {stats.median:,.0f} DH",
            f"IQR range           {stats.q1:,.0f} to {stats.q3:,.0f} DH",
            f"Compared ads        {stats.count} "
            f"({report.seller_count(SellerType.SHOP)} shop, {report.seller_count(SellerType.PRIVATE)} private)",
        ]
    if report.new_price is None:
        lines.append("New price           not on file for this model and GPU")
    else:
        new = report.new_price
        dates = new.last_date if new.first_date == new.last_date else f"{new.first_date} to {new.last_date}"
        same = "same CPU" if new.same_cpu else "same model and GPU, CPU differs or unknown"
        offers = "offer" if new.offers == 1 else "offers"
        lines.append(f"New price           {new.median_dh:,.0f} DH (median of {new.offers} {offers}, {same}, {dates})")
    lines += ["", "Specs read from the ad"]
    lines += [f"  {name:<18}{getattr(specs, name)}" for name in SPEC_FIELDS if getattr(specs, name) != UNKNOWN]
    lines.append(f"Unknown specs       {', '.join(specs.unknown_fields()) or 'none'}")
    if specs.cpu_source == CpuSource.TABLE:
        lines.append("  the CPU is not in the ad: it is the only one this model and GPU were sold with")
    if specs.likely_cpus:
        lines.append(f"Likely CPU          {' or '.join(specs.likely_cpus)} (not stated in the ad, not used to match)")
    lines += [f"  conflict: {conflict}" for conflict in specs.conflicts]
    if context.parts.is_sample or (report.new_price and report.new_price.is_sample):
        lines += ["", "CAUTION: data/reference still holds invented SAMPLE prices. Replace them with real shop prices."]  # fmt: skip
    return "\n".join(lines)


def to_json(report: Report) -> dict[str, Any]:
    stats, new, ad = report.stats, report.new_price, report.ad
    return {
        "id": ad.id,
        "title": ad.title,
        "verdict": str(report.verdict),
        "rough": report.rough,
        "reasons": list(report.reasons),
        "warnings": list(report.warnings),
        "asking_price_dh": ad.price,
        "ram_adjustment_dh": report.adjustment.ram_dh,
        "storage_adjustment_dh": report.adjustment.storage_dh,
        "adjusted_price_dh": report.adjusted_price,
        "match_level": str(report.match.level),
        "match_counts": {str(level): count for level, count in report.match.counts},
        "used": stats and {
            "count": stats.count, "q1": stats.q1, "median": stats.median, "q3": stats.q3,
            "shop": report.seller_count(SellerType.SHOP),
            "private": report.seller_count(SellerType.PRIVATE),
        },
        "new_price": new and {
            "median_dh": new.median_dh, "offers": new.offers, "same_cpu": new.same_cpu,
            "first_date": new.first_date, "last_date": new.last_date, "is_sample": new.is_sample,
        },
        "specs": {name: getattr(ad.specs, name) for name in SPEC_FIELDS},
        "unknown_specs": ad.specs.unknown_fields(),
        "conflicts": list(ad.specs.conflicts),
        "cpu_source": str(ad.specs.cpu_source),
        "likely_cpus": list(ad.specs.likely_cpus),
    }  # fmt: skip


def run_check(args: argparse.Namespace) -> int:
    if args.file:
        text = args.file.read_text(encoding="utf-8-sig")  # Notepad may add a byte order mark
    elif args.text:
        text = " ".join(args.text)
    else:
        if sys.stdin.isatty():
            end = "Ctrl-Z and Enter" if os.name == "nt" else "Ctrl-D"
            print(f"Paste the ad (title on the first line), then press {end}:", file=sys.stderr)
        text = sys.stdin.read()
    text = redact_contacts(text.strip())
    title, _, description = text.partition("\n")
    if not title:
        print("error: the ad is empty", file=sys.stderr)
        return 2

    price = args.price
    if price is None:
        found = find_asking_price(text)
        if found.value == UNKNOWN:
            print(f"error: {found.conflict or 'no asking price found in the ad'}. Give it with --price.", file=sys.stderr)  # fmt: skip
            return 2
        price = found.value
    raw = RawAd(
        id="pasted", title=title, description=description, price=price, city=UNKNOWN,
        date=UNKNOWN, condition=args.condition or UNKNOWN, seller_type=SellerType(args.seller),
    )  # fmt: skip
    context = build_context(args).without(text)
    outcome = clean_one(raw, context.settings)
    if isinstance(outcome, RejectionReason):
        print(f"NO VERDICT: this ad was filtered out ({outcome}).")
        return 1
    report = context.judge(outcome)
    print(json.dumps(to_json(report), ensure_ascii=False, indent=2) if args.json else render(report, context))
    return 0


def run_pages(args: argparse.Namespace) -> int:
    context = build_context(args)
    result = _clean(args.path, context.settings)
    reports = [context.judge(ad) for ad in result.accepted]
    if args.json:
        payload = {"rejected": result.rejection_counts(), "reports": [to_json(r) for r in reports]}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.details:
        for report in reports:
            print(f"=== {report.ad.title}\n{render(report, context)}\n")
    else:
        print(f"{'VERDICT':<18} {'ASKING':>7} {'ADJUSTED':>8} {'MEDIAN':>7} {'ADS':>3} {'NEW':>7}  {'MATCH':<14} TITLE")
        for r in sorted(reports, key=lambda r: (r.verdict, r.ad.price)):
            used_median = f"{r.stats.median:.0f}" if r.stats else "-"
            new = f"{r.new_price.median_dh:.0f}" if r.new_price else "-"
            ads = r.stats.count if r.stats else max(count for _, count in r.match.counts)
            verdict = f"{r.verdict} (rough)" if r.rough else str(r.verdict)
            print(
                f"{verdict:<18} {r.ad.price:>7} {r.adjusted_price:>8} {used_median:>7} {ads:>3} {new:>7}  "
                f"{r.match.level:<14} {r.ad.title[:60]}"
            )
        print()
    _print_summary(result)
    return 0


def run_summary(args: argparse.Namespace) -> int:
    _print_summary(_clean(args.path, load_settings(args.settings)))
    return 0


def _print_summary(result: CleanResult) -> None:
    ads = result.accepted
    new = sum(ad.is_new for ad in ads)
    shops = sum(ad.seller_type == SellerType.SHOP for ad in ads)
    print(f"{result.total} listings read, {len(ads)} gaming laptops kept, {len(result.rejected)} rejected")
    for reason, count in result.rejection_counts().items():
        print(f"  {count:>4}  {reason}")
    if not ads:
        return
    print(f"kept: {len(ads) - new} used, {new} new; {shops} from shops, {len(ads) - shops} private or unknown")
    print("spec coverage among kept ads:")
    for name in SPEC_FIELDS:
        known = sum(getattr(ad.specs, name) != UNKNOWN for ad in ads)
        print(f"  {name:<18}{known / len(ads):>5.0%}")
    filled = sum(ad.specs.cpu_source == CpuSource.TABLE for ad in ads)
    likely = sum(bool(ad.specs.likely_cpus) for ad in ads)
    print(f"cpu not stated: {filled} filled from the model table, {likely} more with likely CPUs only")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.cli", description="Is this used gaming laptop fairly priced?")
    commands = parser.add_subparsers(dest="command", required=True)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--settings", type=Path, default=DEFAULT_SETTINGS_PATH, help="settings JSON")

    compare = argparse.ArgumentParser(add_help=False, parents=[common])
    compare.add_argument("--market", type=Path, default=DEFAULT_RAW_DIR, metavar="PATH", help="saved pages that form the used market (default: data/raw)")
    compare.add_argument("--new-prices", type=Path, default=NEW_PRICES_CSV, help="CSV of new laptop prices")
    compare.add_argument("--ram-ssd-prices", type=Path, default=RAM_SSD_CSV, help="CSV of RAM and SSD prices")
    compare.add_argument("--json", action="store_true", help="print JSON instead of text")

    check = commands.add_parser("check", parents=[compare], help="judge one pasted ad")
    check.add_argument("text", nargs="*", help="the ad; read from --file or standard input if omitted")
    check.add_argument("--file", type=Path, help="text file holding the ad, title on the first line")
    check.add_argument("--price", type=int, help="asking price in DH (found in the text if omitted)")
    check.add_argument("--condition", choices=_CONDITIONS, help="the marketplace's condition field")
    check.add_argument("--seller", choices=[str(s) for s in SellerType], default=UNKNOWN)
    check.set_defaults(run=run_check)

    pages = commands.add_parser("pages", parents=[compare], help="judge every ad in saved pages")
    pages.add_argument("path", type=Path, help="a saved .html page or a folder of them")
    pages.add_argument("--details", action="store_true", help="print the full report for each ad")
    pages.set_defaults(run=run_pages)

    summary = commands.add_parser("summary", parents=[common], help="count kept and rejected ads")
    summary.add_argument("path", type=Path, nargs="?", default=DEFAULT_RAW_DIR)
    summary.set_defaults(run=run_summary)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    use_utf8()
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args))
    except BrokenPipeError:  # the output was cut short, as in "... | head"
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except (SourceError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
