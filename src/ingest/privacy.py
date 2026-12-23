"""Removes contact details that sellers type into free text."""

from __future__ import annotations

import re

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (
        re.compile(
            r"(?:https?://)?(?:www\.)?"
            r"(?:wa\.me|api\.whatsapp\.com|t\.me|(?:web\.|m\.)?facebook\.com|fb\.com|instagram\.com|tiktok\.com)"
            r"/\S+",
            re.IGNORECASE,
        ),
        "[link]",
    ),
    # Moroccan numbers: 06/07/05 or +212, in any grouping, Arabic digits included. They may be
    # glued to a word ("Tel0612..."), so only a digit just before rules a number out.
    (
        re.compile(
            r"(?<!\d)(?:(?:\+|00)?\s?212[\s.\-/_*()]*(?:\(0\))?[\s.\-/_*()]*|0[\s.\-/_*()]*)[5-8](?:[\s.\-/_*()]*\d){8}(?!\d)"
        ),
        "[phone]",
    ),
)


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def redact_contacts(text: str) -> str:
    text = text.translate(_ARABIC_DIGITS)
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text
