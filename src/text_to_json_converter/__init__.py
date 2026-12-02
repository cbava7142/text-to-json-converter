"""Convert structured text to JSON and JSON Schema."""

from .core import (
    AmbiguousField,
    ConversionError,
    ConversionResult,
    convert_text,
)
from .schema import SchemaValidationError, generate_schema, validate_data

__all__ = [
    "AmbiguousField",
    "ConversionError",
    "ConversionResult",
    "SchemaValidationError",
    "convert_text",
    "generate_schema",
    "validate_data",
]
