"""
Converting between FurrOS's historical translation formats.

Before ``furros-i18n`` existed, FurrOS stored translations in two
hand-rolled shapes:

``src/installer/i18n.py`` — a big tuple table::

    _T = [
      ("Б", "B", "B", "B"),
      ("Привет! Я Лапа 🐾", "Hi! I'm Lapa 🐾", "Cześć! ...", "¡Hola! ..."),
    ]
    STRINGS = {ru: {en: ..., pl: ..., es: ...} for ...}

``src/downloader/furros_dl_i18n.py`` — an English-keyed dict of pairs::

    TR = {
      "Close": ("Zamknij", "Cerrar"),
    }

Both are perfectly readable to a human and perfectly useless to a
validator: you cannot ask "which keys are missing in Polish?" without
executing the module.

:func:`convert_tuple_table` and :func:`detect_format` bridge the old
world to the new one so a migration can be scripted instead of typed by
hand, and so the migrated JSON can be diffed against the original to
prove nothing was lost.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

#: Column order of the installer's tuple table.
INSTALLER_LANGUAGES: Tuple[str, ...] = ("ru", "en", "pl", "es")

#: The downloader stores (pl, es) next to an English key.
DOWNLOADER_LANGUAGES: Tuple[str, ...] = ("en", "pl", "es")


@dataclass(frozen=True)
class ConversionResult:
    """Outcome of a legacy-table conversion.

    Attributes
    ----------
    tables:
        ``{lang: {source_string: translated_string}}`` ready to be
        written with :func:`~furros_i18n.loader.save_translations`.
    rows:
        Number of source rows processed.
    skipped:
        Rows that were not usable (too short, non-constant), each with a
        reason string.
    """

    tables: Dict[str, Dict[str, str]]
    rows: int
    skipped: List[str]

    @property
    def ok(self) -> bool:
        return not self.skipped


def detect_format(path: Path) -> str:
    """Guess which historical format *path* uses.

    Returns
    -------
    str
        One of ``"tuple"``, ``"dict"``, ``"json"`` or ``"unknown"``.

    Examples
    --------
    >>> # doctest: +SKIP
    >>> detect_format(Path("src/installer/i18n.py"))
    'tuple'
    """
    path = Path(path)
    if path.suffix == ".json":
        return "json"

    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return "unknown"

    # Cheap structural probes — no need to fully parse.
    if "_T = [" in text or "_T=[" in text:
        return "tuple"
    if "TR = {" in text or "TR={" in text:
        return "dict"
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return "unknown"

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        value = node.value
        if isinstance(value, (ast.List, ast.Tuple)) and value.elts:
            first = value.elts[0]
            if isinstance(first, (ast.List, ast.Tuple)) and len(first.elts) >= 2:
                return "tuple"
        if isinstance(value, ast.Dict) and value.keys:
            first_key = value.keys[0]
            if isinstance(first_key, ast.Constant) and isinstance(first_key.value, str):
                first_val = value.values[0]
                if isinstance(first_val, (ast.List, ast.Tuple)):
                    return "dict"
    return "unknown"


def _stringify(node: ast.AST) -> Optional[str]:
    """Return a plain Python string for *node*, or None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        parts: List[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                return None
        return "".join(parts)
    return None


def convert_tuple_table(
    source: Path,
    *,
    languages: Sequence[str] = INSTALLER_LANGUAGES,
    table_name: str = "_T",
) -> ConversionResult:
    """Convert a legacy tuple table into per-language dictionaries.

    Parameters
    ----------
    source:
        Path to the Python file containing the table.
    languages:
        Column order; defaults to the installer's ``(ru, en, pl, es)``.
    table_name:
        Name of the assigned list to look for.

    Returns
    -------
    ConversionResult
        ``tables[lang][source_string] = translated_string``.  The source
        string (first column) is used as the key for *every* language —
        that is exactly the layout :func:`~furros_i18n.loader.save_translations`
        writes.

    Notes
    -----
    Rows whose first element is not a constant string are reported in
    ``skipped`` rather than silently dropped, so a migration cannot
    quietly lose a translation.
    """
    path = Path(source)
    skipped: List[str] = []
    tables: Dict[str, Dict[str, str]] = {lang: {} for lang in languages}
    rows = 0

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        return ConversionResult(tables=tables, rows=0, skipped=[f"{path}: {exc}"])

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if table_name not in targets:
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            continue

        for index, elt in enumerate(node.value.elts, start=1):
            if not isinstance(elt, (ast.List, ast.Tuple)):
                skipped.append(f"row {index}: not a tuple")
                continue
            rows += 1
            values = [_stringify(e) for e in elt.elts]
            if not values or values[0] is None:
                skipped.append(f"row {index}: first column is not a constant string")
                continue

            key = values[0]
            for col, lang in enumerate(languages):
                if col >= len(values):
                    skipped.append(f"row {index}: missing column for {lang}")
                    continue
                value = values[col]
                if value is None:
                    skipped.append(f"row {index}: column {col} ({lang}) is not a constant")
                    continue
                # The reference column maps to itself (ru -> ru).
                tables[lang][key] = value

    return ConversionResult(tables=tables, rows=rows, skipped=skipped)


def convert_dict_table(
    source: Path,
    *,
    languages: Sequence[str] = DOWNLOADER_LANGUAGES,
    table_name: str = "TR",
) -> ConversionResult:
    """Convert the downloader's ``TR = {en: (pl, es)}`` dict to JSON tables.

    Same idea as :func:`convert_tuple_table` but for the shape used by
    ``src/downloader/furros_dl_i18n.py``, where the key is English and
    the value is a tuple of the remaining languages.
    """
    path = Path(source)
    skipped: List[str] = []
    tables: Dict[str, Dict[str, str]] = {lang: {} for lang in languages}
    rows = 0

    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        return ConversionResult(tables=tables, rows=0, skipped=[f"{path}: {exc}"])

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        if table_name not in targets or not isinstance(node.value, ast.Dict):
            continue

        for pair in zip(node.value.keys, node.value.values):
            key_node, val_node = pair
            rows += 1
            key = _stringify(key_node) if key_node is not None else None
            if key is None:
                skipped.append(f"row {rows}: key is not a constant string")
                continue

            # First language column is the key itself (en -> en).
            if languages and languages[0] == "en":
                tables["en"][key] = key

            if not isinstance(val_node, (ast.List, ast.Tuple)):
                skipped.append(f"row {rows}: value is not a tuple")
                continue

            for col, value_node in enumerate(val_node.elts):
                col_index = col + 1  # +1 because column 0 is the key itself
                if col_index >= len(languages):
                    skipped.append(f"row {rows}: extra column {col_index}")
                    continue
                lang = languages[col_index]
                value = _stringify(value_node)
                if value is None:
                    skipped.append(f"row {rows}: column {col_index} ({lang}) is not constant")
                    continue
                tables[lang][key] = value

    return ConversionResult(tables=tables, rows=rows, skipped=skipped)


def write_tables(
    tables: Mapping[str, Mapping[str, str]],
    base_path: Path,
    *,
    languages: Optional[Sequence[str]] = None,
) -> List[Path]:
    """Write converted tables to *base_path* using the JSON loader.

    Thin wrapper around :func:`~furros_i18n.loader.save_translations`
    so a migration script needs exactly one import.
    """
    from .loader import save_translations

    written: List[Path] = []
    for lang in (languages or sorted(tables)):
        if lang not in tables:
            continue
        written.append(save_translations(lang, Path(base_path), dict(tables[lang])))
    return written
