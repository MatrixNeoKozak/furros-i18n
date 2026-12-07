"""
Loading and saving translation files.

Layout
------
A *translation tree* is a directory that contains one JSON file per
language, named ``<lang>.json``::

    locales/
      ru.json   {"Привет": "Hello", ...}
      en.json   {"Привет": "Hello", ...}
      pl.json   ...
      es.json   ...

The key is always the **source string** (Russian in FurrOS, English in
the downloader) and the value is the translated text for that language.
Keeping the source string as the key means a missing translation is
obvious (the key simply is not there) and adding a language never
requires touching existing files.

Language codes
--------------
FurrOS uses two-letter codes (``ru``, ``en``, ``pl``, ``es``) but the
system locale names are longer (``ru_RU.UTF-8``).  :data:`LANG_ALIASES`
maps the common spellings onto the canonical short code so callers can
pass whatever they have.

File format
-----------
The JSON files are written with ``ensure_ascii=False`` (Cyrillic stays
readable in diffs), two-space indentation (reviewable pull requests) and
a trailing newline (POSIX friendliness).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional

# The four languages FurrOS ships today.  Order matters: it is the order
# used for reports and for the default ``--languages`` CLI argument.
DEFAULT_LANGUAGES: List[str] = ["ru", "en", "pl", "es"]

# Accept any reasonable spelling of a language and map it to the short
# code used in file names.  Keys are lower-cased before lookup.
LANG_ALIASES: Dict[str, str] = {
    "ru": "ru",
    "ru-ru": "ru",
    "ru_ru": "ru",
    "rus": "ru",
    "russian": "ru",
    "uk": "ru",  # Ukrainian users read the Russian strings; see furrboot i18n.rs
    "be": "ru",
    "kk": "ru",
    "en": "en",
    "en-us": "en",
    "en_gb": "en",
    "eng": "en",
    "english": "en",
    "pl": "pl",
    "pl-pl": "pl",
    "pol": "pl",
    "polish": "pl",
    "polski": "pl",
    "es": "es",
    "es-es": "es",
    "spa": "es",
    "spanish": "es",
    "español": "es",
    "espanol": "es",
}

# Files that are not translation catalogs even though they end in .json.
_IGNORED_FILES = frozenset({"package.json", "tsconfig.json", "metadata.json"})


class TranslationFileError(OSError):
    """Raised when a translation file exists but cannot be used."""


def canonical_language(lang: str) -> str:
    """Return the canonical short code for *lang*.

    Unknown codes are returned unchanged (lower-cased) so that new
    languages can be introduced without editing this module first.

    >>> canonical_language("ru_RU.UTF-8")
    'ru'
    >>> canonical_language("PL")
    'pl'
    """
    lowered = lang.strip().lower()
    # Tolerate locale-style input such as "ru_RU.UTF-8".
    lowered = lowered.split(".")[0]
    return LANG_ALIASES.get(lowered, lowered.split("_")[0])


def available_languages(base_path: Path) -> List[str]:
    """List the languages present in *base_path*.

    Only regular ``<name>.json`` files that are not in
    :data:`_IGNORED_FILES` are considered.  The result is sorted so that
    successive runs produce identical output (important for CI diffs).

    >>> # doctest: +SKIP
    >>> available_languages(Path("locales"))
    ['en', 'es', 'pl', 'ru']
    """
    base_path = Path(base_path)
    if not base_path.is_dir():
        return []
    langs: List[str] = []
    for entry in sorted(base_path.iterdir()):
        if not entry.is_file():
            continue
        if entry.suffix.lower() != ".json":
            continue
        if entry.name.lower() in _IGNORED_FILES:
            continue
        langs.append(entry.stem.lower())
    return langs


def _translation_path(base_path: Path, lang: str) -> Path:
    return Path(base_path) / f"{canonical_language(lang)}.json"


def load_translations(lang: str, base_path: Path) -> Dict[str, str]:
    """Load the translation table for *lang* from *base_path*.

    A missing file is not an error: an empty dictionary is returned.
    That keeps callers simple — "no Polish yet" behaves exactly like
    "Polish with zero strings" until validation is run.

    Malformed JSON *is* an error (:class:`TranslationFileError`) because
    silently ignoring a broken file would hide real mistakes.

    Parameters
    ----------
    lang:
        Language code, locale name or alias (see :data:`LANG_ALIASES`).
    base_path:
        Directory holding the ``<lang>.json`` files.

    Returns
    -------
    dict
        Mapping of source string -> translated string.

    Raises
    ------
    TranslationFileError
        If the file exists but is not valid JSON, or is not an object.
    """
    path = _translation_path(base_path, lang)
    if not path.is_file():
        return {}

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise TranslationFileError(f"{path}: invalid JSON: {exc}") from exc
    except OSError as exc:  # unreadable file, permission problem, ...
        raise TranslationFileError(f"{path}: cannot read: {exc}") from exc

    if not isinstance(data, dict):
        raise TranslationFileError(
            f"{path}: expected a JSON object, got {type(data).__name__}"
        )

    # Coerce everything to plain str so downstream formatting never hits
    # an int or a nested object by accident.
    return {str(k): "" if v is None else str(v) for k, v in data.items()}


def save_translations(
    lang: str,
    base_path: Path,
    translations: Mapping[str, str],
    *,
    sort_keys: bool = True,
) -> Path:
    """Write *translations* to ``<base_path>/<lang>.json``.

    The file is written atomically (temp file + ``os.replace``) so an
    interrupted run can never leave a half-written catalog behind —
    important because the build scripts run with ``set -euo pipefail``
    and a truncated JSON would break the next step.

    Parameters
    ----------
    lang:
        Language code (canonicalised before use).
    base_path:
        Destination directory; created if missing.
    translations:
        Mapping of source string -> translated string.
    sort_keys:
        Sort keys alphabetically.  Sorted output keeps diffs small when
        strings are appended; disable it to preserve insertion order.

    Returns
    -------
    Path
        The path that was written.
    """
    base_path = Path(base_path)
    base_path.mkdir(parents=True, exist_ok=True)
    path = _translation_path(base_path, lang)

    payload = {str(k): "" if v is None else str(v) for k, v in translations.items()}
    if sort_keys:
        payload = dict(sorted(payload.items()))

    # Serialise first: if this raises, nothing has touched the target.
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False)
    if not text.endswith("\n"):
        text += "\n"

    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)
    return path


def missing_keys(
    base_path: Path,
    languages: Optional[Iterable[str]] = None,
    *,
    reference: Optional[str] = None,
) -> Dict[str, List[str]]:
    """Return, per language, the keys it is missing.

    By default the union of all keys is the reference set (so a language
    is "missing" anything some other language has).  Pass *reference* to
    compare every language against one specific file instead — useful
    when Russian is the source language and the others must match it.

    Parameters
    ----------
    base_path:
        Translation tree.
    languages:
        Languages to inspect; defaults to every file found.
    reference:
        Language code used as the source of truth.

    Returns
    -------
    dict
        ``{lang: [missing source strings...]}`` — only languages with
        gaps appear in the result.
    """
    langs = [canonical_language(l) for l in (languages or available_languages(base_path))]
    if not langs:
        return {}

    tables = {lang: load_translations(lang, base_path) for lang in langs}

    if reference is not None:
        ref = canonical_language(reference)
        if ref not in tables:
            tables[ref] = load_translations(ref, base_path)
        reference_keys = set(tables[ref])
        targets = [l for l in langs if l != ref]
    else:
        reference_keys = set().union(*(set(t) for t in tables.values()))
        targets = langs

    return {
        lang: sorted(reference_keys - set(tables[lang]))
        for lang in targets
        if reference_keys - set(tables[lang])
    }
