"""Deterministic parsing and type inference for structured plain text."""

from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping

_KEY_VALUE_LINE = re.compile(r"^\s*([^:=\n]+?)\s*[:=]\s*(.*?)\s*$")
_LEADING_ZERO_NUMBER = re.compile(r"^[+-]?0\d+$")
_LOG_LINE = re.compile(
    r"^\[?(?P<timestamp>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)\]?\s+"
    r"(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL)\s*:?\s+"
    r"(?P<message>.+)$",
    re.IGNORECASE,
)
AmbiguityResolver = Callable[[str, str], Any | None]


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"{value} is not valid JSON")


class ConversionError(ValueError):
    """Raised when the input cannot be converted without guessing."""


@dataclass(frozen=True)
class AmbiguousField:
    """A value deliberately kept as text because its intended type is unclear."""

    key: str
    value: str
    reason: str


@dataclass(frozen=True)
class ConversionResult:
    """Converted JSON-compatible data and any unresolved ambiguities."""

    data: Any
    ambiguities: tuple[AmbiguousField, ...] = ()


def _infer_scalar(value: str) -> Any:
    stripped = value.strip()
    lowered = stripped.casefold()

    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in {"null", "none"}:
        return None

    if _LEADING_ZERO_NUMBER.fullmatch(stripped):
        return stripped

    try:
        parsed = json.loads(stripped, parse_constant=_reject_json_constant)
        return parsed
    except (json.JSONDecodeError, ValueError):
        pass

    list_text = stripped[1:-1] if stripped.startswith("[") and stripped.endswith("]") else stripped
    if "," in list_text:
        try:
            values = next(csv.reader([list_text], skipinitialspace=True))
        except csv.Error:
            return stripped
        if len(values) > 1:
            return [_infer_scalar(item) for item in values]
    return stripped


def _assign_path(target: dict[str, Any], path: str, value: Any) -> None:
    parts = [part.strip() for part in path.split(".")]
    if not all(parts):
        raise ConversionError(f"Invalid empty key segment in {path!r}")

    current = target
    for part in parts[:-1]:
        existing = current.get(part)
        if existing is None:
            current[part] = {}
        elif not isinstance(existing, dict):
            raise ConversionError(f"Conflicting values for key path {path!r}")
        current = current[part]

    leaf = parts[-1]
    if leaf in current:
        raise ConversionError(f"Duplicate or conflicting key {path!r}")
    current[leaf] = value


def _parse_pair(content: str, line_number: int) -> tuple[str, str]:
    match = _KEY_VALUE_LINE.fullmatch(content)
    if match is None:
        raise ConversionError(
            f"Line {line_number} is not a key/value pair: {content!r}"
        )
    key, value = match.groups()
    key = key.strip()
    if not key:
        raise ConversionError(f"Line {line_number} has an empty key")
    return key, value.strip()


def _line_records(text: str) -> tuple[list[str], list[tuple[int, int, str]]]:
    raw_lines = text.expandtabs(4).splitlines()
    records: list[tuple[int, int, str]] = []
    for line_number, raw_line in enumerate(raw_lines, start=1):
        content = raw_line.lstrip()
        if not content or content.startswith("#"):
            continue
        records.append((line_number, len(raw_line) - len(content), content))
    return raw_lines, records


def _block_text(
    raw_lines: list[str],
    records: list[tuple[int, int, str]],
    start: int,
    parent_indent: int,
    style: str,
) -> tuple[str, int]:
    end = start
    while end < len(records) and records[end][1] > parent_indent:
        end += 1
    if end == start:
        return "", end

    first_line = records[start][0] - 1
    next_line = records[end][0] - 1 if end < len(records) else len(raw_lines)
    content_lines = raw_lines[first_line:next_line]
    indents = [
        len(line) - len(line.lstrip())
        for line in content_lines
        if line.strip()
    ]
    base_indent = min(indents, default=parent_indent + 1)
    content = [
        line[base_indent:] if line.strip() else ""
        for line in content_lines
    ]
    value = "\n".join(content)

    if style.startswith(">"):
        paragraphs = value.split("\n\n")
        value = "\n\n".join(" ".join(part.splitlines()) for part in paragraphs)
    if style.endswith("-"):
        value = value.rstrip("\n")
    elif value:
        value = value.rstrip("\n") + "\n"
    return value, end


