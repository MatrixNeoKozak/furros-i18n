"""
Extracting source strings from Python code.

The FurrOS codebase marks user-visible text with a handful of helper
calls — ``tr("...")``, ``T("...")``, ``_("...")`` and the raw entries of
the legacy ``i18n.py`` table.  This module walks Python files and pulls
every string literal passed to one of those markers, so a translator
(or CI) can tell exactly which strings need a translation.

What is recognised
------------------
1. **Marker calls** — ``tr("Hello")``, ``T("Hello", 1)``,
   ``_( 'Hello' )``, ``i18n("Hello")``, ``gettext("Hello")``,
   ``ngettext("one", "many", n)`` (both plural forms).
2. **Legacy tuple table** — the ``_T = [ ("ru", "en", "pl", "es"), ... ]``
   shape used by ``src/installer/i18n.py``.  Each tuple contributes its
   first element as the source string.
3. **Keyword arguments** — ``label="Install"`` when *label* is one of
   the UI-ish keywords (``text``, ``label``, ``title``, ``tooltip``,
   ``message``, ``comment``, ``placeholder``).  Off by default; enable
   with ``include_keywords=True``.

Everything else — imports, log messages, exception text — is ignored on
purpose: translating debug output is never worth the noise.

Only *constant* literals are collected.  A call like ``tr(some_var)`` is
recorded as a :class:`ExtractedString` with ``value=None`` and
``dynamic=True`` so the report can flag it for manual review instead of
pretending it was found.
"""

from __future__ import annotations

import ast
import io
import tokenize
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Set, Tuple

# Calls whose first (or first two) positional argument is user-visible.
DEFAULT_MARKERS: Set[str] = {
    "tr",
    "T",
    "_",
    "i18n",
    "gettext",
    "ngettext",
    "pgettext",
    "sgettext",
}

# Plural forms take two strings before the count.
PLURAL_MARKERS: Set[str] = {"ngettext", "pgettext"}

# Keyword names that usually carry user-visible text.
DEFAULT_KEYWORDS: Set[str] = {
    "text",
    "label",
    "title",
    "tooltip",
    "message",
    "comment",
    "placeholder",
    "heading",
    "description",
    "subtitle",
}

# Files that never contain UI strings.
SKIP_NAMES = {"setup.py", "conftest.py"}


@dataclass(frozen=True)
class ExtractedString:
    """One string found in the source.

    Attributes
    ----------
    value:
        The literal text, or ``None`` when the argument was not a
        constant (``tr(some_variable)``).
    path:
        File the string came from.
    lineno:
        1-based line number.
    context:
        How it was found: ``"call"``, ``"tuple"`` or ``"keyword"``.
    marker:
        Name of the marker function (``"tr"``, ``"_"``, ...), if any.
    dynamic:
        True when the argument was not a compile-time constant.
    """

    value: Optional[str]
    path: Path
    lineno: int
    context: str
    marker: Optional[str] = None
    dynamic: bool = False

    def location(self) -> str:
        """``path:lineno`` — the form editors and CI understand."""
        return f"{self.path}:{self.lineno}"


@dataclass
class ExtractionResult:
    """Everything :func:`extract_strings` found in one run."""

    strings: List[ExtractedString] = field(default_factory=list)
    files_scanned: int = 0
    errors: List[str] = field(default_factory=list)

    def constants(self) -> List[str]:
        """Distinct literal values, in first-seen order."""
        seen: Set[str] = set()
        out: List[str] = []
        for item in self.strings:
            if item.value is None or item.dynamic:
                continue
            if item.value in seen:
                continue
            seen.add(item.value)
            out.append(item.value)
        return out

    def dynamic_calls(self) -> List[ExtractedString]:
        """Calls whose argument was not a literal — worth reviewing."""
        return [s for s in self.strings if s.dynamic]

    def by_file(self) -> Dict[Path, List[ExtractedString]]:
        grouped: Dict[Path, List[ExtractedString]] = {}
        for item in self.strings:
            grouped.setdefault(item.path, []).append(item)
        return grouped


def _iter_python_files(root: Path) -> Iterator[Path]:
    """Yield ``*.py`` files under *root*, skipping caches and venvs."""
    root = Path(root)
    skip_dirs = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".tox", "build", "dist"}
    if root.is_file() and root.suffix == ".py":
        yield root
        return
    for path in sorted(root.rglob("*.py")):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.name in SKIP_NAMES:
            continue
        yield path


