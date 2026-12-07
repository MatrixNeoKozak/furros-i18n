"""
Merging freshly extracted source strings into a translation tree.

The daily workflow looks like this:

1. a developer adds ``tr("New string")`` to the installer;
2. ``furros-i18n extract`` finds it;
3. ``furros-i18n merge`` writes the new key into every language file —
   with an empty value, so the missing translation is visible but the
   file stays parseable;
4. translators fill the blanks (or CI flags them).

Merge policies
--------------
``empty``
    Insert ``""``.  The validator then reports it as ``empty-value``,
    which is exactly right: the string exists but is untranslated.
``source``
    Copy the source string.  Useful for languages that share the source
    alphabet (e.g. English keys copied into a new ``en.json``), or as a
    deliberate "same as source" decision (brand names).
``skip``
    Do not add the key at all.  Used for the reference language, which
    by definition already contains every key.

Existing keys are never overwritten: a merge only *adds* what is
missing.  That makes the operation idempotent — running it twice yields
the same files — which matters because the FurrOS build runs it inside
``set -euo pipefail`` scripts where a non-idempotent step would produce
noisy diffs on every build.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional

from .loader import (
    DEFAULT_LANGUAGES,
    canonical_language,
    load_translations,
    save_translations,
)

#: How to fill in a newly discovered key for a target language.
POLICIES = ("empty", "source", "skip")


@dataclass
class MergeResult:
    """Outcome of a merge run.

    Attributes
    ----------
    added:
        ``{lang: [added source strings...]}`` — only languages that
        actually changed appear.
    unchanged:
        Languages that already had every key.
    written:
        Files that were rewritten on disk.
    """

    added: Dict[str, List[str]] = field(default_factory=dict)
    unchanged: List[str] = field(default_factory=list)
    written: List[Path] = field(default_factory=list)

    @property
    def total_added(self) -> int:
        return sum(len(v) for v in self.added.values())

    def summary(self) -> str:
        """One line for CI logs: ``added 3 string(s) across 2 language(s)``."""
        if not self.added:
            return "nothing to merge"
        langs = ", ".join(sorted(self.added))
        return f"added {self.total_added} string(s) across {len(self.added)} language(s): {langs}"

    def render(self) -> str:
        """Multi-line rendering for a human."""
        lines = [self.summary()]
        for lang in sorted(self.added):
            lines.append(f"  {lang}:")
            for key in self.added[lang]:
                lines.append(f"    + {key!r}")
        if self.unchanged:
            lines.append("  up to date: " + ", ".join(sorted(self.unchanged)))
        return "\n".join(lines)


def merge_translations(
    base_path: Path,
    new_keys: Iterable[str],
    *,
    languages: Optional[Iterable[str]] = None,
    reference: Optional[str] = None,
    policy: str = "empty",
    dry_run: bool = False,
) -> MergeResult:
    """Add *new_keys* to every language file under *base_path*.

    Parameters
    ----------
    base_path:
        Translation tree.
    new_keys:
        Source strings discovered by
        :func:`~furros_i18n.extractor.extract_strings`.
    languages:
        Languages to update; defaults to the files present plus
        :data:`~furros_i18n.loader.DEFAULT_LANGUAGES`.
    reference:
        Language treated as the source of truth.  It is always updated
        with ``policy="source"`` (the key *is* the source text) and is
        excluded from the "missing" accounting.
    policy:
        One of :data:`POLICIES` — how to fill the value for a new key.
    dry_run:
        Compute the result but do not touch the filesystem.

    Returns
    -------
    MergeResult
        Describing exactly what would be / was added.

    Raises
    ------
    ValueError
        If *policy* is not one of :data:`POLICIES`.
    """
    if policy not in POLICIES:
        raise ValueError(f"policy must be one of {POLICIES}, got {policy!r}")

    base_path = Path(base_path)
    langs = [canonical_language(l) for l in (languages or DEFAULT_LANGUAGES)]
    ref = canonical_language(reference) if reference else langs[0]

    # Deduplicate while preserving order: the same string may appear in
    # several files and we only want to add it once.
    wanted: List[str] = []
    seen: set = set()
    for key in new_keys:
        if not isinstance(key, str):
            continue
        if not key.strip():
            continue  # empty / whitespace-only keys are never useful
        if key in seen:
            continue
        seen.add(key)
        wanted.append(key)

    result = MergeResult()

    for lang in langs:
        # Load what is there now (missing file -> empty table).
        table: Dict[str, str] = dict(load_translations(lang, base_path))

        # Decide the fill value for this language.
        if lang == ref:
            fill_policy = "source"  # the reference language IS the source
        else:
            fill_policy = policy

        added_keys: List[str] = []
        for key in wanted:
            if key in table:
                continue  # never overwrite an existing translation
            if fill_policy == "skip":
                continue
            if fill_policy == "source":
                table[key] = key
            else:  # "empty"
                table[key] = ""
            added_keys.append(key)

        if added_keys:
            result.added[lang] = added_keys
            if not dry_run:
                result.written.append(save_translations(lang, base_path, table))
        else:
            result.unchanged.append(lang)

    return result


def merge_from_extraction(
    base_path: Path,
    extracted_values: Iterable[Optional[str]],
    **kwargs,
) -> MergeResult:
    """Filter out ``None`` (dynamic) entries and merge the rest.

    Thin convenience wrapper so callers do not have to remember that
    ``extract_strings`` may contain ``None`` values for non-literal
    arguments.
    """
    values = [v for v in extracted_values if isinstance(v, str) and v]
    return merge_translations(base_path, values, **kwargs)
