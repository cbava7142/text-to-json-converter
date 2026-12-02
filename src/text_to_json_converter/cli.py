"""Command-line entry point for the text-to-JSON converter."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from .core import ConversionError, convert_text
from .schema import SchemaValidationError, generate_schema


def _read_text(path: str) -> str:
    if path == "-":
        return sys.stdin.read()
    return Path(path).read_text(encoding="utf-8")


def _write_text(path: str | None, text: str) -> None:
    if path is None or path == "-":
        sys.stdout.write(text)
    else:
        Path(path).write_text(text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="text-to-json",
        description="Convert JSON-like text or key/value lines to JSON.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="Input file path, or '-' to read standard input (default).",
    )
    parser.add_argument(
        "-o", "--output", help="Write converted JSON to this file (default: stdout)."
    )
    parser.add_argument(
        "--schema",
        metavar="PATH",
        help="Map input fields to a target JSON Schema and validate the result.",
    )
    parser.add_argument(
        "--schema-out",
        metavar="PATH",
        help="Write a generated JSON Schema to this file.",
    )
    output_format = parser.add_mutually_exclusive_group()
    output_format.add_argument(
        "--pretty",
        dest="pretty",
        action="store_true",
        help="Pretty-print JSON with two-space indentation (the default).",
    )
    output_format.add_argument(
        "--minified",
        dest="pretty",
        action="store_false",
        help="Write compact JSON without extra whitespace.",
    )
    parser.set_defaults(pretty=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.schema_out == "-" and args.output in (None, "-"):
            raise ValueError("JSON output and schema cannot both be written to stdout")
        if (
            args.schema_out
            and args.output
            and args.schema_out != "-"
            and args.output != "-"
            and Path(args.schema_out).resolve() == Path(args.output).resolve()
        ):
            raise ValueError("JSON output and schema must use different files")

        target_schema = None
        if args.schema:
            target_schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
        converted = convert_text(
            _read_text(args.input),
            ambiguity_resolver=None,
            schema=target_schema,
        )

        output = json.dumps(
            converted.data,
            ensure_ascii=False,
            indent=2 if args.pretty else None,
            separators=None if args.pretty else (",", ":"),
            allow_nan=False,
        )
        _write_text(args.output, output + "\n")

        if args.schema_out:
            generated_schema = generate_schema(converted.data)
            schema_text = json.dumps(generated_schema, ensure_ascii=False, indent=2)
            _write_text(args.schema_out, schema_text + "\n")

        for field in converted.ambiguities:
            print(
                f"Warning: {field.key!r} kept as a string ({field.reason})",
                file=sys.stderr,
            )
    except (
        OSError,
        json.JSONDecodeError,
        ConversionError,
        SchemaValidationError,
        TypeError,
        ValueError,
    ) as exc:
        print(f"text-to-json: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