def _parse_indented_text(text: str) -> Any:
    raw_lines, records = _line_records(text)
    if not records:
        raise ConversionError("Input contains no structured text")

    def parse_block(
        position: int,
        indent: int,
        *,
        allow_sibling_after_list: bool = False,
    ) -> tuple[Any, int]:
        is_list = records[position][2] == "-" or records[position][2].startswith("- ")
        container: Any = [] if is_list else {}
        while position < len(records):
            line_number, current_indent, content = records[position]
            if current_indent < indent:
                break
            if current_indent > indent:
                raise ConversionError(f"Unexpected indentation on line {line_number}")

            next_position = position + 1
            if is_list:
                if not (content == "-" or content.startswith("- ")):
                    if allow_sibling_after_list:
                        break
                    raise ConversionError(
                        f"Cannot mix list and object entries at line {line_number}"
                    )
                item_text = content[1:].strip()
                if not item_text:
                    if next_position < len(records) and records[next_position][1] > indent:
                        item, next_position = parse_block(
                            next_position, records[next_position][1]
                        )
                    else:
                        item = ""
                else:
                    pair = _KEY_VALUE_LINE.fullmatch(item_text)
                    if pair is not None:
                        key = pair.group(1).strip()
                        raw_value = pair.group(2).strip()
                        item = {}
                        if raw_value in {"|", "|-", "|+", ">", ">-", ">+"}:
                            value, next_position = _block_text(
                                raw_lines, records, next_position, indent, raw_value
                            )
                        elif not raw_value and next_position < len(records) and records[
                            next_position
                        ][1] > indent:
                            value, next_position = parse_block(
                                next_position, records[next_position][1]
                            )
                        else:
                            value = _infer_scalar(raw_value)
                        _assign_path(item, key, value)
                        if next_position < len(records) and records[next_position][1] > indent:
                            extra, next_position = parse_block(
                                next_position, records[next_position][1]
                            )
                            if not isinstance(extra, dict):
                                raise ConversionError(
                                    f"List item on line {line_number} cannot contain a scalar child"
                                )
                            for extra_key, extra_value in extra.items():
                                if extra_key in item:
                                    raise ConversionError(
                                        f"Duplicate list-item key {extra_key!r}"
                                    )
                                item[extra_key] = extra_value
                    else:
                        item = _infer_scalar(item_text)
                        if next_position < len(records) and records[next_position][1] > indent:
                            raise ConversionError(
                                f"Scalar list item on line {line_number} has nested fields"
                            )
                container.append(item)
                position = next_position
                continue

            if content == "-" or content.startswith("- "):
                raise ConversionError(
                    f"Cannot mix object and list entries at line {line_number}"
                )
            key, raw_value = _parse_pair(content, line_number)
            if raw_value in {"|", "|-", "|+", ">", ">-", ">+"}:
                value, next_position = _block_text(
                    raw_lines, records, next_position, indent, raw_value
                )
            elif not raw_value:
                if next_position < len(records) and records[next_position][1] > indent:
                    child = records[next_position][2]
                    child_pair = _KEY_VALUE_LINE.fullmatch(child)
                    if child == "-" or child.startswith("- ") or child_pair:
                        value, next_position = parse_block(
                            next_position, records[next_position][1]
                        )
                    else:
                        value, next_position = _block_text(
                            raw_lines, records, next_position, indent, "|-"
                        )
                else:
                    if (
                        next_position < len(records)
                        and records[next_position][1] == indent
                        and (
                            records[next_position][2] == "-"
                            or records[next_position][2].startswith("- ")
                        )
                    ):
                        value, next_position = parse_block(
                            next_position,
                            indent,
                            allow_sibling_after_list=True,
                        )
                    else:
                        value = ""
            else:
                value = _infer_scalar(raw_value)
                if next_position < len(records) and records[next_position][1] > indent:
                    child = records[next_position][2]
                    if _KEY_VALUE_LINE.fullmatch(child) or child == "-" or child.startswith("- "):
                        raise ConversionError(
                            f"Scalar field {key!r} on line {line_number} conflicts with nested fields"
                        )
                    continuation, next_position = _block_text(
                        raw_lines, records, next_position, indent, "|-"
                    )
                    value = f"{value}\n{continuation}".rstrip("\n")
            _assign_path(container, key, value)
            position = next_position

        return container, position

    root, next_position = parse_block(0, records[0][1])
    if next_position != len(records):
        line_number, _, _ = records[next_position]
        raise ConversionError(f"Could not parse line {line_number}")
    return root


