"""JSON Schema generation and validation helpers."""

from __future__ import annotations

from typing import Any, Mapping

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError


class SchemaValidationError(ValueError):
    """Raised when converted data does not satisfy its JSON Schema."""


def _schema_for(value: Any) -> dict[str, Any]:
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, int):
        return {"type": "integer"}
    if isinstance(value, float):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    if isinstance(value, list):
        if not value:
            return {"type": "array", "items": {}}
        item_schemas = [_schema_for(item) for item in value]
        unique_schemas: list[dict[str, Any]] = []
        for schema in item_schemas:
            if schema not in unique_schemas:
                unique_schemas.append(schema)
        items = unique_schemas[0] if len(unique_schemas) == 1 else {"anyOf": unique_schemas}
        return {"type": "array", "items": items}
    if isinstance(value, dict):
        properties = {key: _schema_for(item) for key, item in value.items()}
        return {
            "type": "object",
            "properties": properties,
            "required": list(value),
            "additionalProperties": False,
        }
    raise TypeError(f"Value of type {type(value).__name__} is not JSON-compatible")


def generate_schema(data: Any) -> dict[str, Any]:
    """Generate a Draft 2020-12 JSON Schema matching the supplied data."""
    schema = _schema_for(data)
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    return schema


def validate_schema(schema: Mapping[str, Any]) -> None:
    """Raise a readable error if the supplied schema is not valid JSON Schema."""
    if not isinstance(schema, Mapping):
        raise TypeError("schema must be a mapping")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise SchemaValidationError(f"Invalid JSON Schema: {exc.message}") from exc


def validate_data(data: Any, schema: Mapping[str, Any]) -> None:
    """Validate data against a JSON Schema, raising readable errors on failure."""
    validate_schema(schema)

    errors = sorted(
        Draft202012Validator(schema).iter_errors(data),
        key=lambda error: tuple(str(part) for part in error.absolute_path),
    )
    if errors:
        details = []
        for error in errors:
            path = ".".join(str(part) for part in error.absolute_path) or "$"
            details.append(f"{path}: {error.message}")
        raise SchemaValidationError("Data does not match schema: " + "; ".join(details))
