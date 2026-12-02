import json

from text_to_json_converter.cli import main


def test_cli_reads_stdin_and_writes_json_and_schema(tmp_path, monkeypatch, capsys):
    schema_path = tmp_path / "schema.json"
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("name: Ada\nage: 36"))

    assert main(["--schema-out", str(schema_path)]) == 0
    result = json.loads(capsys.readouterr().out)

    assert result == {"name": "Ada", "age": 36}
    assert json.loads(schema_path.read_text())["properties"]["age"] == {
        "type": "integer"
    }


def test_cli_reports_validation_errors(tmp_path, monkeypatch, capsys):
    schema_path = tmp_path / "schema.json"
    schema_path.write_text('{"type": "object", "required": ["missing"]}')
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO("name: Ada"))

    assert main(["--schema", str(schema_path)]) == 2
    assert "does not match schema" in capsys.readouterr().err


def test_cli_rejects_colliding_output_destinations(capsys):
    assert main(["--schema-out", "-"]) == 2
    assert "both be written to stdout" in capsys.readouterr().err


def test_cli_supports_file_input_pretty_and_minified_output(tmp_path):
    source_path = tmp_path / "input.txt"
    output_path = tmp_path / "output.json"
    source_path.write_text("name: Ada\nage: 36", encoding="utf-8")

    assert main([str(source_path), "-o", str(output_path), "--pretty"]) == 0
    pretty_output = output_path.read_text(encoding="utf-8")
    assert "\n  \"name\"" in pretty_output
    assert json.loads(pretty_output) == {"name": "Ada", "age": 36}

    assert main([str(source_path), "-o", str(output_path), "--minified"]) == 0
    minified_output = output_path.read_text(encoding="utf-8")
    assert minified_output == '{"name":"Ada","age":36}\n'


def test_cli_schema_maps_unstructured_fields(tmp_path):
    schema_path = tmp_path / "target-schema.json"
    source_path = tmp_path / "input.txt"
    output_path = tmp_path / "output.json"
    schema_path.write_text(
        json.dumps(
            {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "age": {"type": "integer"},
                },
                "required": ["name", "age"],
            }
        ),
        encoding="utf-8",
    )
    source_path.write_text("Ada Lovelace, 36", encoding="utf-8")

    assert main(
        [
            str(source_path),
            "-o",
            str(output_path),
            "--schema",
            str(schema_path),
            "--minified",
        ]
    ) == 0
    assert json.loads(output_path.read_text(encoding="utf-8")) == {
        "name": "Ada Lovelace",
        "age": 36,
    }
