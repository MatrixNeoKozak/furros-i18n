"""
Placeholder checking for format strings.

FurrOS strings are formatted with ``str.format``::

    "{0}: слишком мало, нужно хотя бы 2 ГБ".format(disk_name)
    "{n} снимков\nпоследний {t}".format(n=3, t="вчера")

A translation that drops or invents a placeholder raises
``IndexError``/``KeyError`` at runtime — usually in the middle of an
installation.  This module compares the placeholders of the source and
the translation and reports every difference.

Recognised forms
----------------
* auto-numbered:  ``{0}``, ``{1}``, ...
* named:         ``{name}``, ``{disk!r}``, ``{size:>8}``
* escaped braces: ``{{`` and ``}}`` are literal and ignored.

Both sides must contain the **same set** of placeholders.  Order is not
checked (a translation may legitimately reorder words) but the *types*
are: turning ``{0}`` into ``{0:d}`` would still break if the value is a
string, so the conversion spec is compared when present.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Set

# Matches a single ``{...}`` placeholder, skipping escaped ``{{``/``}}``.
# The body is captured so we can inspect name and conversion.
_PLACEHOLDER_RE = re.compile(
    r"""
    (?<!\{)               # not preceded by an opening brace (that would be {{)
    \{                    # opening brace
    ([^{}]*)              # body: name, index, format spec
    \}                    # closing brace
    (?!\})                # not followed by a closing brace (that would be }})
    """,
    re.VERBOSE,
)

# A body like ``0!r:>8`` splits into name, conversion and spec.
_BODY_RE = re.compile(
    r"""
    (?P<name>[^!:{]*)      # field name (may be empty for auto-numbering)
    (?:!(?P<conv>[^:]*))?  # optional !conversion
    (?::(?P<spec>.*))?     # optional :format spec
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class PlaceholderMismatch:
    """Difference between the source and a translation.

    Attributes
    ----------
    source:
        The source (key) string.
    translation:
        The translated string being checked.
    missing:
        Placeholders present in *source* but absent in the translation.
    unexpected:
        Placeholders present in the translation but not in *source*.
    spec_differences:
        Placeholders whose format spec differs (``{0}`` vs ``{0:d}``).
    """

    source: str
    translation: str
    missing: Set[str]
    unexpected: Set[str]
    spec_differences: List[str]

    @property
    def has_problem(self) -> bool:
        return bool(self.missing or self.unexpected or self.spec_differences)

    def describe(self) -> str:
        """One-line human-readable description of the mismatch."""
        parts: List[str] = []
        if self.missing:
            parts.append("missing " + ", ".join(sorted(self.missing)))
        if self.unexpected:
            parts.append("unexpected " + ", ".join(sorted(self.unexpected)))
        if self.spec_differences:
            parts.append("format spec differs for " + ", ".join(sorted(self.spec_differences)))
        detail = "; ".join(parts) if parts else "placeholder mismatch"
        return f"{detail} (source: {self.source!r}, translation: {self.translation!r})"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.describe()


def placeholder_tokens(text: str) -> dict:
    """Extract placeholder information from *text*.

    Returns a dict ``{placeholder_name: conversion_or_spec}`` where the
    value is ``""`` for a plain ``{0}`` and something like ``d`` or
    ``>8`` when a conversion/format spec is present.

    >>> placeholder_tokens("{0} из {1}")
    {'0': '', '1': ''}
    >>> sorted(placeholder_tokens("{name!r:>10}"))
    ['name']
    """
    result = {}
    for match in _PLACEHOLDER_RE.finditer(text):
        body = match.group(1)
        parsed = _BODY_RE.match(body)
        if not parsed:
            continue
        name = parsed.group("name")
        if name == "":
            # Auto-numbered field: derive the index from the position of
            # this placeholder among all auto-numbered ones.
            name = str(sum(1 for _ in _auto_indices_before(text, match.start())))
        conv = parsed.group("conv") or ""
        spec = parsed.group("spec") or ""
        result[name] = conv + spec
    return result


def _auto_indices_before(text: str, offset: int):
    """Yield auto-numbered placeholders occurring before *offset*."""
    for match in _PLACEHOLDER_RE.finditer(text[:offset]):
        body = match.group(1)
        parsed = _BODY_RE.match(body)
        if parsed and parsed.group("name") == "":
            yield match


def check_placeholders(source: str, translation: str) -> List[PlaceholderMismatch]:
    """Compare the placeholders of *source* and *translation*.

    Returns a list with at most one :class:`PlaceholderMismatch`; the
    list is empty when everything matches.  A list (rather than an
    optional value) keeps the API uniform for future checks.

    >>> check_placeholders("{0} шт.", "{0} шт.")
    []
    >>> len(check_placeholders("{0} шт.", "шт."))
    1
    """
    src = placeholder_tokens(source)
    dst = placeholder_tokens(translation)

    missing = set(src) - set(dst)
    unexpected = set(dst) - set(src)
    spec_differences = [
        name for name in set(src) & set(dst) if src[name] != dst[name]
    ]

    if not (missing or unexpected or spec_differences):
        return []

    return [
        PlaceholderMismatch(
            source=source,
            translation=translation,
            missing=missing,
            unexpected=unexpected,
            spec_differences=spec_differences,
        )
    ]
