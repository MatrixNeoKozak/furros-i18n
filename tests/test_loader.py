"""Tests for :mod:`furros_i18n.loader`."""

import json
from pathlib import Path

import pytest

from furros_i18n.loader import (
    DEFAULT_LANGUAGES,
    LANG_ALIASES,
    TranslationFileError,
    available_languages,
    canonical_language,
    load_translations,
    missing_keys,
    save_translations,
)


class TestCanonicalLanguage:
    def test_plain_codes_pass_through(self):
        assert canonical_language("ru") == "ru"
        assert canonical_language("en") == "en"

    def test_locale_style_names(self):
        assert canonical_language("ru_RU.UTF-8") == "ru"
        assert canonical_language("pl_PL") == "pl"

    def test_aliases(self):
        assert canonical_language("PL") == "pl"
        assert canonical_language("polski") == "pl"
        assert canonical_language("español") == "es"

    def test_unknown_language_kept(self):
        assert canonical_language("fr") == "fr"

    def test_every_default_language_is_canonical(self):
        for lang in DEFAULT_LANGUAGES:
            assert canonical_language(lang) == lang

    def test_alias_table_is_consistent(self):
        for alias, target in LANG_ALIASES.items():
            assert canonical_language(alias) == target


class TestLoadTranslations:
    def test_missing_file_returns_empty_dict(self, tmp_path: Path):
        assert load_translations("ru", tmp_path) == {}

    def test_missing_directory_returns_empty_dict(self, tmp_path: Path):
        assert load_translations("ru", tmp_path / "nope") == {}

    def test_loads_json_file(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(
            json.dumps({"Привет": "Hello", "Мир": "World"}), encoding="utf-8"
        )
        assert load_translations("ru", tmp_path) == {"Привет": "Hello", "Мир": "World"}

    def test_alias_resolves_to_file(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": "б"}), encoding="utf-8")
        assert load_translations("ru_RU.UTF-8", tmp_path) == {"a": "б"}

    def test_invalid_json_raises(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(TranslationFileError):
            load_translations("ru", tmp_path)

    def test_non_object_json_raises(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("[1, 2, 3]", encoding="utf-8")
        with pytest.raises(TranslationFileError):
            load_translations("ru", tmp_path)

    def test_null_value_becomes_empty_string(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": None}), encoding="utf-8")
        assert load_translations("ru", tmp_path) == {"a": ""}

    def test_non_string_value_coerced(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": 42}), encoding="utf-8")
        assert load_translations("ru", tmp_path) == {"a": "42"}


class TestSaveTranslations:
    def test_creates_directory(self, tmp_path: Path):
        out = save_translations("ru", tmp_path / "nested", {"a": "б"})
        assert out.exists()

    def test_roundtrip(self, tmp_path: Path):
        data = {"Привет": "Hello", "Мир": "World"}
        save_translations("ru", tmp_path, data)
        assert load_translations("ru", tmp_path) == data

    def test_writes_utf8_not_escaped(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"Привет": "Hello"})
        text = (tmp_path / "ru.json").read_text(encoding="utf-8")
        assert "Привет" in text  # not \u041f...

    def test_has_trailing_newline(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"a": "б"})
        assert (tmp_path / "ru.json").read_text(encoding="utf-8").endswith("\n")

    def test_sorted_by_default(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"b": "2", "a": "1"})
        keys = list(json.loads((tmp_path / "ru.json").read_text(encoding="utf-8")))
        assert keys == ["a", "b"]

    def test_unsorted_when_requested(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"b": "2", "a": "1"}, sort_keys=False)
        keys = list(json.loads((tmp_path / "ru.json").read_text(encoding="utf-8")))
        assert keys == ["b", "a"]

    def test_overwrites_atomically(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"old": "x"})
        save_translations("ru", tmp_path, {"new": "y"})
        assert load_translations("ru", tmp_path) == {"new": "y"}

    def test_no_tmp_files_left_behind(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"a": "б"})
        assert not list(tmp_path.glob("*.tmp"))

    def test_none_value_written_as_empty(self, tmp_path: Path):
        save_translations("ru", tmp_path, {"a": None})
        assert load_translations("ru", tmp_path) == {"a": ""}


class TestAvailableLanguages:
    def test_empty_dir(self, tmp_path: Path):
        assert available_languages(tmp_path) == []

    def test_nonexistent_dir(self, tmp_path: Path):
        assert available_languages(tmp_path / "nope") == []

    def test_finds_json_files(self, tmp_path: Path):
        for lang in ("ru", "en", "pl", "es"):
            (tmp_path / f"{lang}.json").write_text("{}", encoding="utf-8")
        assert available_languages(tmp_path) == ["en", "es", "pl", "ru"]

    def test_ignores_non_json(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("{}", encoding="utf-8")
        (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
        assert available_languages(tmp_path) == ["ru"]

    def test_ignores_metadata_json(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("{}", encoding="utf-8")
        (tmp_path / "metadata.json").write_text("{}", encoding="utf-8")
        assert available_languages(tmp_path) == ["ru"]

    def test_ignores_subdirectories(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text("{}", encoding="utf-8")
        (tmp_path / "sub.json").mkdir()
        assert available_languages(tmp_path) == ["ru"]


class TestMissingKeys:
    def _tree(self, tmp_path: Path) -> Path:
        (tmp_path / "ru.json").write_text(
            json.dumps({"a": "а", "b": "б", "c": "в"}), encoding="utf-8"
        )
        (tmp_path / "en.json").write_text(
            json.dumps({"a": "a", "b": "b"}), encoding="utf-8"
        )
        return tmp_path

    def test_against_reference(self, tmp_path: Path):
        tree = self._tree(tmp_path)
        result = missing_keys(tree, ["ru", "en"], reference="ru")
        assert result == {"en": ["c"]}

    def test_union_by_default(self, tmp_path: Path):
        tree = self._tree(tmp_path)
        result = missing_keys(tree, ["ru", "en"])
        # union = {a,b,c}; ru has all, en misses c
        assert result == {"en": ["c"]}

    def test_complete_tree_reports_nothing(self, tmp_path: Path):
        data = json.dumps({"a": "а"})
        (tmp_path / "ru.json").write_text(data, encoding="utf-8")
        (tmp_path / "en.json").write_text(data, encoding="utf-8")
        assert missing_keys(tmp_path, ["ru", "en"]) == {}

    def test_sorted_output(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(
            json.dumps({"z": "з", "a": "а", "m": "м"}), encoding="utf-8"
        )
        (tmp_path / "en.json").write_text("{}", encoding="utf-8")
        result = missing_keys(tmp_path, ["ru", "en"], reference="ru")
        assert result["en"] == ["a", "m", "z"]

    def test_empty_languages(self, tmp_path: Path):
        assert missing_keys(tmp_path, []) == {}
