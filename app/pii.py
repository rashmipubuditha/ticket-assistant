"""Mask personal data before any text leaves this computer."""

import re

# Order matters: longer or more specific patterns run first.
PATTERNS = [
    ("[EMAIL]", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("[CARD]", re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")),
    # Sri Lankan national ID: 9 digits and V or X, or 12 digits.
    ("[NATIONAL_ID]", re.compile(r"(?<!\d)(?:\d{9}[VvXx]\b|(?:19|20)\d{10}(?!\d))")),
    ("[PHONE]", re.compile(r"(?<!\d)(?:\+\d{1,3}[ -]?)?\(?\d{2,4}\)?(?:[ -]?\d{2,4}){2,3}(?!\d)")),
]


def mask_pii(text, customer_name=""):
    """Replace personal data with labels.

    Regular expressions cannot find every name or address, so the known
    customer name is masked as well.
    """
    for label, pattern in PATTERNS:
        text = pattern.sub(label, text)
    parts = [part for part in customer_name.split() if len(part) > 1]
    if parts:
        name = "|".join(re.escape(part) for part in sorted(parts, key=len, reverse=True))
        text = re.sub(rf"\b(?:{name})\b(?:\s+(?:{name})\b)*", "[NAME]", text, flags=re.IGNORECASE)
    return text
