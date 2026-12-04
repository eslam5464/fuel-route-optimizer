"""Normalize US place names so "St. Louis", "Saint Louis" and "ST LOUIS" share one key.

The fuel CSV and the US Census Gazetteer spell the same towns differently:
"Mc Calla" vs "McCalla", "De Forest" vs "DeForest", "Winston Salem" vs "Winston-Salem",
"Big Cabin town" (Census adds a legal suffix). `place_key` maps all of them to one
lowercase, space-free key so a plain dict lookup can match them.
"""

import re
import unicodedata

# Legal/statistical suffixes that the Census appends to place and county-subdivision names.
_SUFFIXES = (
    "consolidated government",
    "metropolitan government",
    "unified government",
    "charter township",
    "city and borough",
    "urban county",
    "municipality",
    "plantation",
    "township",
    "borough",
    "village",
    "city",
    "town",
    "cdp",
    "ccd",
)
_SUFFIX_RE = re.compile(r"\s+(?:" + "|".join(_SUFFIXES) + r")$")
# Same suffixes, matched on the original casing ("Abanda CDP"), for display names.
_DISPLAY_SUFFIX_RE = re.compile(_SUFFIX_RE.pattern, re.IGNORECASE)
_PARENS_RE = re.compile(r"\(.*?\)")
# Common abbreviations at the start of a word: "St. Louis" -> "saint louis".
_ABBREVIATIONS = (
    (re.compile(r"\bst\.?\s"), "saint "),
    (re.compile(r"\bste\.?\s"), "sainte "),
    (re.compile(r"\bft\.?\s"), "fort "),
    (re.compile(r"\bmt\.?\s"), "mount "),
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]")


def clean_name(name: str) -> str:
    """Normalize a place name to plain lowercase words.

    Strips accents, lowercases, drops text in parentheses, removes the legal
    suffixes the Census adds (repeatedly, since they can stack) and expands the
    abbreviations St./Ste./Ft./Mt.

    Args:
        name: Place name as written in the fuel file or the Census data,
            for example "St. Louis city" or "Cañon City".

    Returns:
        The cleaned name, for example "saint louis" or "canon city".
    """
    # "Cañon City" -> "canon city": drop accents so both spellings match.
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = _PARENS_RE.sub("", ascii_name.lower()).strip()
    previous = None
    while previous != text:  # suffixes can stack: "Nashville-Davidson metropolitan government"
        previous = text
        text = _SUFFIX_RE.sub("", text).strip()
    for pattern, replacement in _ABBREVIATIONS:
        text = pattern.sub(replacement, text + " ").strip()
    return text


def place_key(name: str) -> str:
    """Return the lookup key for a place name.

    Cleans the name with `clean_name`, then keeps only letters and digits, so
    "Mc Calla" and "McCalla city" give the same key.

    Args:
        name: Place name as written in the fuel file or the Census data.

    Returns:
        Lowercase key with no spaces or punctuation, for example "mccalla".
    """
    return _NON_ALNUM_RE.sub("", clean_name(name))


def display_name(name: str) -> str:
    """Return a Census place name as people write it.

    Drops text in parentheses and one trailing Census suffix, and keeps the
    original case and accents. Only one suffix is removed, so "Cañon City city"
    keeps the "City" that is part of its name.

    Args:
        name: Census place name, for example "St. Louis city" or "Abanda CDP".

    Returns:
        The name for display, for example "St. Louis" or "Abanda".
    """
    text = _PARENS_RE.sub("", name).strip()
    return _DISPLAY_SUFFIX_RE.sub("", text).strip()


def alias_keys(name: str) -> list[str]:
    """Return extra, lower-priority keys for a consolidated city name.

    The Census lists "Augusta-Richmond County" and "Nashville-Davidson" under the
    combined name; the truck stop data just says "Augusta" or "Nashville". The
    part before the hyphen becomes an alias key.

    Args:
        name: Census place name.

    Returns:
        A one-item list with the alias key when the cleaned name contains a
        hyphen, otherwise an empty list.
    """
    cleaned = clean_name(name)
    if "-" not in cleaned:
        return []
    first = _NON_ALNUM_RE.sub("", cleaned.split("-", 1)[0])
    return [first] if first else []
