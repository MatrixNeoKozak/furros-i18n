# furros-i18n

Translation tooling for [FurrOS](https://furros.xyz): load, validate, extract and check
localization strings.

FurrOS ships in four languages (Russian, English, Polish, Spanish). Strings used to live in
hand-maintained Python tables, which made it easy to forget a language, break a `{0}`
placeholder or ship an empty translation. `furros-i18n` replaces that manual work with
something you can run in CI.

**Standard library only** — no runtime dependencies, so it runs in any build environment.

## Installation

```bash
pip install furros-i18n
```

## Layout

A *translation tree* is a directory with one JSON file per language:

```
locales/
  ru.json   {"Привет": "Привет", "Мир": "Мир"}
  en.json   {"Привет": "Hello", "Мир": "World"}
  pl.json   {"Привет": "Cześć", "Мир": "Świat"}
  es.json   {"Привет": "Hola", "Mundo"}
```

The key is always the source string, so a missing translation is obvious and adding a
language never touches existing files.

## Python API

```python
from pathlib import Path
from furros_i18n import load_translations, validate_translations, compute_stats

# Load one language
ru = load_translations("ru", Path("locales"))

# Validate the whole tree (raises nothing; returns a report)
report = validate_translations(Path("locales"), ["ru", "en", "pl", "es"])
if not report:
    print(report.render())
    raise SystemExit(1)

# Coverage numbers
stats = compute_stats(Path("locales"))
print(stats.render())
```

## CLI

```bash
# Validate — exits 1 when the tree is not shippable
furros-i18n check --path locales --languages ru en pl es

# Show warnings and notes too
furros-i18n check --path locales -v

# Coverage table (gate CI on a number)
furros-i18n stats --path locales --min-coverage 90

# Extract source strings from Python files
furros-i18n extract --source src/installer --out new-strings.json --report

# Add newly extracted strings to every language file
furros-i18n merge --path locales --keys new-strings.json
furros-i18n merge --path locales --source src/installer --dry-run

# Migrate a legacy tuple table to JSON
furros-i18n convert --input src/installer/i18n.py --format tuple --out locales

# What languages exist?
furros-i18n list --path locales

# Print one string (shell tools use this instead of parsing JSON)
furros-i18n get --path locales --lang pl --key "Найдено {0} шт." 3
```

## Checks performed

| Code | Severity | Meaning |
|------|----------|---------|
| `missing-file` | error | a requested language has no file |
| `missing-key` | error | a translation is absent |
| `empty-value` | error | a translation is blank |
| `parse-error` | error | the JSON file is broken |
| `placeholder` | warning | `{0}`/`{name}` drift between source and translation |
| `duplicate-key` | warning | the same key appears twice in one file |
| `same-as-source` | note | translation is identical to the source (glance over it) |

Errors fail the build; warnings do not (unless `--strict`).

## Extract markers

`extract` recognises `tr(...)`, `T(...)`, `_(...)`, `i18n(...)`, `gettext(...)`,
`ngettext(...)`, plus the legacy `_T = [(ru, en, pl, es), ...]` table format. Debug output,
imports and log messages are ignored on purpose. Non-literal arguments such as
`tr(some_variable)` are reported separately so they can be reviewed by hand.

## Development

```bash
python -m venv .venv
.venv/bin/pip install pytest build twine
.venv/bin/python -m pytest
```

## License

MIT
