"""Tests for :mod:`furros_i18n.formats`."""

import json
from pathlib import Path

from furros_i18n.formats import (
    convert_dict_table,
    convert_tuple_table,
    detect_format,
    write_tables,
)
from furros_i18n.loader import load_translations

TUPLE_SOURCE = '''
"""Translations for the FurrOS installer."""
_T = [
 ("Б", "B", "B", "B"),
 ("Привет! Я Лапа", "Hi! I'm Lapa", "Czesc! Jestem Lapa", "Hola! Soy Lapa"),
 ("Диск", "Disk", "Dysk", "Disco"),
]
'''

DICT_SOURCE = '''
"""Downloader strings."""
TR = {
    "Close": ("Zamknij", "Cerrar"),
    "Refresh": ("Odswiez", "Actualizar"),
}
'''


class TestDetectFormat:
    def test_tuple_format(self, tmp_path: Path):
        p = tmp_path / "i18n.py"
        p.write_text(TUPLE_SOURCE, encoding="utf-8")
        assert detect_format(p) == "tuple"

    def test_dict_format(self, tmp_path: Path):
        p = tmp_path / "dl_i18n.py"
        p.write_text(DICT_SOURCE, encoding="utf-8")
        assert detect_format(p) == "dict"

    def test_json_format(self, tmp_path: Path):
        p = tmp_path / "ru.json"
        p.write_text("{}", encoding="utf-8")
        assert detect_format(p) == "json"

    def test_unknown_format(self, tmp_path: Path):
        p = tmp_path / "other.py"
        p.write_text("x = 1\n", encoding="utf-8")
        assert detect_format(p) == "unknown"

    def test_missing_file(self, tmp_path: Path):
        assert detect_format(tmp_path / "nope.py") == "unknown"


class TestConvertTupleTable:
    def test_converts_all_languages(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text(TUPLE_SOURCE, encoding="utf-8")
        result = convert_tuple_table(src)

        assert set(result.tables) == {"ru", "en", "pl", "es"}
        assert result.tables["ru"]["Привет! Я Лапа"] == "Привет! Я Лапа"
        assert result.tables["en"]["Привет! Я Лапа"] == "Hi! I'm Lapa"
        assert result.tables["pl"]["Привет! Я Лапа"] == "Czesc! Jestem Lapa"
        assert result.tables["es"]["Привет! Я Лапа"] == "Hola! Soy Lapa"

    def test_row_count(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text(TUPLE_SOURCE, encoding="utf-8")
        result = convert_tuple_table(src)
        assert result.rows == 3
        assert result.ok

    def test_source_key_used_for_all_languages(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text(TUPLE_SOURCE, encoding="utf-8")
        result = convert_tuple_table(src)
        for lang in ("ru", "en", "pl", "es"):
            assert "Диск" in result.tables[lang]

    def test_broken_file_reports_error(self, tmp_path: Path):
        src = tmp_path / "bad.py"
        src.write_text("def (:\n", encoding="utf-8")
        result = convert_tuple_table(src)
        assert not result.ok
        assert result.skipped

    def test_non_constant_first_column_skipped(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text('_T = [(some_var, "en", "pl", "es")]\n', encoding="utf-8")
        result = convert_tuple_table(src)
        assert not result.ok

    def test_short_row_recorded(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text('_T = [("only-one",)]\n', encoding="utf-8")
        result = convert_tuple_table(src)
        assert result.rows == 1
        # the ru column is fine, other columns reported missing
        assert any("missing column" in s for s in result.skipped)


class TestConvertDictTable:
    def test_converts_languages(self, tmp_path: Path):
        src = tmp_path / "dl.py"
        src.write_text(DICT_SOURCE, encoding="utf-8")
        result = convert_dict_table(src)

        assert result.tables["en"]["Close"] == "Close"
        assert result.tables["pl"]["Close"] == "Zamknij"
        assert result.tables["es"]["Close"] == "Cerrar"
        assert result.ok

    def test_row_count(self, tmp_path: Path):
        src = tmp_path / "dl.py"
        src.write_text(DICT_SOURCE, encoding="utf-8")
        assert convert_dict_table(src).rows == 2


class TestWriteTables:
    def test_writes_json_files(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text(TUPLE_SOURCE, encoding="utf-8")
        result = convert_tuple_table(src)
        out = tmp_path / "locales"
        written = write_tables(result.tables, out)

        assert len(written) == 4
        assert load_translations("pl", out)["Диск"] == "Dysk"

    def test_written_files_are_valid_json(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text(TUPLE_SOURCE, encoding="utf-8")
        result = convert_tuple_table(src)
        out = tmp_path / "locales"
        write_tables(result.tables, out)

        for lang in ("ru", "en", "pl", "es"):
            data = json.loads((out / f"{lang}.json").read_text(encoding="utf-8"))
            assert isinstance(data, dict)
