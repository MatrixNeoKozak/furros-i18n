# Changelog

All notable changes to `furros-i18n` are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/),
and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.1] — 2026-12-07

### Added

- `furros-i18n get --path DIR --lang L --key "…"` prints one translated
  string and applies `{0}`-style placeholders from the extra arguments.
  Shell tools (`furros-update`, `furros-pacman-hint`, `furros-wallpaper`)
  cannot parse JSON themselves; they now read their messages through this
  command, using the same catalogs and the same Russian source strings as
  the Python code.
- `CHANGELOG.md`.

### Changed

- `get` falls back to the source string when the key or the language file
  is missing, so a partially translated tree never breaks a script.

## [1.0.0] — 2026-12-07

### Added

- Loading and saving of translation trees (`locales/<lang>.json`, source
  string as the key).
- Validation: missing files, missing keys, empty values, placeholder
  drift, duplicate JSON keys, translations identical to the source.
- Extraction of source strings from Python (`tr`, `T`, `_`, `ngettext`,
  legacy `_T` tuple tables, keyword arguments).
- Merging newly extracted strings into every language.
- Coverage statistics with a `--min-coverage` gate for CI.
- Conversion of the legacy tuple/dict tables to JSON.
- `furros-i18n` CLI: `check`, `extract`, `merge`, `stats`, `convert`,
  `list`.
