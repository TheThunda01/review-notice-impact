"""Run from a checkout with python -m notice_impact."""

import argparse
import csv
from pathlib import Path
import sys

from .exports import compare, dump
from .inputs import FORMATS, load, pin
from .render import render


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Trace publication updates to local evidence records offline."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("validate", "Check source bytes, dates, identifiers and index relationships."),
        ("compare", "Write a new local comparison directory."),
        ("render", "Verify comparison files and create a static worklist."),
        ("manifest", "Print candidate pins for two locally saved source files."),
    ):
        action = commands.add_parser(name, help=help_text)
        action.add_argument("directory", type=Path)
        if name == "compare":
            action.add_argument("--output", type=Path, required=True)
        if name == "manifest":
            action.add_argument("--earlier-date", required=True)
            action.add_argument("--later-date", required=True)
            action.add_argument("--index-format", choices=FORMATS, default="generic")
            action.add_argument("--synthetic", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "manifest":
            info = pin(
                args.directory,
                (args.earlier_date, args.later_date),
                args.index_format,
                args.synthetic,
            )
        elif args.command == "validate":
            info = load(args.directory).diagnostics()
        elif args.command == "compare":
            info = compare(args.directory, args.output)
        else:
            render(args.directory)
            print("Created worklist.html in the comparison directory.")
            return 0
        print(dump(info), end="")
        if info.get("source_unavailable") or info.get("status") == "source_unavailable":
            print("Source unavailable. No comparison was inferred.", file=sys.stderr)
            return 3
    except FileExistsError:
        print("Output exists. Use a fresh directory and preserve previous work.", file=sys.stderr)
        return 2
    except UnicodeError:
        print("Input must be valid UTF-8.", file=sys.stderr)
        return 2
    except (csv.Error, ValueError) as error:
        print(f"Validation failed. {error}", file=sys.stderr)
        return 2
    except (KeyError, TypeError, AttributeError, OSError):
        print(
            "Cannot read or write the required files. Check paths, schemas and permissions.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
