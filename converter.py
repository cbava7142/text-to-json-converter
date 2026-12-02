"""Compatibility exports for the Text-to-JSON Converter core."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from text_to_json_converter.core import (  # noqa: E402
    AmbiguousField,
    ConversionError,
    ConversionResult,
    convert_text,
)

__all__ = [
    "AmbiguousField",
    "ConversionError",
    "ConversionResult",
    "convert_text",
]
