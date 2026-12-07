"""Tests for :mod:`furros_i18n.merger` and :mod:`furros_i18n.stats`."""

import json
from pathlib import Path

import pytest

from furros_i18n.loader import load_translations, save_translations
from furros_i18n.merger import merge_from_extraction, merge_translations
from furros_i18n.stats import compute_stats


def _tree(tmp_path: Path, reference: str = "ru") -> Path:
    """Build a small two-language tree."""
    save_translations("ru", tmp_path, {"Привет": "Привет", "Мир": "Мир"})
    save_translations("en", tmp_path, {"Привет": "Hello", "Мир": "World"})
    return tmp_path


class TestMerge:
    def test_adds_new_key_to_all_languages(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"])
        assert set(result.added) == {"ru", "en"}
        assert load_translations("ru", tmp_path)["Новое"] == "Новое"  # reference
        assert load_translations("en", tmp_path)["Новое"] == ""  # policy=empty

    def test_existing_key_not_overwritten(self, tmp_path: Path):
        _tree(tmp_path)
        merge_translations(tmp_path, ["Привет"], languages=["ru", "en"])
        assert load_translations("en", tmp_path)["Привет"] == "Hello"

    def test_idempotent(self, tmp_path: Path):
        _tree(tmp_path)
        first = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"])
        second = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"])
        assert first.total_added == 2
        assert second.total_added == 0
        assert second.added == {}

    def test_dry_run_writes_nothing(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"], dry_run=True)
        assert result.total_added == 2
        assert result.written == []
        assert "Новое" not in load_translations("en", tmp_path)

    def test_policy_source_copies_key(self, tmp_path: Path):
        _tree(tmp_path)
        merge_translations(tmp_path, ["Brand"], languages=["ru", "en"], policy="source")
        assert load_translations("en", tmp_path)["Brand"] == "Brand"

    def test_policy_skip_adds_nothing(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"], policy="skip")
        # reference still gets it via the forced source policy
        assert set(result.added) == {"ru"}
        assert "Новое" not in load_translations("en", tmp_path)

    def test_invalid_policy_raises(self, tmp_path: Path):
        with pytest.raises(ValueError):
            merge_translations(tmp_path, ["x"], policy="nonsense")

    def test_duplicates_deduplicated(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое", "Новое"], languages=["ru", "en"])
        assert result.added["ru"] == ["Новое"]

    def test_none_values_filtered(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, [None, "OK", ""], languages=["ru", "en"])  # type: ignore[list-item]
        assert result.added["ru"] == ["OK"]

    def test_creates_missing_language_file(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое"], languages=["ru", "en", "pl"])
        assert "pl" in result.added
        assert (tmp_path / "pl.json").exists()

    def test_summary_and_render(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, ["Новое"], languages=["ru", "en"])
        assert "added 2 string(s)" in result.summary()
        assert "+ 'Новое'" in result.render()

    def test_nothing_to_merge_summary(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_translations(tmp_path, [], languages=["ru", "en"])
        assert result.summary() == "nothing to merge"
        assert result.unchanged == ["ru", "en"]

    def test_merge_from_extraction_filters_none(self, tmp_path: Path):
        _tree(tmp_path)
        result = merge_from_extraction(tmp_path, ["a", None, "b"], languages=["ru", "en"])
        assert result.added["ru"] == ["a", "b"]


class TestStats:
    def test_full_coverage(self, tmp_path: Path):
        _tree(tmp_path)
        stats = compute_stats(tmp_path, ["ru", "en"])
        assert stats.languages["en"].coverage_percent == 100.0
        assert stats.languages["en"].complete

    def test_partial_coverage(self, tmp_path: Path):
        _tree(tmp_path)
        save_translations("ru", tmp_path, {"Привет": "Привет", "Мир": "Мир", "Дом": "Дом"})
        stats = compute_stats(tmp_path, ["ru", "en"])
        en = stats.languages["en"]
        assert en.total == 3
        assert en.translated == 2
        assert en.missing == 1
        assert en.coverage_percent == pytest.approx(66.7, abs=0.1)
        assert not en.complete

    def test_empty_values_counted_separately(self, tmp_path: Path):
        _tree(tmp_path)
        save_translations("ru", tmp_path, {"a": "а", "b": "б"})
        save_translations("en", tmp_path, {"a": "a", "b": ""})
        stats = compute_stats(tmp_path, ["ru", "en"])
        en = stats.languages["en"]
        assert en.translated == 1
        assert en.empty == 1
        assert en.missing == 0

    def test_same_as_source_counted(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"UEFI": "UEFI"})
        save_translations("en", tmp_path, {"UEFI": "UEFI"})
        stats = compute_stats(tmp_path, ["ru", "en"])
        assert stats.languages["en"].same_as_source == 1

    def test_placeholder_issue_counted(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"{0} шт.": "{0} шт."})
        save_translations("en", tmp_path, {"{0} шт.": "pcs."})
        stats = compute_stats(tmp_path, ["ru", "en"])
        assert stats.languages["en"].placeholder_issues == 1

    def test_overall_coverage_excludes_reference(self, tmp_path: Path):
        _tree(tmp_path)
        stats = compute_stats(tmp_path, ["ru", "en"])
        assert stats.overall_percent == 100.0

    def test_incomplete_languages_sorted_worst_first(self, tmp_path: Path):
        _tree(tmp_path)
        save_translations("ru", tmp_path, {"a": "а", "b": "б", "c": "в"})
        save_translations("en", tmp_path, {"a": "a", "b": "b", "c": "c"})
        save_translations("pl", tmp_path, {"a": "a"})
        stats = compute_stats(tmp_path, ["ru", "en", "pl"])
        assert stats.incomplete_languages() == ["pl"]

    def test_render_contains_language_rows(self, tmp_path: Path):
        _tree(tmp_path)
        text = compute_stats(tmp_path, ["ru", "en"]).render()
        assert "ru" in text
        assert "en" in text
        assert "overall coverage" in text

    def test_empty_tree_coverage_is_100(self, tmp_path: Path):
        stats = compute_stats(tmp_path, ["ru", "en"])
        assert stats.overall_percent == 100.0

    def test_language_stats_render_row(self, tmp_path: Path):
        _tree(tmp_path)
        row = compute_stats(tmp_path, ["ru", "en"]).languages["en"].render()
        assert "100.0%" in row
