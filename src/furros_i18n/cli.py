"""
The ``furros-i18n`` command line tool.

Subcommands
-----------
``check``
    Validate a translation tree.  Exit code 0 when everything ships,
    1 when there are errors — drop it straight into CI.
``extract``
    Pull source strings out of Python files; print them or write them
    to a JSON file.
``merge``
    Add newly extracted strings to every language file.
``stats``
    Print a coverage table (``--min-coverage`` to gate on a number).
``convert``
    Migrate a legacy tuple/dict table to JSON files.
``list``
    Show which languages exist in a tree and how many keys each has.
``get``
    Print one translated string (with ``{0}`` formatting) — used by the
    shell tools, which cannot read JSON themselves.

Exit codes
----------
0  success
1  validation / coverage gate failed
2  usage error (bad arguments, unreadable path)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .extractor import extract_strings
from .formats import convert_dict_table, convert_tuple_table, write_tables
from .loader import DEFAULT_LANGUAGES, available_languages, canonical_language, load_translations
from .merger import merge_translations
from .stats import compute_stats
from .validator import validate_translations

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2


# --------------------------------------------------------------------------
# argument parsing
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level parser (exposed for tests)."""
    parser = argparse.ArgumentParser(
        prog="furros-i18n",
        description="Translation tooling for FurrOS: check, extract, merge and convert localisation strings.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
examples:
  furros-i18n check --path src/installer/locales
  furros-i18n stats --path locales --min-coverage 90
  furros-i18n extract --source src/installer --out new-strings.json
  furros-i18n merge --path locales --keys new-strings.json
  furros-i18n convert --input src/installer/i18n.py --format tuple --out locales
""",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    # ---- check ---------------------------------------------------------
    p_check = subparsers.add_parser(
        "check", help="validate translations and exit non-zero on errors"
    )
    p_check.add_argument("--path", type=Path, default=Path("locales"), help="translation tree")
    p_check.add_argument(
        "--languages",
        nargs="+",
        default=None,
        help=f"languages to check (default: {', '.join(DEFAULT_LANGUAGES)})",
    )
    p_check.add_argument("--reference", default=None, help="source-of-truth language")
    p_check.add_argument(
        "--allow-partial",
        action="store_true",
        help="do not fail when a language file is missing",
    )
    p_check.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as errors too",
    )
    p_check.add_argument("-v", "--verbose", action="store_true", help="show warnings and notes")

    # ---- extract -------------------------------------------------------
    p_extract = subparsers.add_parser("extract", help="extract source strings from Python files")
    p_extract.add_argument("--source", type=Path, required=True, help="file or directory to scan")
    p_extract.add_argument("--out", type=Path, default=None, help="write JSON here instead of stdout")
    p_extract.add_argument(
        "--with-keywords",
        action="store_true",
        help='also collect text="..." style keyword arguments',
    )
    p_extract.add_argument(
        "--report",
        action="store_true",
        help="print a per-file summary to stderr",
    )

    # ---- merge ---------------------------------------------------------
    p_merge = subparsers.add_parser("merge", help="add new source strings to every language")
    p_merge.add_argument("--path", type=Path, default=Path("locales"), help="translation tree")
    p_merge.add_argument(
        "--keys",
        type=Path,
        default=None,
        help="JSON file with a list of strings (as produced by extract --out)",
    )
    p_merge.add_argument(
        "--source",
        type=Path,
        default=None,
        help="extract straight from this file/directory instead of --keys",
    )
    p_merge.add_argument("--languages", nargs="+", default=None)
    p_merge.add_argument("--reference", default=None)
    p_merge.add_argument(
        "--policy",
        choices=("empty", "source", "skip"),
        default="empty",
        help="how to fill a new key (default: empty)",
    )
    p_merge.add_argument("--dry-run", action="store_true", help="report only, write nothing")

    # ---- stats ---------------------------------------------------------
    p_stats = subparsers.add_parser("stats", help="print coverage statistics")
    p_stats.add_argument("--path", type=Path, default=Path("locales"))
    p_stats.add_argument("--languages", nargs="+", default=None)
    p_stats.add_argument("--reference", default=None)
    p_stats.add_argument(
        "--min-coverage",
        type=float,
        default=None,
        metavar="PERCENT",
        help="exit non-zero when overall coverage is below this",
    )
    p_stats.add_argument("--json", action="store_true", help="machine-readable output")

    # ---- convert -------------------------------------------------------
    p_convert = subparsers.add_parser("convert", help="migrate a legacy translation table to JSON")
    p_convert.add_argument("--input", type=Path, required=True, help="legacy .py file")
    p_convert.add_argument(
        "--format",
        choices=("auto", "tuple", "dict"),
        default="auto",
        help="source format (default: auto-detect)",
    )
    p_convert.add_argument("--out", type=Path, required=True, help="output directory")
    p_convert.add_argument(
        "--languages",
        nargs="+",
        default=None,
        help="column order (default: ru en pl es for tuple, en pl es for dict)",
    )
    p_convert.add_argument("--dry-run", action="store_true", help="report only, write nothing")

    # ---- list ----------------------------------------------------------
    p_list = subparsers.add_parser("list", help="list languages and key counts")
    p_list.add_argument("--path", type=Path, default=Path("locales"))

    # ---- get -----------------------------------------------------------
    p_get = subparsers.add_parser(
        "get",
        help="print one translated string (for shell scripts)",
        description="Print the translation of KEY for LANG. Extra arguments are applied to the "
        "{0}-style placeholders, so `furros-i18n get --key 'Found {0}' 3` prints 'Found 3'.",
    )
    p_get.add_argument("--path", type=Path, required=True, help="translation tree")
    p_get.add_argument("--lang", default="en", help="language code (default: en)")
    p_get.add_argument("--key", required=True, help="source string to translate")
    p_get.add_argument(
        "args",
        nargs="*",
        help="values for the {0}-style placeholders of the translation",
    )

    return parser


# --------------------------------------------------------------------------
# subcommand implementations
# --------------------------------------------------------------------------
def cmd_check(args: argparse.Namespace) -> int:
    languages = args.languages or DEFAULT_LANGUAGES
    report = validate_translations(
        args.path,
        languages,
        reference=args.reference,
        require_all=not args.allow_partial,
    )
    print(report.render(verbose=args.verbose))
    if not report.ok:
        return EXIT_FAIL
    if args.strict and report.warnings:
        print("strict mode: warnings are treated as errors", file=sys.stderr)
        return EXIT_FAIL
    return EXIT_OK


def cmd_extract(args: argparse.Namespace) -> int:
    if not args.source.exists():
        print(f"error: path not found: {args.source}", file=sys.stderr)
        return EXIT_USAGE

    result = extract_strings(args.source, include_keywords=args.with_keywords)

    for err in result.errors:
        print(f"warning: {err}", file=sys.stderr)

    values = result.constants()
    payload = {
        "source": str(args.source),
        "count": len(values),
        "strings": values,
    }

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"wrote {len(values)} string(s) to {args.out}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))

    if args.report:
        print(f"scanned {result.files_scanned} file(s)", file=sys.stderr)
        for path, items in sorted(result.by_file().items()):
            print(f"  {path}: {len(items)} string(s)", file=sys.stderr)
        dynamic = result.dynamic_calls()
        if dynamic:
            print(f"{len(dynamic)} non-literal call(s) skipped:", file=sys.stderr)
            for item in dynamic:
                print(f"  {item.location()}", file=sys.stderr)

    return EXIT_OK


def cmd_merge(args: argparse.Namespace) -> int:
    if not args.keys and not args.source:
        print("error: provide --keys or --source", file=sys.stderr)
        return EXIT_USAGE

    if args.keys:
        try:
            payload = json.loads(args.keys.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read {args.keys}: {exc}", file=sys.stderr)
            return EXIT_USAGE
        if isinstance(payload, dict):
            keys = payload.get("strings", [])
        else:
            keys = payload
    else:
        extracted = extract_strings(args.source)
        keys = extracted.constants()

    result = merge_translations(
        args.path,
        keys,
        languages=args.languages,
        reference=args.reference,
        policy=args.policy,
        dry_run=args.dry_run,
    )
    prefix = "[dry-run] " if args.dry_run else ""
    print(prefix + result.render())
    return EXIT_OK


def cmd_stats(args: argparse.Namespace) -> int:
    stats = compute_stats(args.path, args.languages, reference=args.reference)

    if args.json:
        payload = {
            "reference": stats.reference,
            "overall_coverage": stats.overall_percent,
            "languages": {
                code: {
                    "total": s.total,
                    "translated": s.translated,
                    "missing": s.missing,
                    "empty": s.empty,
                    "same_as_source": s.same_as_source,
                    "placeholder_issues": s.placeholder_issues,
                    "coverage": s.coverage_percent,
                }
                for code, s in stats.languages.items()
            },
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(stats.render())

    if args.min_coverage is not None and stats.overall_percent < args.min_coverage:
        print(
            f"coverage {stats.overall_percent}% is below the required {args.min_coverage}%",
            file=sys.stderr,
        )
        return EXIT_FAIL
    return EXIT_OK


def cmd_convert(args: argparse.Namespace) -> int:
    from .formats import detect_format

    fmt = args.format
    if fmt == "auto":
        fmt = detect_format(args.input)
        if fmt in ("auto", "unknown"):
            print(f"error: cannot detect format of {args.input}", file=sys.stderr)
            return EXIT_USAGE
        print(f"detected format: {fmt}")

    if fmt == "tuple":
        result = convert_tuple_table(args.input, languages=tuple(args.languages or ("ru", "en", "pl", "es")))
    else:
        result = convert_dict_table(args.input, languages=tuple(args.languages or ("en", "pl", "es")))

    print(f"processed {result.rows} row(s); {len(result.skipped)} skipped")
    for reason in result.skipped:
        print(f"  skipped: {reason}", file=sys.stderr)

    if args.dry_run:
        for lang in sorted(result.tables):
            print(f"[dry-run] {lang}: {len(result.tables[lang])} key(s)")
        return EXIT_OK if result.ok else EXIT_FAIL

    written = write_tables(result.tables, args.out)
    for path in written:
        print(f"wrote {path}")
    return EXIT_OK if result.ok else EXIT_FAIL


def cmd_list(args: argparse.Namespace) -> int:
    langs = available_languages(args.path)
    if not langs:
        print(f"no translation files in {args.path}")
        return EXIT_OK
    for lang in langs:
        table = load_translations(lang, args.path)
        filled = sum(1 for v in table.values() if v.strip())
        print(f"{lang:<6} {len(table):>5} key(s), {filled} filled")
    return EXIT_OK


def cmd_get(args: argparse.Namespace) -> int:
    """Print one translation, optionally formatted with positional arguments.

    Used by the FurrOS shell tools (``furros-update`` and friends) that
    cannot parse JSON themselves: they keep the Russian source string as
    the key, exactly like the Python code does.
    """
    table = load_translations(args.lang, args.path)
    template = table.get(args.key, args.key)

    if not args.args:
        print(template)
        return EXIT_OK

    try:
        print(template.format(*args.args))
    except (IndexError, KeyError, ValueError) as exc:
        # A broken placeholder must not take the caller down: print the
        # untranslated template and say what went wrong on stderr.
        print(template)
        print(f"warning: cannot format {args.key!r}: {exc}", file=sys.stderr)
    return EXIT_OK


# --------------------------------------------------------------------------
# entry point
# --------------------------------------------------------------------------
_COMMANDS = {
    "check": cmd_check,
    "extract": cmd_extract,
    "merge": cmd_merge,
    "stats": cmd_stats,
    "convert": cmd_convert,
    "list": cmd_list,
    "get": cmd_get,
}


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the CLI.  Returns the process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return EXIT_USAGE

    handler = _COMMANDS.get(args.command)
    if handler is None:  # pragma: no cover - argparse guards this
        parser.error(f"unknown command {args.command!r}")

    try:
        return handler(args)
    except KeyboardInterrupt:  # pragma: no cover - interactive
        print("interrupted", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
