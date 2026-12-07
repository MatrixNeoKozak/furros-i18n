"""
furros-i18n — translation tooling for FurrOS.

The FurrOS installer and its companion apps ship in four languages
(Russian, English, Polish, Spanish).  Strings historically lived in a
hand-maintained Python table (``i18n.py``), which made it easy to forget
a language, to break a ``{0}`` placeholder or to ship an empty
translation.

This package provides the pieces that were previously done by hand:

* :mod:`furros_i18n.loader`     — read/write translation JSON files.
* :mod:`furros_i18n.validator`  — full validation of a translation tree.
* :mod:`furros_i18n.extractor`  — pull source strings out of Python files.
* :mod:`furros_i18n.placeholders` — ``{0}``/``{name}`` placeholder checks.
* :mod:`furros_i18n.merger`     — merge freshly extracted strings in.
* :mod:`furros_i18n.stats`      — coverage statistics per language.
* :mod:`furros_i18n.formats`    — convert legacy tuple tables to JSON.
* :mod:`furros_i18n.cli``       — the ``furros-i18n`` command line tool.

Quick start::

    from pathlib import Path
    from furros_i18n import load_translations, validate_translations

    ru = load_translations("ru", Path("locales"))
    problems = validate_translations(Path("locales"), ["ru", "en", "pl", "es"])
    if problems:
        raise SystemExit("translations are incomplete")

Everything here is intentionally dependency-free (standard library only)
so the tool can run in the FurrOS build environment without pulling in
extra packages.
"""

from .loader import (
    DEFAULT_LANGUAGES,
    LANG_ALIASES,
    available_languages,
    canonical_language,
    load_translations,
    save_translations,
)
from .validator import (
    Issue,
    Severity,
    ValidationReport,
    validate_translations,
)
from .extractor import ExtractedString, extract_strings
from .placeholders import PlaceholderMismatch, check_placeholders, placeholder_tokens
from .merger import MergeResult, merge_translations
from .stats import LanguageStats, TranslationStats, compute_stats
from .formats import convert_tuple_table, detect_format

__all__ = [
    # loader
    "DEFAULT_LANGUAGES",
    "LANG_ALIASES",
    "available_languages",
    "canonical_language",
    "load_translations",
    "save_translations",
    # validator
    "Issue",
    "Severity",
    "ValidationReport",
    "validate_translations",
    # extractor
    "ExtractedString",
    "extract_strings",
    # placeholders
    "PlaceholderMismatch",
    "check_placeholders",
    "placeholder_tokens",
    # merger
    "MergeResult",
    "merge_translations",
    # stats
    "LanguageStats",
    "TranslationStats",
    "compute_stats",
    # formats
    "convert_tuple_table",
    "detect_format",
    # package metadata
    "__version__",
]

__version__ = "1.0.1"
