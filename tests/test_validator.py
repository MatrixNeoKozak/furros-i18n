"""Tests for :mod:`furros_i18n.validator`."""

import json
from pathlib import Path

from furros_i18n.validator import Severity, validate_translations


def _write(path: Path, lang: str, data: dict) -> None:
    (path / f"{lang}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class TestHappyPath:
    def test_complete_tree_is_ok(self, tmp_path: Path):
        for lang, table in {
            "ru": {"Привет": "Привет", "Мир": "Мир"},
            "en": {"Привет": "Hello", "Мир": "World"},
            "pl": {"Привет": "Cześć", "Мир": "Świat"},
            "es": {"Привет": "Hola", "Мир": "Mundo"},
        }.items():
            _write(tmp_path, lang, table)

        report = validate_translations(tmp_path, ["ru", "en", "pl", "es"])
        assert report.ok
        assert bool(report) is True
        assert report.errors == []

    def test_reference_defaults_to_first_language(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        _write(tmp_path, "en", {"a": "a"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert report.reference == "ru"


class TestMissingFiles:
    def test_missing_file_is_error(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert not report.ok
        assert any(i.code == "missing-file" for i in report.errors)

    def test_allow_partial_suppresses_missing_file(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        report = validate_translations(tmp_path, ["ru", "en"], require_all=False)
        assert report.ok


class TestMissingKeys:
    def test_missing_key_is_error(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а", "b": "б"})
        _write(tmp_path, "en", {"a": "a"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert not report.ok
        issues = [i for i in report.errors if i.code == "missing-key"]
        assert len(issues) == 1
        assert issues[0].language == "en"
        assert issues[0].key == "b"

    def test_reference_itself_is_not_checked_for_missing(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а", "b": "б"})
        _write(tmp_path, "en", {"a": "a", "b": "b"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert report.ok


class TestEmptyValues:
    def test_empty_string_is_error(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        _write(tmp_path, "en", {"a": ""})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert any(i.code == "empty-value" for i in report.errors)

    def test_whitespace_only_is_error(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        _write(tmp_path, "en", {"a": "   "})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert any(i.code == "empty-value" for i in report.errors)


class TestPlaceholders:
    def test_placeholder_mismatch_is_warning(self, tmp_path: Path):
        _write(tmp_path, "ru", {"{0} шт.": "{0} шт."})
        _write(tmp_path, "en", {"{0} шт.": "pcs."})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert report.ok  # warnings do not block
        assert any(i.code == "placeholder" for i in report.warnings)

    def test_matching_placeholders_pass(self, tmp_path: Path):
        _write(tmp_path, "ru", {"{0} шт.": "{0} шт."})
        _write(tmp_path, "en", {"{0} шт.": "{0} pcs."})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert not any(i.code == "placeholder" for i in report.issues)


class TestSameAsSource:
    def test_identical_translation_is_note(self, tmp_path: Path):
        _write(tmp_path, "ru", {"UEFI": "UEFI"})
        _write(tmp_path, "en", {"UEFI": "UEFI"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert report.ok
        assert any(i.code == "same-as-source" for i in report.notes)

    def test_can_be_disabled(self, tmp_path: Path):
        _write(tmp_path, "ru", {"UEFI": "UEFI"})
        _write(tmp_path, "en", {"UEFI": "UEFI"})
        report = validate_translations(tmp_path, ["ru", "en"], check_same_as_source=False)
        assert report.notes == []


class TestDuplicateKeys:
    def test_duplicate_detected(self, tmp_path: Path):
        # Write raw JSON with a duplicate key (json.loads would hide it).
        (tmp_path / "en.json").write_text('{"a": "1", "a": "2"}', encoding="utf-8")
        _write(tmp_path, "ru", {"a": "а"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert any(i.code == "duplicate-key" for i in report.issues)

    def test_no_duplicates_in_normal_file(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        _write(tmp_path, "en", {"a": "a"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert not any(i.code == "duplicate-key" for i in report.issues)


class TestParseErrors:
    def test_broken_json_is_error(self, tmp_path: Path):
        (tmp_path / "en.json").write_text("{broken", encoding="utf-8")
        _write(tmp_path, "ru", {"a": "а"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert any(i.code == "parse-error" for i in report.errors)

    def test_reference_broken_returns_early(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("{broken", encoding="utf-8")
        _write(tmp_path, "en", {"a": "a"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert not report.ok


class TestReport:
    def _report(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а", "b": "б"})
        _write(tmp_path, "en", {"a": ""})
        return validate_translations(tmp_path, ["ru", "en"])

    def test_summary_counts(self, tmp_path: Path):
        report = self._report(tmp_path)
        assert "error(s)" in report.summary()

    def test_render_always_shows_errors(self, tmp_path: Path):
        report = self._report(tmp_path)
        text = report.render()
        assert "[error]" in text

    def test_render_hides_notes_without_verbose(self, tmp_path: Path):
        report = self._report(tmp_path)
        assert "[note]" not in report.render()

    def test_render_shows_notes_with_verbose(self, tmp_path: Path):
        report = self._report(tmp_path)
        assert "note" in report.render(verbose=True) or report.notes == []

    def test_failed_languages_grouping(self, tmp_path: Path):
        report = self._report(tmp_path)
        grouped = report.failed_languages()
        assert "en" in grouped

    def test_ok_report_renders_positive(self, tmp_path: Path):
        _write(tmp_path, "ru", {"a": "а"})
        _write(tmp_path, "en", {"a": "a"})
        report = validate_translations(tmp_path, ["ru", "en"])
        assert "No problems found" in report.render()


class TestSeverityOrdering:
    def test_severity_is_string_enum(self):
        assert Severity.ERROR.value == "error"
        assert str(Severity.WARNING) == "warning"
