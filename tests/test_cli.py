"""Tests for the ``furros-i18n`` CLI (:mod:`furros_i18n.cli`)."""

import json
from pathlib import Path

import pytest

from furros_i18n.cli import EXIT_FAIL, EXIT_OK, EXIT_USAGE, build_parser, main


def _tree(tmp_path: Path) -> Path:
    (tmp_path / "ru.json").write_text(
        json.dumps({"Привет": "Привет", "Мир": "Мир"}, ensure_ascii=False), encoding="utf-8"
    )
    (tmp_path / "en.json").write_text(
        json.dumps({"Привет": "Hello", "Мир": "World"}, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


class TestParser:
    def test_no_command_is_usage_error(self):
        assert main([]) == EXIT_USAGE

    def test_version_flag(self, capsys):
        from furros_i18n import __version__

        with pytest.raises(SystemExit) as exc:
            build_parser().parse_args(["--version"])
        assert exc.value.code == 0
        assert __version__ in capsys.readouterr().out

    def test_help_lists_subcommands(self, capsys):
        with pytest.raises(SystemExit) as exc:
            build_parser().parse_args(["--help"])
        assert exc.value.code == 0
        out = capsys.readouterr().out
        for cmd in ("check", "extract", "merge", "stats", "convert", "list"):
            assert cmd in out


class TestCheck:
    def test_valid_tree_passes(self, tmp_path: Path, capsys):
        assert main(["check", "--path", str(_tree(tmp_path)), "--languages", "ru", "en"]) == EXIT_OK
        assert "No problems found" in capsys.readouterr().out

    def test_missing_key_fails(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": "а", "b": "б"}), encoding="utf-8")
        (tmp_path / "en.json").write_text(json.dumps({"a": "a"}), encoding="utf-8")
        assert main(["check", "--path", str(tmp_path), "--languages", "ru", "en"]) == EXIT_FAIL

    def test_missing_file_fails(self, tmp_path: Path, capsys):
        (tmp_path / "ru.json").write_text(json.dumps({"a": "а"}), encoding="utf-8")
        assert main(["check", "--path", str(tmp_path), "--languages", "ru", "en"]) == EXIT_FAIL
        assert "missing-file" in capsys.readouterr().out

    def test_allow_partial_passes(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": "а"}), encoding="utf-8")
        assert (
            main(
                [
                    "check",
                    "--path",
                    str(tmp_path),
                    "--languages",
                    "ru",
                    "en",
                    "--allow-partial",
                ]
            )
            == EXIT_OK
        )

    def test_strict_fails_on_warnings(self, tmp_path: Path, capsys):
        # placeholder mismatch -> warning -> strict turns it into failure
        (tmp_path / "ru.json").write_text(json.dumps({"{0} шт.": "{0} шт."}), encoding="utf-8")
        (tmp_path / "en.json").write_text(json.dumps({"{0} шт.": "pcs."}), encoding="utf-8")
        assert (
            main(
                ["check", "--path", str(tmp_path), "--languages", "ru", "en", "--strict"]
            )
            == EXIT_FAIL
        )

    def test_verbose_shows_notes(self, tmp_path: Path, capsys):
        (tmp_path / "ru.json").write_text(json.dumps({"UEFI": "UEFI"}), encoding="utf-8")
        (tmp_path / "en.json").write_text(json.dumps({"UEFI": "UEFI"}), encoding="utf-8")
        assert (
            main(["check", "--path", str(tmp_path), "--languages", "ru", "en", "-v"])
            == EXIT_OK
        )
        assert "same-as-source" in capsys.readouterr().out


class TestExtract:
    def test_extracts_to_stdout(self, tmp_path: Path, capsys):
        src = tmp_path / "app.py"
        src.write_text('tr("Привет")\n', encoding="utf-8")
        assert main(["extract", "--source", str(src)]) == EXIT_OK
        payload = json.loads(capsys.readouterr().out)
        assert payload["strings"] == ["Привет"]
        assert payload["count"] == 1

    def test_extracts_to_file(self, tmp_path: Path, capsys):
        src = tmp_path / "app.py"
        src.write_text('tr("Привет")\n', encoding="utf-8")
        out = tmp_path / "out.json"
        assert main(["extract", "--source", str(src), "--out", str(out)]) == EXIT_OK
        payload = json.loads(out.read_text(encoding="utf-8"))
        assert payload["strings"] == ["Привет"]

    def test_missing_source_is_usage_error(self, tmp_path: Path, capsys):
        assert main(["extract", "--source", str(tmp_path / "nope")]) == EXIT_USAGE
        assert "path not found" in capsys.readouterr().err

    def test_report_goes_to_stderr(self, tmp_path: Path, capsys):
        src = tmp_path / "app.py"
        src.write_text('tr("x")\n', encoding="utf-8")
        assert main(["extract", "--source", str(src), "--report"]) == EXIT_OK
        captured = capsys.readouterr()
        assert "1 file(s)" in captured.err
        assert '"x"' in captured.out

    def test_dynamic_calls_reported(self, tmp_path: Path, capsys):
        src = tmp_path / "app.py"
        src.write_text("tr(variable)\n", encoding="utf-8")
        assert main(["extract", "--source", str(src), "--report"]) == EXIT_OK
        assert "non-literal" in capsys.readouterr().err


class TestMerge:
    def test_merge_from_keys_file(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        keys = tmp_path / "keys.json"
        keys.write_text(json.dumps({"strings": ["Новое"]}, ensure_ascii=False), encoding="utf-8")
        assert (
            main(
                [
                    "merge",
                    "--path",
                    str(tmp_path),
                    "--keys",
                    str(keys),
                    "--languages",
                    "ru",
                    "en",
                ]
            )
            == EXIT_OK
        )
        assert "added 2 string(s)" in capsys.readouterr().out

    def test_merge_from_source_dir(self, tmp_path: Path):
        _tree(tmp_path)
        src = tmp_path / "code"
        src.mkdir()
        (src / "app.py").write_text('tr("Новое")\n', encoding="utf-8")
        assert (
            main(
                [
                    "merge",
                    "--path",
                    str(tmp_path),
                    "--source",
                    str(src),
                    "--languages",
                    "ru",
                    "en",
                ]
            )
            == EXIT_OK
        )

    def test_dry_run_writes_nothing(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        keys = tmp_path / "keys.json"
        keys.write_text(json.dumps({"strings": ["Новое"]}), encoding="utf-8")
        assert (
            main(
                [
                    "merge",
                    "--path",
                    str(tmp_path),
                    "--keys",
                    str(keys),
                    "--languages",
                    "ru",
                    "en",
                    "--dry-run",
                ]
            )
            == EXIT_OK
        )
        assert "[dry-run]" in capsys.readouterr().out
        assert "Новое" not in json.loads(
            (tmp_path / "en.json").read_text(encoding="utf-8")
        )

    def test_no_keys_no_source_is_usage_error(self, tmp_path: Path):
        assert main(["merge", "--path", str(tmp_path)]) == EXIT_USAGE

    def test_bad_keys_file_is_usage_error(self, tmp_path: Path):
        bad = tmp_path / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        assert main(["merge", "--path", str(tmp_path), "--keys", str(bad)]) == EXIT_USAGE


class TestStats:
    def test_stats_output(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert main(["stats", "--path", str(tmp_path), "--languages", "ru", "en"]) == EXIT_OK
        out = capsys.readouterr().out
        assert "100.0%" in out
        assert "overall coverage" in out

    def test_json_output(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert (
            main(["stats", "--path", str(tmp_path), "--languages", "ru", "en", "--json"])
            == EXIT_OK
        )
        payload = json.loads(capsys.readouterr().out)
        assert payload["reference"] == "ru"
        assert payload["overall_coverage"] == 100.0

    def test_min_coverage_gate_fails(self, tmp_path: Path):
        (tmp_path / "ru.json").write_text(json.dumps({"a": "а", "b": "б", "c": "в"}), encoding="utf-8")
        (tmp_path / "en.json").write_text(json.dumps({"a": "a"}), encoding="utf-8")
        assert (
            main(
                [
                    "stats",
                    "--path",
                    str(tmp_path),
                    "--languages",
                    "ru",
                    "en",
                    "--min-coverage",
                    "90",
                ]
            )
            == EXIT_FAIL
        )

    def test_min_coverage_gate_passes(self, tmp_path: Path):
        _tree(tmp_path)
        assert (
            main(
                [
                    "stats",
                    "--path",
                    str(tmp_path),
                    "--languages",
                    "ru",
                    "en",
                    "--min-coverage",
                    "90",
                ]
            )
            == EXIT_OK
        )


class TestConvert:
    def test_convert_tuple(self, tmp_path: Path, capsys):
        src = tmp_path / "i18n.py"
        src.write_text('_T = [("Диск", "Disk", "Dysk", "Disco")]\n', encoding="utf-8")
        out = tmp_path / "locales"
        assert (
            main(
                [
                    "convert",
                    "--input",
                    str(src),
                    "--format",
                    "tuple",
                    "--out",
                    str(out),
                ]
            )
            == EXIT_OK
        )
        assert json.loads((out / "pl.json").read_text(encoding="utf-8"))["Диск"] == "Dysk"

    def test_convert_auto_detect(self, tmp_path: Path, capsys):
        src = tmp_path / "i18n.py"
        src.write_text('_T = [("a", "b", "c", "d")]\n', encoding="utf-8")
        assert (
            main(["convert", "--input", str(src), "--out", str(tmp_path / "out"), "--dry-run"])
            == EXIT_OK
        )
        assert "detected format: tuple" in capsys.readouterr().out

    def test_convert_dry_run_writes_nothing(self, tmp_path: Path):
        src = tmp_path / "i18n.py"
        src.write_text('_T = [("a", "b", "c", "d")]\n', encoding="utf-8")
        out = tmp_path / "locales"
        assert (
            main(
                ["convert", "--input", str(src), "--format", "tuple", "--out", str(out), "--dry-run"]
            )
            == EXIT_OK
        )
        assert not out.exists()

    def test_convert_unknown_format_is_usage_error(self, tmp_path: Path):
        src = tmp_path / "plain.py"
        src.write_text("x = 1\n", encoding="utf-8")
        assert (
            main(["convert", "--input", str(src), "--out", str(tmp_path / "out")]) == EXIT_USAGE
        )


class TestList:
    def test_lists_languages(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert main(["list", "--path", str(tmp_path)]) == EXIT_OK
        out = capsys.readouterr().out
        assert "ru" in out
        assert "2 key(s)" in out

    def test_empty_dir(self, tmp_path: Path, capsys):
        assert main(["list", "--path", str(tmp_path)]) == EXIT_OK
        assert "no translation files" in capsys.readouterr().out


class TestGet:
    def test_prints_translation(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert (
            main(["get", "--path", str(tmp_path), "--lang", "en", "--key", "Привет"]) == EXIT_OK
        )
        assert capsys.readouterr().out == "Hello\n"

    def test_missing_key_falls_back_to_source(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert (
            main(["get", "--path", str(tmp_path), "--lang", "en", "--key", "Нет такого"])
            == EXIT_OK
        )
        assert capsys.readouterr().out == "Нет такого\n"

    def test_missing_language_falls_back_to_source(self, tmp_path: Path, capsys):
        _tree(tmp_path)
        assert (
            main(["get", "--path", str(tmp_path), "--lang", "de", "--key", "Привет"]) == EXIT_OK
        )
        assert capsys.readouterr().out == "Привет\n"

    def test_formats_placeholders(self, tmp_path: Path, capsys):
        (tmp_path / "en.json").write_text(
            json.dumps({"Найдено {0} шт.": "Found {0}"}, ensure_ascii=False), encoding="utf-8"
        )
        assert (
            main(
                [
                    "get",
                    "--path",
                    str(tmp_path),
                    "--lang",
                    "en",
                    "--key",
                    "Найдено {0} шт.",
                    "3",
                ]
            )
            == EXIT_OK
        )
        assert capsys.readouterr().out == "Found 3\n"

    def test_multiple_placeholders(self, tmp_path: Path, capsys):
        (tmp_path / "en.json").write_text(
            json.dumps({"Меняю {0} на {1}": "Replacing {0} with {1}"}, ensure_ascii=False),
            encoding="utf-8",
        )
        assert (
            main(
                [
                    "get",
                    "--path",
                    str(tmp_path),
                    "--lang",
                    "en",
                    "--key",
                    "Меняю {0} на {1}",
                    "old",
                    "new",
                ]
            )
            == EXIT_OK
        )
        assert capsys.readouterr().out == "Replacing old with new\n"

    def test_broken_placeholder_does_not_fail(self, tmp_path: Path, capsys):
        # translation uses {1} but only one argument is given
        (tmp_path / "en.json").write_text(
            json.dumps({"Найдено {0} шт.": "Found {1}"}, ensure_ascii=False), encoding="utf-8"
        )
        assert (
            main(
                [
                    "get",
                    "--path",
                    str(tmp_path),
                    "--lang",
                    "en",
                    "--key",
                    "Найдено {0} шт.",
                    "3",
                ]
            )
            == EXIT_OK
        )
        captured = capsys.readouterr()
        assert "Found {1}" in captured.out
        assert "cannot format" in captured.err

    def test_reordered_placeholders(self, tmp_path: Path, capsys):
        (tmp_path / "en.json").write_text(
            json.dumps({"А {0} Б {1}": "{1} before {0}"}, ensure_ascii=False), encoding="utf-8"
        )
        assert (
            main(
                [
                    "get",
                    "--path",
                    str(tmp_path),
                    "--lang",
                    "en",
                    "--key",
                    "А {0} Б {1}",
                    "one",
                    "two",
                ]
            )
            == EXIT_OK
        )
        assert capsys.readouterr().out == "two before one\n"

    def test_requires_key(self, tmp_path: Path):
        with pytest.raises(SystemExit):
            main(["get", "--path", str(tmp_path)])