def _literal(node: ast.AST) -> Optional[str]:
    """Return the constant value of *node*, or None if it is not one."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    # Python 3.8 compatibility: ast.Str was removed in 3.12.
    if hasattr(ast, "Str") and isinstance(node, getattr(ast, "Str")):  # pragma: no cover
        return node.s  # type: ignore[attr-defined]
    if isinstance(node, ast.JoinedStr):
        # f-strings: only fully-constant f-strings are usable.
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            else:
                return None
        return "".join(parts)
    return None


class _Visitor(ast.NodeVisitor):
    """AST visitor collecting marker calls, keyword args and tuple tables."""

    def __init__(
        self,
        path: Path,
        markers: Set[str],
        keywords: Set[str],
        include_keywords: bool,
    ) -> None:
        self.path = path
        self.markers = markers
        self.keywords = keywords
        self.include_keywords = include_keywords
        self.found: List[ExtractedString] = []
        # Names bound to ``i18n.T`` / ``from i18n import STRINGS as S``.
        self._alias_markers: Set[str] = set(markers)

    # -- calls -----------------------------------------------------------
    def visit_Call(self, node: ast.Call) -> None:
        name = self._call_name(node)
        if name in self._alias_markers:
            if name in PLURAL_MARKERS:
                # ngettext(single, plural, count) — both strings matter.
                for arg in node.args[:2]:
                    self._record_call(arg, name)
            else:
                for arg in node.args[:1]:
                    self._record_call(arg, name)
            for kw in node.keywords:
                if kw.arg in self.keywords:
                    self._record_keyword(kw, name)
        elif self.include_keywords:
            for kw in node.keywords:
                if kw.arg in self.keywords:
                    self._record_keyword(kw, name)
        self.generic_visit(node)

    def _call_name(self, node: ast.Call) -> Optional[str]:
        func = node.func
        if isinstance(func, ast.Name):
            return func.id
        if isinstance(func, ast.Attribute):
            # tr(...) / i18n.tr(...) / gettext.gettext(...)
            return func.attr
        return None

    def _record_call(self, arg: ast.AST, marker: str) -> None:
        value = _literal(arg)
        self.found.append(
            ExtractedString(
                value=value,
                path=self.path,
                lineno=getattr(arg, "lineno", 0),
                context="call",
                marker=marker,
                dynamic=value is None,
            )
        )

    def _record_keyword(self, kw: ast.keyword, marker: Optional[str]) -> None:
        value = _literal(kw.value)
        self.found.append(
            ExtractedString(
                value=value,
                path=self.path,
                lineno=getattr(kw.value, "lineno", 0),
                context="keyword",
                marker=marker or kw.arg,
                dynamic=value is None,
            )
        )

    # -- legacy tuple table ----------------------------------------------
    def visit_Assign(self, node: ast.Assign) -> None:
        # ``_T = [ (ru, en, pl, es), ... ]`` — the old i18n.py format.
        if isinstance(node.value, (ast.List, ast.Tuple)):
            tuples = [
                elt
                for elt in node.value.elts
                if isinstance(elt, (ast.Tuple, ast.List)) and len(elt.elts) >= 2
            ]
            if tuples:
                for tup in tuples:
                    # The first element is the source (Russian) string.
                    value = _literal(tup.elts[0])
                    self.found.append(
                        ExtractedString(
                            value=value,
                            path=self.path,
                            lineno=getattr(tup, "lineno", 0),
                            context="tuple",
                            marker=None,
                            dynamic=value is None,
                        )
                    )
        self.generic_visit(node)


def extract_strings(
    source: Path,
    *,
    markers: Optional[Iterable[str]] = None,
    keywords: Optional[Iterable[str]] = None,
    include_keywords: bool = False,
) -> ExtractionResult:
    """Scan *source* (a file or a directory) for translatable strings.

    Parameters
    ----------
    source:
        Python file or directory to scan.
    markers:
        Marker function names; defaults to :data:`DEFAULT_MARKERS`.
    keywords:
        Keyword argument names; defaults to :data:`DEFAULT_KEYWORDS`.
    include_keywords:
        Also collect ``text="..."`` style keyword arguments.

    Returns
    -------
    ExtractionResult
        With :attr:`ExtractionResult.strings` in source order and
        :attr:`ExtractionResult.errors` listing files that failed to
        parse (a syntax error in one file must not abort the scan).

    Examples
    --------
    >>> from pathlib import Path
    >>> # doctest: +SKIP
    >>> result = extract_strings(Path("src/installer"))
    >>> "Привет" in result.constants()
    True
    """
    markers_set = set(markers) if markers is not None else set(DEFAULT_MARKERS)
    keywords_set = set(keywords) if keywords is not None else set(DEFAULT_KEYWORDS)

    result = ExtractionResult()
    for path in _iter_python_files(source):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            result.errors.append(f"{path}: {exc}")
            continue

        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError as exc:
            result.errors.append(f"{path}:{exc.lineno}: {exc.msg}")
            continue

        visitor = _Visitor(path, markers_set, keywords_set, include_keywords)
        visitor.visit(tree)
        result.strings.extend(visitor.found)
        result.files_scanned += 1

    result.strings.sort(key=lambda s: (str(s.path), s.lineno))
    return result


def extract_from_string(code: str, path: Path = Path("<string>")) -> List[ExtractedString]:
    """Convenience wrapper: scan an in-memory source string.

    Useful in tests and for callers that already hold the source (for
    example a file being edited in memory).
    """
    try:
        tree = ast.parse(code, filename=str(path))
    except SyntaxError:
        return []
    visitor = _Visitor(path, set(DEFAULT_MARKERS), set(DEFAULT_KEYWORDS), False)
    visitor.visit(tree)
    return sorted(visitor.found, key=lambda s: s.lineno)
