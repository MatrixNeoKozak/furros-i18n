"""Tests for :mod:`furros_i18n.extractor`."""

from pathlib import Path

from furros_i18n.extractor import (
    DEFAULT_MARKERS,
    extract_from_string,
    extract_strings,
)


class TestMarkerCalls:
    def test_tr_call(self):
        found = extract_from_string('tr("Привет")')
        assert [s.value for s in found] == ["Привет"]
        assert found[0].marker == "tr"
        assert found[0].context == "call"

    def test_T_call(self):
        found = extract_from_string('T("Установка")')
        assert [s.value for s in found] == ["Установка"]

    def test_underscore_gettext(self):
        found = extract_from_string('_("Install")')
        assert [s.value for s in found] == ["Install"]

    def test_attribute_call(self):
        found = extract_from_string('i18n.tr("Hello")')
        assert [s.value for s in found] == ["Hello"]

    def test_non_marker_call_ignored(self):
        found = extract_from_string('print("debug output")')
        assert found == []

    def test_dynamic_argument_flagged(self):
        found = extract_from_string("tr(some_variable)")
        assert len(found) == 1
        assert found[0].dynamic is True
        assert found[0].value is None

    def test_fstring_constant_extracted(self):
        found = extract_from_string('tr(f"static text")')
        assert [s.value for s in found] == ["static text"]

    def test_fstring_with_expression_flagged(self):
        found = extract_from_string('tr(f"value {x}")')
        assert found[0].dynamic is True

    def test_ngettext_takes_two_strings(self):
        found = extract_from_string('ngettext("one file", "{n} files", n)')
        assert [s.value for s in found] == ["one file", "{n} files"]

    def test_keyword_argument_only_with_flag(self):
        code = 'QPushButton(text="OK")'
        assert extract_from_string(code) == []
        # include_keywords path is exercised via extract_strings below.


class TestLineNumbers:
    def test_lineno_points_at_call(self):
        code = 'a = 1\ntr("second line")\n'
        found = extract_from_string(code)
        assert found[0].lineno == 2

    def test_location_format(self):
        found = extract_from_string('tr("x")', path=Path("demo.py"))
        assert found[0].location() == "demo.py:1"


class TestTupleTable:
    def test_legacy_table_detected(self):
        code = """
_T = [
 ("Б", "B", "B", "B"),
 ("Привет", "Hello", "Cześć", "Hola"),
]
"""
        found = extract_from_string(code)
        values = [s.value for s in found]
        assert "Привет" in values
        assert "Б" in values
        assert all(s.context == "tuple" for s in found)

    def test_tuple_rows_reported(self):
        code = '_T = [("a", "b"), ("c", "d")]\n'
        found = extract_from_string(code)
        assert [s.value for s in found] == ["a", "c"]


class TestKeywordExtraction:
    def test_extract_strings_with_keywords(self, tmp_path: Path):
        src = tmp_path / "ui.py"
        src.write_text('btn = QPushButton(text="Установить")\n', encoding="utf-8")
        result = extract_strings(src, include_keywords=True)
        assert "Установить" in result.constants()

    def test_extract_strings_without_keywords(self, tmp_path: Path):
        src = tmp_path / "ui.py"
        src.write_text('btn = QPushButton(text="Установить")\n', encoding="utf-8")
        result = extract_strings(src, include_keywords=False)
        assert result.constants() == []


class TestDirectoryScanning:
    def test_scans_multiple_files(self, tmp_path: Path):
        (tmp_path / "a.py").write_text('tr("one")\n', encoding="utf-8")
        (tmp_path / "b.py").write_text('tr("two")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        assert set(result.constants()) == {"one", "two"}
        assert result.files_scanned == 2

    def test_skips_pycache(self, tmp_path: Path):
        cache = tmp_path / "__pycache__"
        cache.mkdir()
        (cache / "junk.py").write_text('tr("junk")\n', encoding="utf-8")
        (tmp_path / "real.py").write_text('tr("real")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        assert result.constants() == ["real"]

    def test_syntax_error_recorded_not_raised(self, tmp_path: Path):
        (tmp_path / "broken.py").write_text("def (:\n", encoding="utf-8")
        (tmp_path / "good.py").write_text('tr("ok")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        assert "ok" in result.constants()
        assert len(result.errors) == 1

    def test_single_file_supported(self, tmp_path: Path):
        src = tmp_path / "only.py"
        src.write_text('tr("single")\n', encoding="utf-8")
        result = extract_strings(src)
        assert result.constants() == ["single"]

    def test_missing_path_returns_empty(self, tmp_path: Path):
        result = extract_strings(tmp_path / "nope")
        assert result.strings == []
        assert result.files_scanned == 0

    def test_by_file_grouping(self, tmp_path: Path):
        (tmp_path / "a.py").write_text('tr("one")\n', encoding="utf-8")
        (tmp_path / "b.py").write_text('tr("two")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        assert len(result.by_file()) == 2

    def test_constants_deduplicated(self, tmp_path: Path):
        (tmp_path / "a.py").write_text('tr("same")\ntr("same")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        assert result.constants() == ["same"]

    def test_dynamic_calls_listed(self, tmp_path: Path):
        (tmp_path / "a.py").write_text("tr(variable)\n", encoding="utf-8")
        result = extract_strings(tmp_path)
        assert len(result.dynamic_calls()) == 1

    def test_ordering_is_source_order(self, tmp_path: Path):
        (tmp_path / "b.py").write_text('tr("b1")\n', encoding="utf-8")
        (tmp_path / "a.py").write_text('tr("a1")\n', encoding="utf-8")
        result = extract_strings(tmp_path)
        values = result.constants()
        assert values == ["a1", "b1"]


class TestDefaults:
    def test_default_markers_cover_furros_helpers(self):
        assert {"tr", "T", "_"} <= DEFAULT_MARKERS
