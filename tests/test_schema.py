import pytest

from text_to_json_converter import (
    SchemaValidationError,
    generate_schema,
    validate_data,
)


def test_generates_nested_schema_with_required_properties():
    schema = generate_schema({"name": "Ada", "active": True, "scores": [1, 2]})

    assert schema["$schema"].endswith("/2020-12/schema")
    assert schema["type"] == "object"
    assert schema["required"] == ["name", "active", "scores"]
    assert schema["properties"]["name"] == {"type": "string"}
    assert schema["properties"]["scores"]["items"] == {"type": "integer"}


def test_supports_mixed_array_item_types():
    schema = generate_schema({"values": [1, "two", None]})

    assert schema["properties"]["values"]["items"]["anyOf"] == [
        {"type": "integer"},
        {"type": "string"},
        {"type": "null"},
    ]


def test_validates_data_and_reports_schema_errors():
    schema = generate_schema({"name": "Ada", "age": 36})
    validate_data({"name": "Grace", "age": 40}, schema)

    with pytest.raises(SchemaValidationError, match="age"):
        validate_data({"name": "Grace", "age": "forty"}, schema)
    with pytest.raises(SchemaValidationError, match="Invalid JSON Schema"):
        validate_data({}, {"type": "not-a-json-type"})