def _parse_markdown_table(text: str) -> list[dict[str, Any]] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 3 or not all("|" in line for line in lines):
        return None

    def cells(line: str) -> list[str]:
        return [cell.strip() for cell in line.strip("|").split("|")]

    headers = cells(lines[0])
    separators = cells(lines[1])
    if not headers or len(headers) != len(separators):
        return None
    if not all(re.fullmatch(r":?-{3,}:?", cell) for cell in separators):
        return None
    if any(not header for header in headers) or len(set(headers)) != len(headers):
        raise ConversionError("Table headers must be non-empty and unique")

    rows = []
    for line_number, line in enumerate(lines[2:], start=3):
        row = cells(line)
        if len(row) != len(headers):
            raise ConversionError(f"Table row {line_number} has the wrong number of cells")
        rows.append({key: _infer_scalar(value) for key, value in zip(headers, row)})
    return rows


def _parse_delimited_table(text: str) -> list[dict[str, Any]] | None:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return None
    for delimiter in ("\t", ",", ";"):
        if delimiter not in lines[0]:
            continue
        try:
            rows = list(csv.reader(lines, delimiter=delimiter, skipinitialspace=True))
        except csv.Error:
            continue
        if len(rows) < 2 or len(rows[0]) < 2:
            continue
        if any(len(row) != len(rows[0]) for row in rows):
            continue
        headers = [header.strip() for header in rows[0]]
        if any(":" in header or "=" in header for header in headers):
            continue
        if any(not header for header in headers) or len(set(headers)) != len(headers):
            raise ConversionError("Table headers must be non-empty and unique")
        return [
            {key: _infer_scalar(value) for key, value in zip(headers, row)}
            for row in rows[1:]
        ]
    return None


def _parse_logs(text: str) -> list[dict[str, Any]] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    parsed = []
    for line in lines:
        match = _LOG_LINE.fullmatch(line)
        if match is None:
            return None
        parsed.append(
            {
                "timestamp": match.group("timestamp"),
                "level": match.group("level").upper(),
                "message": match.group("message"),
            }
        )
    return parsed


