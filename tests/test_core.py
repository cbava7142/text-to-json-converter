import pytest

from text_to_json_converter import ConversionError, convert_text


def test_converts_key_value_pairs_and_infers_types():
    result = convert_text(
        "# profile\nname: Ada Lovelace\nage=36\nactive: true\n"
        "address.city: London\nempty:\n"
    )

    assert result.data == {
        "name": "Ada Lovelace",
        "age": 36,
        "active": True,
        "address": {"city": "London"},
        "empty": "",
    }
    assert result.ambiguities == ()


def test_parses_nested_indentation_lists_and_inferred_scalars():
    result = convert_text(
        "profile:\n"
        "  name: Ada Lovelace\n"
        "  active: TRUE\n"
        "  score: 9.5\n"
        "languages:\n"
        "  - Python\n"
        "  - JavaScript\n"
        "tags: alpha, beta\n"
        "missing: null\n"
    )

    assert result.data == {
        "profile": {"name": "Ada Lovelace", "active": True, "score": 9.5},
        "languages": ["Python", "JavaScript"],
        "tags": ["alpha", "beta"],
        "missing": None,
    }


def test_parses_multiline_special_characters_tables_and_logs():
    multiline = convert_text(
        'message: "https://example.test/?q=a:b=c"\n'
        "description: |\n"
        "  First line\n"
        "  Second line\n"
    )
    assert multiline.data == {
        "message": "https://example.test/?q=a:b=c",
        "description": "First line\nSecond line\n",
    }

    table = convert_text("name,age\nAda,36\nGrace,85")
    assert table.data == [{"name": "Ada", "age": 36}, {"name": "Grace", "age": 85}]

    logs = convert_text(
        "2025-03-01T10:00:00Z INFO Service started\n"
        "2025-03-01 10:00:01 ERROR Disk full"
    )
    assert logs.data[0] == {
        "timestamp": "2025-03-01T10:00:00Z",
        "level": "INFO",
        "message": "Service started",
    }
    assert logs.data[1]["level"] == "ERROR"


def test_parses_markdown_tables_and_root_lists():
    table = convert_text("| name | age |\n| --- | ---: |\n| Ada | 36 |")
    assert table.data == [{"name": "Ada", "age": 36}]
    assert convert_text("- one\n- 2\n- false").data == ["one", 2, False]


@pytest.mark.parametrize(
    "text",
    [
        "services:\n\n- auth\n- billing",
        "services:\n  - auth\n  - billing",
    ],
)
def test_empty_key_followed_by_list_items_becomes_list(text):
    assert convert_text(text).data == {"services": ["auth", "billing"]}


def test_rejects_mixed_list_and_key_value_entries_in_indented_block():
    with pytest.raises(ConversionError, match="Cannot mix list and object"):
        convert_text("services:\n  - auth\n  billing: enabled")


def test_preserves_leading_zero_values_and_reports_ambiguity():
    result = convert_text("account: 001234")

    assert result.data == {"account": "001234"}
    assert result.ambiguities[0].key == "account"
    assert "Leading zeros" in result.ambiguities[0].reason
    assert convert_text('{"account": "001234"}').ambiguities == ()


def test_resolver_can_resolve_ambiguous_values():
    calls = []

    def resolver(key, value):
        calls.append((key, value))
        return int(value)

    result = convert_text("account: 001234", ambiguity_resolver=resolver)

    assert result.data == {"account": 1234}
    assert result.ambiguities == ()
    assert calls == [("account", "001234")]


def test_json_input_is_preserved_and_non_json_scalar_stays_a_string():
    assert convert_text('{"score": 1.5, "tags": ["a", "b"]}').data == {
        "score": 1.5,
        "tags": ["a", "b"],
    }
    assert convert_text("score: NaN").data == {"score": "NaN"}
    with pytest.raises(ConversionError):
        convert_text("NaN")


@pytest.mark.parametrize(
    "text",
    ["", "not a pair", "name: Ada\nname: Grace", "a: 1\na.b: 2", ".a: 1"],
)
def test_rejects_empty_malformed_or_conflicting_input(text):
    with pytest.raises(ConversionError):
        convert_text(text)


def test_rejects_malformed_json_instead_of_treating_it_as_key_value_text():
    with pytest.raises(ConversionError, match="Malformed JSON"):
        convert_text('{"name": "Ada",}')


def test_rejects_non_json_resolver_values():
    with pytest.raises(ConversionError, match="non-JSON"):
        convert_text("code: 001", ambiguity_resolver=lambda key, value: object())


def test_schema_guides_field_mapping_and_type_coercion():
    schema = {
        "type": "object",
        "properties": {
            "full_name": {"type": "string", "title": "Name"},
            "age": {"type": "integer"},
        },
        "required": ["full_name", "age"],
        "additionalProperties": False,
    }

    result = convert_text("name: Ada\nAGE: 36", schema=schema)

    assert result.data == {"full_name": "Ada", "age": 36}
    assert result.ambiguities == ()


def test_schema_maps_nested_objects():
    schema = {
        "type": "object",
        "properties": {
            "profile": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "age": {"type": "integer"},
                },
                "required": ["name", "age"],
            }
        },
        "required": ["profile"],
    }

    result = convert_text("profile:\n  name: Ada\n  age: 36", schema=schema)

    assert result.data == {"profile": {"name": "Ada", "age": 36}}


def test_schema_mapping_invokes_injected_ambiguity_resolver():
    calls = []

    def resolver(key, value):
        calls.append((key, value))
        if key == "first_name":
            return value.upper()
        return None

    result = convert_text(
        "Name: Ada\nage: 36",
        schema={
            "type": "object",
            "properties": {
                "first_name": {"type": "string"},
                "age": {"type": "integer"},
            },
            "required": ["first_name", "age"],
        },
        ambiguity_resolver=resolver,
    )

    assert result.data == {"first_name": "ADA", "age": 36}
    assert calls == [("first_name", "Ada")]
    assert result.ambiguities == ()


def test_schema_maps_unstructured_delimited_text_positionally():
    result = convert_text(
        "Ada Lovelace, 36, true",
        schema={
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "age": {"type": "integer"},
                "active": {"type": "boolean"},
            },
            "required": ["name", "age", "active"],
        },
    )

    assert result.data == {"name": "Ada Lovelace", "age": 36, "active": True}
    assert len(result.ambiguities) == 3
