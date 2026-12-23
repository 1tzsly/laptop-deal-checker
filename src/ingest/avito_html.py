"""Reads saved Avito search pages through their embedded ``__NEXT_DATA__`` JSON.

A page describes each ad twice: ``ads.ads`` (what the page renders) and
``facetedSearchResponse.ads.details`` (what the API returned). The second carries
an exact timestamp, the first only "il y a 2 mois". The two are merged by ad id.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from src.ingest.privacy import redact_contacts
from src.ingest.source import AdSource, SourceError, SourceFormatError
from src.models import UNKNOWN, RawAd, SellerType

_SCRIPT = re.compile(r"<script\b[^>]*\bid=[\"']__NEXT_DATA__[\"'][^>]*>(.*?)</script>", re.DOTALL)
_BASE = ("props", "pageProps", "componentProps")
_ADS = (*_BASE, "ads", "ads")
_DETAILS = (*_BASE, "facetedSearchResponse", "ads", "details")
_SELLER_TYPES = {"STORE": SellerType.SHOP, "PRIVATE": SellerType.PRIVATE}


class AvitoNextDataHtmlSource(AdSource):
    """One saved page, or a folder of them."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def name(self) -> str:
        return f"avito-html:{self._path.name}"

    def files(self) -> list[Path]:
        if self._path.is_dir():
            files = sorted(p for p in self._path.iterdir() if p.suffix.lower() in (".html", ".htm"))
            if not files:
                raise SourceError(f"{self._path}: no saved .html pages in this folder")
            return files
        if not self._path.is_file():
            raise SourceError(f"{self._path}: file not found")
        return [self._path]

    def read(self) -> Iterator[RawAd]:
        for file in self.files():
            yield from parse_page(file.read_text(encoding="utf-8"), origin=file.name)


def parse_page(page: str, origin: str = "page") -> list[RawAd]:
    match = _SCRIPT.search(page)
    if match is None:
        raise SourceFormatError(
            f'{origin}: no <script id="__NEXT_DATA__"> found. Save the page as "HTML only" '
            "or complete page source; if it is a genuine Avito page, the site layout has changed."
        )
    try:
        data = json.loads(match.group(1))
    except json.JSONDecodeError as error:
        raise SourceFormatError(f"{origin}: __NEXT_DATA__ is not valid JSON ({error})") from error

    details = {
        _text(item, "adId", origin, f"details[{i}]"): item
        for i, item in enumerate(_walk(data, _DETAILS, origin))
    }
    ads: list[RawAd] = []
    seen: set[str] = set()
    for i, listed in enumerate(_walk(data, _ADS, origin)):
        ad = _from_listing(listed, origin, f"ads[{i}]")
        if ad.id in details:
            ad = _merge(ad, _from_detail(details[ad.id], origin, f"details:{i}"))
        seen.add(ad.id)
        ads.append(ad)
    for i, (ad_id, item) in enumerate(details.items()):
        if ad_id not in seen:
            ads.append(_from_detail(item, origin, f"details[{i}]"))
    return ads


def _walk(data: Any, path: tuple[str, ...], origin: str) -> list[dict[str, Any]]:
    """Follow ``path`` to a list, naming the exact step that is missing if any."""
    node = data
    for depth, key in enumerate(path):
        if not isinstance(node, dict) or key not in node:
            found = sorted(node)[:12] if isinstance(node, dict) else type(node).__name__
            raise SourceFormatError(
                f"{origin}: expected JSON path '{'.'.join(path)}' but '{key}' is missing under "
                f"'{'.'.join(path[:depth]) or '<root>'}' (found: {found}). Avito's page format has "
                "probably changed; update src/ingest/avito_html.py."
            )
        node = node[key]
    if not isinstance(node, list) or not all(isinstance(item, dict) for item in node):
        raise SourceFormatError(f"{origin}: '{'.'.join(path)}' is no longer a list of ads")
    return node


def _require(item: dict[str, Any], key: str, origin: str, where: str) -> Any:
    if key not in item:
        raise SourceFormatError(
            f"{origin}: {where} has no '{key}' field. Avito's page format has probably changed; "
            "update src/ingest/avito_html.py."
        )
    return item[key]


def _text(item: dict[str, Any], key: str, origin: str, where: str) -> str:
    return str(_require(item, key, origin, where) or "").strip()


def _from_listing(item: dict[str, Any], origin: str, where: str) -> RawAd:
    price = _require(item, "price", origin, where) or {}
    seller = item.get("seller") or {}
    return RawAd(
        id=_text(item, "id", origin, where),
        title=redact_contacts(_text(item, "subject", origin, where)),
        description=redact_contacts(_text(item, "description", origin, where)),
        price=_price(price.get("value")),
        city=str(item.get("location") or UNKNOWN),
        date=str(item.get("date") or UNKNOWN),
        condition=_condition(item, id_key="key", value_key="value"),
        seller_type=_SELLER_TYPES.get(str(seller.get("type")), SellerType.UNKNOWN),
    )


def _from_detail(item: dict[str, Any], origin: str, where: str) -> RawAd:
    price = _require(item, "price", origin, where) or {}
    city = (item.get("location") or {}).get("city") or {}
    return RawAd(
        id=_text(item, "adId", origin, where),
        title=redact_contacts(_text(item, "title", origin, where)),
        description=redact_contacts(_text(item, "description", origin, where)),
        price=_price(price.get("withoutCurrency")),
        city=str(city.get("name") or UNKNOWN),
        date=str(item.get("listTime") or UNKNOWN),
        condition=_condition(item, id_key="id", value_key="textValue"),
        seller_type=_SELLER_TYPES.get(str(item.get("sellerType")), SellerType.UNKNOWN),
    )


def _merge(listed: RawAd, detail: RawAd) -> RawAd:
    """Prefer the API record and fall back to the rendered one, field by field."""

    def pick(first: str, second: str) -> str:
        return first if first not in ("", UNKNOWN) else second

    return RawAd(
        id=listed.id,
        title=pick(detail.title, listed.title),
        description=pick(detail.description, listed.description),
        price=detail.price if detail.price is not None else listed.price,
        city=pick(detail.city, listed.city),
        date=pick(detail.date, listed.date),
        condition=pick(detail.condition, listed.condition),
        seller_type=detail.seller_type
        if detail.seller_type != SellerType.UNKNOWN
        else listed.seller_type,
    )


def _price(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return int(value)


def _condition(item: dict[str, Any], *, id_key: str, value_key: str) -> str:
    for param in (item.get("params") or {}).get("secondary") or []:
        if param.get(id_key) == "misc_condition":
            return str(param.get(value_key) or UNKNOWN)
    return UNKNOWN
