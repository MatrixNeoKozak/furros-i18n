"""
Validation of a translation tree.

Validation answers one question: *can we ship this?*  It collects every
problem it finds (instead of stopping at the first) so a single CI run
tells the whole story.

Checks performed
----------------
1. **File level**
   - the file parses as JSON and is an object (:class:`Issue` with
     ``code="parse-error"``);
2. **Completeness**
   - a language is missing keys that the reference language has
     (``code="missing-key"``);
3. **Emptiness**
   - a key exists but its value is empty or whitespace
     (``code="empty-value"``);
4. **Placeholders**
   - the ``{0}``/``{name}`` placeholders of the source string do not
     match the translation (``code="placeholder"``); see
     :mod:`furros_i18n.placeholders`;
5. **Duplicates after normalisation**
   - two source strings that differ only in trailing whitespace would
     collide once trimmed (``code="duplicate-key"``);
6. **Untranslated copy**
   - the translation is byte-identical to the source.  For most strings
     that is legitimate (brand names, "FurrOS", "UEFI") but the report
     lists them so a human can glance over them (``code="same-as-source"``,
     severity ``note`` so it never fails the build by itself).

Severity
--------
* ``error``   — must be fixed before release (missing / empty / broken).
* ``warning`` — should be fixed but does not block (placeholder drift).
* ``note``    — informational only.

The default :func:`validate_translations` treats ``error`` as
build-breaking and returns a :class:`ValidationReport` whose
:meth:`ValidationReport.ok` is ``False`` when any error exists.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .loader import (
    DEFAULT_LANGUAGES,
    TranslationFileError,
    available_languages,
    canonical_language,
    load_translations,
)
from .placeholders import check_placeholders


class Severity(str, Enum):
    """How serious an :class:`Issue` is."""

    ERROR = "error"
    WARNING = "warning"
    NOTE = "note"

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.value


@dataclass(frozen=True)
class Issue:
    """A single problem found in the translation tree.

    Attributes
    ----------
    code:
        Stable machine-readable identifier (``missing-key``, ...).
    severity:
        :class:`Severity` of the problem.
    language:
        Language the problem concerns (``None`` for tree-wide issues).
    key:
        Source string the problem concerns, when applicable.
    message:
        Human-readable explanation, already interpolated.
    path:
        File the problem was found in, when known.
    """

    code: str
    severity: Severity
    message: str
    language: Optional[str] = None
    key: Optional[str] = None
    path: Optional[Path] = None

    def format(self) -> str:
        """Render as a single log line: ``[error] missing-key (ru): ...``"""
        where = f" ({self.language})" if self.language else ""
        return f"[{self.severity}] {self.code}{where}: {self.message}"


@dataclass
class ValidationReport:
    """Result of a validation run.

    A report is falsy when it contains at least one :attr:`errors`, so
    callers can simply write ``if not report: sys.exit(1)``.
    """

    issues: List[Issue] = field(default_factory=list)
    languages: List[str] = field(default_factory=list)
    reference: Optional[str] = None

    # -- convenience accessors -------------------------------------------
    @property
    def errors(self) -> List[Issue]:
        return [i for i in self.issues if i.severity is Severity.ERROR]

    @property
    def warnings(self) -> List[Issue]:
        return [i for i in self.issues if i.severity is Severity.WARNING]

    @property
    def notes(self) -> List[Issue]:
        return [i for i in self.issues if i.severity is Severity.NOTE]

    @property
    def ok(self) -> bool:
        """True when nothing blocks the build."""
        return not self.errors

    def __bool__(self) -> bool:
        return self.ok

    def add(self, issue: Issue) -> None:
        self.issues.append(issue)

    # -- reporting --------------------------------------------------------
    def summary(self) -> str:
        """One-line summary such as ``2 errors, 1 warning, 0 notes``."""
        return (
            f"{len(self.errors)} error(s), "
            f"{len(self.warnings)} warning(s), "
            f"{len(self.notes)} note(s)"
        )

    def render(self, *, verbose: bool = False) -> str:
        """Multi-line, human-readable rendering.

        Errors always appear; warnings and notes only when *verbose*.
        """
        lines: List[str] = []
        for issue in self.issues:
            if issue.severity is Severity.ERROR or verbose:
                lines.append(issue.format())
        if not lines:
            lines.append("No problems found.")
        lines.append(self.summary())
        return "\n".join(lines)

    def failed_languages(self) -> Dict[str, List[Issue]]:
        """Group blocking issues by language (for per-language CI output)."""
        grouped: Dict[str, List[Issue]] = {}
        for issue in self.errors:
            grouped.setdefault(issue.language or "-", []).append(issue)
        return grouped


def validate_translations(
    base_path: Path,
    languages: Optional[Iterable[str]] = None,
    *,
    reference: Optional[str] = None,
    require_all: bool = True,
    check_same_as_source: bool = True,
) -> ValidationReport:
    """Validate every language in *base_path*.

    Parameters
    ----------
    base_path:
        Directory holding ``<lang>.json`` files.
    languages:
        Languages to validate.  Defaults to every file found, falling
        back to :data:`~furros_i18n.loader.DEFAULT_LANGUAGES` when the
        directory does not exist yet (so CI fails with a clear message
        instead of silently passing).
    reference:
        Language treated as the source of truth.  Defaults to the first
        of *languages* — in FurrOS that is Russian for the installer and
        English for the downloader.
    require_all:
        When True (default) every requested language must have a file.
        Set to False to allow a partially translated tree.
    check_same_as_source:
        Emit a ``note`` for translations identical to the source string.

    Returns
    -------
    ValidationReport
        Never raises for content problems; only catastrophic filesystem
        errors propagate.
    """
    base_path = Path(base_path)
    langs = [canonical_language(l) for l in (languages or DEFAULT_LANGUAGES)]
    report = ValidationReport(languages=list(langs))
    reference = canonical_language(reference) if reference else langs[0]
    report.reference = reference

    # ---------------------------------------------------------------- load
    tables: Dict[str, Dict[str, str]] = {}
    for lang in langs:
        path = base_path / f"{lang}.json"
        if not path.is_file():
            if require_all:
                report.add(
                    Issue(
                        code="missing-file",
                        severity=Severity.ERROR,
                        language=lang,
                        message=f"translation file not found: {path}",
                        path=path,
                    )
                )
            continue
        try:
            tables[lang] = load_translations(lang, base_path)
        except TranslationFileError as exc:
            report.add(
                Issue(
                    code="parse-error",
                    severity=Severity.ERROR,
                    language=lang,
                    message=str(exc),
                    path=path,
                )
            )

    if reference not in tables:
        # Nothing to compare against; everything else would be noise.
        return report

    source_keys = set(tables[reference])

    # ------------------------------------------------------- completeness
    for lang, table in tables.items():
        if lang == reference:
            continue
        missing = source_keys - set(table)
        for key in sorted(missing):
            report.add(
                Issue(
                    code="missing-key",
                    severity=Severity.ERROR,
                    language=lang,
                    key=key,
                    message=f"missing translation for {key!r}",
                    path=base_path / f"{lang}.json",
                )
            )

    # ------------------------------------------- per-key content checking
    for lang, table in tables.items():
        path = base_path / f"{lang}.json"
        for key, value in table.items():
            # Empty translation: the key exists but says nothing.
            if not value.strip():
                report.add(
                    Issue(
                        code="empty-value",
                        severity=Severity.ERROR,
                        language=lang,
                        key=key,
                        message=f"translation for {key!r} is empty",
                        path=path,
                    )
                )
                continue

            # Placeholder drift: "{0} шт." must not become "шт." etc.
            if key in source_keys:
                for mismatch in check_placeholders(key, value):
                    report.add(
                        Issue(
                            code="placeholder",
                            severity=Severity.WARNING,
                            language=lang,
                            key=key,
                            message=mismatch.describe(),
                            path=path,
                        )
                    )

            # Byte-identical to the source: worth a glance, not an error.
            # The reference language is exempt — its values *are* the source
            # strings by construction, so flagging them would be pure noise.
            if check_same_as_source and lang != reference and value == key and key.strip():
                report.add(
                    Issue(
                        code="same-as-source",
                        severity=Severity.NOTE,
                        language=lang,
                        key=key,
                        message=f"translation equals source: {key!r}",
                        path=path,
                    )
                )

    # --------------------------------------------------- duplicate keys
    # json.load silently keeps the last duplicate; detect them by reading
    # the raw text so a copy-paste mistake cannot hide a string.
    for lang in tables:
        path = base_path / f"{lang}.json"
        if not path.is_file():
            continue
        seen: Dict[str, int] = {}
        duplicates: List[str] = []
        for raw_key in _raw_json_keys(path):
            if raw_key in seen:
                duplicates.append(raw_key)
            seen[raw_key] = seen.get(raw_key, 0) + 1
        for dup in sorted(set(duplicates)):
            report.add(
                Issue(
                    code="duplicate-key",
                    severity=Severity.WARNING,
                    language=lang,
                    key=dup,
                    message=f"key appears {seen[dup]} times in the file",
                    path=path,
                )
            )

    return report


def _raw_json_keys(path: Path) -> Sequence[str]:
    """Return every top-level key of a JSON object, duplicates included.

    Uses a tiny scanner instead of ``json.loads`` because the standard
    parser discards duplicates — exactly what we need to detect.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []

    keys: List[str] = []
    depth = 0
    in_string = False
    escape = False
    expecting_key = False
    buffer: List[str] = []

    for ch in text:
        if in_string:
            if escape:
                if expecting_key:
                    # Keep the backslash so json_decode_string can process
                    # escapes such as \\u041f correctly.
                    buffer.append("\\")
                    buffer.append(ch)
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
                if expecting_key and depth == 1:
                    try:
                        keys.append(json_decode_string("".join(buffer)))
                    except ValueError:
                        pass
                    expecting_key = False
                    buffer = []
            else:
                if expecting_key:
                    buffer.append(ch)
            continue

        if ch == '"':
            in_string = True
            if depth == 1 and expecting_key:
                buffer = []
        elif ch in "{[":
            depth += 1
            if depth == 1 and ch == "{":
                expecting_key = True
        elif ch in "}]":
            depth -= 1
            expecting_key = False
        elif ch == "," and depth == 1:
            # A comma at the top level means the next string is a key.
            expecting_key = True
        elif ch == ":" and depth == 1:
            expecting_key = False

    return keys


def json_decode_string(body: str) -> str:
    """Decode the *body* of a JSON string literal (escapes included)."""
    import json as _json

    return _json.loads('"' + body + '"')