def _parse_text(text: str) -> tuple[Any, bool]:
    try:
        parsed_json = json.loads(text, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        if text.lstrip().startswith(("{", "[")):
            raise ConversionError(f"Malformed JSON input: {exc}") from exc
    else:
        try:
            json.dumps(parsed_json, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ConversionError(f"Input is not valid JSON data: {exc}") from exc
        return parsed_json, True

    for parser in (_parse_markdown_table, _parse_delimited_table, _parse_logs):
        parsed = parser(text)
        if parsed is not None:
            return parsed, False
    return _parse_indented_text(text), False


def _freeform_source(text: str) -> dict[str, Any] | list[Any]:
    values: dict[str, Any] = {}
    found_labels = False
    for line_number, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        match = _KEY_VALUE_LINE.fullmatch(stripped)
        if match is None:
            match = re.fullmatch(r"(.+?)\s+is\s+(.+)", stripped, re.IGNORECASE)
        if match is not None:
            key, raw_value = (part.strip() for part in match.groups())
            _assign_path(values, key, _infer_scalar(raw_value))
            found_labels = True
    if found_labels:
        return values

    if "\t" in text:
        delimiter = "\t"
    elif "," in text:
        delimiter = ","
    else:
        delimiter = None
    if delimiter is not None:
        rows = list(csv.reader(text.splitlines(), delimiter=delimiter, skipinitialspace=True))
        return [_infer_scalar(value) for row in rows for value in row if value.strip()]
    return [_infer_scalar(line.strip()) for line in text.splitlines() if line.strip()]


def _normalize_field(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def _coerce_for_schema(value: Any, schema: Mapping[str, Any]) -> Any:
    expected = schema.get("type")
    if isinstance(expected, list):
        for candidate in expected:
            try:
                return _coerce_for_schema(value, {**schema, "type": candidate})
            except ValueError:
                continue
        raise ValueError(f"value cannot be converted to any of {expected}")
    if expected is None:
        return value

    if expected == "string":
        if isinstance(value, (dict, list)):
            raise ValueError("structured value cannot be coerced to string")
        return str(value)
    if expected == "integer":
        if isinstance(value, bool):
            raise ValueError("boolean is not an integer field")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
            return int(value)
        raise ValueError("value is not an integer")
    if expected == "number":
        if isinstance(value, bool):
            raise ValueError("boolean is not a number field")
        if isinstance(value, (int, float)):
            number = float(value)
        elif isinstance(value, str):
            number = float(value.strip())
        else:
            raise ValueError("value is not a number")
        if not math.isfinite(number):
            raise ValueError("value is not a finite number")
        return number
    if expected == "boolean":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            lowered = value.strip().casefold()
            if lowered in {"true", "yes", "1"}:
                return True
            if lowered in {"false", "no", "0"}:
                return False
        if value in (0, 1):
            return bool(value)
        raise ValueError("value is not a boolean")
    if expected == "null":
        if value is None or (
            isinstance(value, str) and value.strip().casefold() in {"", "null", "none"}
        ):
            return None
        raise ValueError("value is not null")
    if expected == "array":
        items = value if isinstance(value, list) else [value]
        item_schema = schema.get("items", {})
        return [_coerce_for_schema(item, item_schema) for item in items]
    if expected == "object" and isinstance(value, dict):
        properties = schema.get("properties", {})
        return {
            key: _coerce_for_schema(item, properties.get(key, {}))
            for key, item in value.items()
        }
    return value


def _map_to_schema(
    source: Any,
    text: str,
    schema: Mapping[str, Any],
    resolver: AmbiguityResolver | None,
    ambiguities: list[AmbiguousField],
) -> Any:
    properties = schema.get("properties")
    if schema.get("type") != "object" or not isinstance(properties, Mapping):
        return _coerce_for_schema(source, schema)

    if isinstance(source, dict):
        source_items = list(source.items())
    elif isinstance(source, list):
        source_items = list(enumerate(source))
    else:
        source_items = [(0, source)]
    mapped: dict[str, Any] = {}
    used_source: set[int] = set()

    for target_key, target_spec in properties.items():
        target_spec = target_spec if isinstance(target_spec, Mapping) else {}
        target_norm = _normalize_field(str(target_key))
        aliases = [target_key, target_spec.get("title", "")]
        aliases.extend(target_spec.get("x-aliases", []))
        normalized_aliases = {
            _normalize_field(str(alias)) for alias in aliases if alias
        }
        match_index = next(
            (
                index
                for index, (source_key, _) in enumerate(source_items)
                if index not in used_source
                and _normalize_field(str(source_key)) in normalized_aliases
            ),
            None,
        )
        ambiguous_match = False
        if match_index is None:
            match_index = next(
                (index for index in range(len(source_items)) if index not in used_source),
                None,
            )
            ambiguous_match = match_index is not None

        if match_index is None:
            if target_key in schema.get("required", ()) and resolver is not None:
                resolved = resolver(str(target_key), text)
                if resolved is not None:
                    mapped[target_key] = _coerce_for_schema(resolved, target_spec)
                    continue
            if target_key in schema.get("required", ()):
                ambiguities.append(
                    AmbiguousField(
                        key=str(target_key),
                        value="",
                        reason="No source field could be confidently mapped.",
                    )
                )
            continue

        used_source.add(match_index)
        source_key, raw_value = source_items[match_index]
        if ambiguous_match:
            replacement = resolver(str(target_key), str(raw_value)) if resolver else None
            if replacement is not None:
                raw_value = replacement
            else:
                ambiguities.append(
                    AmbiguousField(
                        key=str(target_key),
                        value=str(raw_value),
                        reason=f"Source field {source_key!r} was mapped by position.",
                    )
                )
        try:
            mapped[target_key] = _coerce_for_schema(raw_value, target_spec)
        except (TypeError, ValueError) as exc:
            replacement = resolver(str(target_key), str(raw_value)) if resolver else None
            if replacement is None:
                ambiguities.append(
                    AmbiguousField(
                        key=str(target_key),
                        value=str(raw_value),
                        reason=f"Value could not be inferred for the target schema: {exc}",
                    )
                )
                mapped[target_key] = raw_value
            else:
                mapped[target_key] = _coerce_for_schema(replacement, target_spec)

    if isinstance(source, dict):
        for index, (key, value) in enumerate(source_items):
            if index not in used_source:
                ambiguities.append(
                    AmbiguousField(
                        key=str(key),
                        value=str(value),
                        reason="Source field is not represented in the target schema.",
                    )
                )
    return mapped


def convert_text(
    text: str,
    *,
    ambiguity_resolver: AmbiguityResolver | None = None,
    schema: Mapping[str, Any] | None = None,
) -> ConversionResult:
    """Convert structured text to JSON-compatible data, optionally using a schema.

    Supports JSON, key/value lines, indentation-based objects and lists, CSV/TSV
    and Markdown tables, and common timestamped log lines. A target object schema
    maps exact/aliased fields first and otherwise maps fields by source order;
    positional or failed inference can be delegated to an injected resolver.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if not text.strip():
        raise ConversionError("Input is empty")
    if schema is not None:
        from .schema import validate_schema

        validate_schema(schema)

    try:
        parsed, is_json_input = _parse_text(text)
    except ConversionError:
        if schema is None or text.lstrip().startswith(("{", "[")):
            raise
        parsed = _freeform_source(text)
        is_json_input = False

    ambiguities: list[AmbiguousField] = []
    if schema is not None:
        from .schema import validate_data

        try:
            result = _map_to_schema(
                parsed, text, schema, ambiguity_resolver, ambiguities
            )
            json.dumps(result, allow_nan=False)
            validate_data(result, schema)
        except (TypeError, ValueError) as exc:
            from .schema import SchemaValidationError

            if isinstance(exc, SchemaValidationError):
                raise
            raise ConversionError(f"Could not map input to schema: {exc}") from exc
        return ConversionResult(data=result, ambiguities=tuple(ambiguities))

    result = parsed

    def resolve_nested(value: Any, path: str = "") -> Any:
        if isinstance(value, dict):
            return {
                key: resolve_nested(item, f"{path}.{key}" if path else str(key))
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [
                resolve_nested(item, f"{path}[{index}]")
                for index, item in enumerate(value)
            ]
        if (
            not is_json_input
            and isinstance(value, str)
            and _LEADING_ZERO_NUMBER.fullmatch(value)
        ):
            replacement = (
                ambiguity_resolver(path, value) if ambiguity_resolver else None
            )
            if replacement is not None:
                return replacement
            ambiguities.append(
                AmbiguousField(
                    key=path,
                    value=value,
                    reason="Leading zeros may indicate an identifier or a number.",
                )
            )
        return value

    result = resolve_nested(result)
    try:
        json.dumps(result, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ConversionError(f"Resolver returned a non-JSON value: {exc}") from exc
    return ConversionResult(data=result, ambiguities=tuple(ambiguities))
