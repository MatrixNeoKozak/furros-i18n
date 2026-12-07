"""Tests for :mod:`furros_i18n.placeholders`."""

from furros_i18n.placeholders import check_placeholders, placeholder_tokens


class TestPlaceholderTokens:
    def test_auto_numbered(self):
        assert placeholder_tokens("{0} из {1}") == {"0": "", "1": ""}

    def test_named(self):
        assert placeholder_tokens("{name}") == {"name": ""}

    def test_no_placeholders(self):
        assert placeholder_tokens("plain text") == {}

    def test_escaped_braces_ignored(self):
        assert placeholder_tokens("{{literal}}") == {}

    def test_conversion_spec_captured(self):
        assert placeholder_tokens("{size:.2f}") == {"size": ".2f"}

    def test_format_spec_captured(self):
        assert placeholder_tokens("{value:>8}") == {"value": ">8"}

    def test_repr_conversion(self):
        assert placeholder_tokens("{path!r}") == {"path": "r"}

    def test_mixed(self):
        tokens = placeholder_tokens("{0} and {name!s}")
        assert tokens == {"0": "", "name": "s"}

    def test_auto_index_counting(self):
        # Two auto-numbered fields get 0 and 1.
        tokens = placeholder_tokens("{} then {}")
        assert set(tokens) == {"0", "1"}


class TestCheckPlaceholders:
    def test_matching_passes(self):
        assert check_placeholders("{0} шт.", "{0} шт.") == []

    def test_matching_named_passes(self):
        assert check_placeholders("{n} снимков", "{n} snapshotów") == []

    def test_missing_placeholder_detected(self):
        mismatches = check_placeholders("{0} шт.", "шт.")
        assert len(mismatches) == 1
        assert mismatches[0].missing == {"0"}

    def test_unexpected_placeholder_detected(self):
        mismatches = check_placeholders("шт.", "{0} шт.")
        assert len(mismatches) == 1
        assert mismatches[0].unexpected == {"0"}

    def test_reorder_is_fine(self):
        assert check_placeholders("{0} and {1}", "{1} i {0}") == []

    def test_spec_difference_detected(self):
        mismatches = check_placeholders("{0:d} items", "{0} items")
        assert len(mismatches) == 1
        assert mismatches[0].spec_differences == ["0"]

    def test_no_placeholders_on_either_side(self):
        assert check_placeholders("hello", "cześć") == []

    def test_describe_mentions_missing(self):
        mismatches = check_placeholders("{0} шт.", "шт.")
        text = mismatches[0].describe()
        assert "missing" in text
        assert "{0}" in text

    def test_describe_mentions_unexpected(self):
        mismatches = check_placeholders("шт.", "{0} шт.")
        assert "unexpected" in mismatches[0].describe()

    def test_str_equals_describe(self):
        mismatches = check_placeholders("{0}", "")
        assert str(mismatches[0]) == mismatches[0].describe()

    def test_has_problem_property(self):
        assert check_placeholders("{0}", "")[0].has_problem is True

    def test_real_furros_string(self):
        source = "{0}: слишком мало, нужно хотя бы 2 ГБ"
        good = "{0}: too little, at least 2 GB is needed"
        bad = "too little, at least 2 GB is needed"
        assert check_placeholders(source, good) == []
        assert len(check_placeholders(source, bad)) == 1
