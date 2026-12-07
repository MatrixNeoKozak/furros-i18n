"""
Coverage statistics for a translation tree.

Numbers are what makes a translation effort manageable: "Polish is 92%
done" tells a maintainer far more than a wall of missing-key errors.
The statistics here feed both the CLI (``furros-i18n stats``) and CI
gates (``--min-coverage``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .loader import (
    DEFAULT_LANGUAGES,
    available_languages,
    canonical_language,
    load_translations,
)
from .placeholders import check_placeholders


@dataclass
class LanguageStats:
    """Coverage numbers for a single language.

    Attributes
    ----------
    language:
        Canonical language code.
    total:
        Number of keys in the reference language.
    translated:
        Keys with a non-empty value.
    missing:
        Keys absent from this language's file.
    empty:
        Keys present but with an empty/whitespace value.
    same_as_source:
        Keys whose value equals the source string.
    placeholder_issues:
        Keys whose placeholders do not match the source.
    """

    language: str
    total: int = 0
    translated: int = 0
    missing: int = 0
    empty: int = 0
    same_as_source: int = 0
    placeholder_issues: int = 0

    @property
    def coverage(self) -> float:
        """Fraction of keys translated, in ``[0.0, 1.0]``."""
        if self.total == 0:
            return 1.0
        return self.translated / self.total

    @property
    def coverage_percent(self) -> float:
        return round(self.coverage * 100, 1)

    @property
    def complete(self) -> bool:
        return self.missing == 0 and self.empty == 0

    def render(self) -> str:
        """Single-line table row: ``ru   100.0%  340/340``."""
        return (
            f"{self.language:<6} {self.coverage_percent:>6.1f}%  "
            f"{self.translated:>4}/{self.total:<4}  "
            f"missing={self.missing} empty={self.empty} "
            f"same={self.same_as_source} ph={self.placeholder_issues}"
        )


@dataclass
class TranslationStats:
    """Whole-tree statistics.

    Attributes
    ----------
    reference:
        Language used as the source of truth.
    languages:
        Per-language numbers, keyed by language code.
    """

    reference: str
    languages: Dict[str, LanguageStats] = field(default_factory=dict)

    @property
    def overall_coverage(self) -> float:
        """Average coverage across every non-reference language."""
        others = [s for code, s in self.languages.items() if code != self.reference]
        if not others:
            return 1.0
        return sum(s.coverage for s in others) / len(others)

    @property
    def overall_percent(self) -> float:
        return round(self.overall_coverage * 100, 1)

    def incomplete_languages(self) -> List[str]:
        """Languages that are missing or empty keys, worst first."""
        incomplete = [s for s in self.languages.values() if not s.complete]
        incomplete.sort(key=lambda s: s.coverage)
        return [s.language for s in incomplete]

    def render(self, *, header: bool = True) -> str:
        """Human-readable table."""
        lines: List[str] = []
        if header:
            lines.append(f"reference: {self.reference}")
            lines.append(f"{'lang':<6} {'cover':>7}  {'done':<9}  details")
            lines.append("-" * 60)
        for code in sorted(self.languages):
            lines.append(self.languages[code].render())
        lines.append("-" * 60)
        lines.append(f"overall coverage (excl. reference): {self.overall_percent}%")
        return "\n".join(lines)


def compute_stats(
    base_path: Path,
    languages: Optional[Iterable[str]] = None,
    *,
    reference: Optional[str] = None,
) -> TranslationStats:
    """Compute coverage statistics for the translation tree at *base_path*.

    Parameters
    ----------
    base_path:
        Directory holding ``<lang>.json`` files.
    languages:
        Languages to include; defaults to every file found (falling
        back to :data:`~furros_i18n.loader.DEFAULT_LANGUAGES`).
    reference:
        Source-of-truth language; defaults to the first of *languages*.

    Returns
    -------
    TranslationStats
    """
    base_path = Path(base_path)
    found = available_languages(base_path)
    langs = [canonical_language(l) for l in (languages or found or DEFAULT_LANGUAGES)]
    if reference:
        ref = canonical_language(reference)
    else:
        # Match the validator's default: the first of DEFAULT_LANGUAGES
        # that is present, so `check` and `stats` agree on the reference.
        ref = next((l for l in DEFAULT_LANGUAGES if l in langs), langs[0] if langs else DEFAULT_LANGUAGES[0])

    source_table = load_translations(ref, base_path)
    total = len(source_table)

    stats = TranslationStats(reference=ref)
    for lang in langs:
        table = load_translations(lang, base_path)
        lang_stats = LanguageStats(language=lang, total=total)

        for key in source_table:
            if key not in table:
                lang_stats.missing += 1
                continue
            value = table[key]
            if not value.strip():
                lang_stats.empty += 1
                continue
            lang_stats.translated += 1
            # The reference language's values are the source strings by
            # construction — same-as-source would be noise there.
            if value == key and lang != ref:
                lang_stats.same_as_source += 1
            if check_placeholders(key, value):
                lang_stats.placeholder_issues += 1

        stats.languages[lang] = lang_stats

    return stats
