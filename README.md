# Text-to-JSON Converter

A Python application for deterministic conversion of structured text into JSON.
It includes a command-line tool, a FastAPI API and a browser UI. Schema-guided
mapping is supported, but no external model or provider is configured or called
unless an application injects its own resolver.

## Install

Requires Python 3.10 or later.

### Zorin OS / Ubuntu

Download the amd64 Debian package from the
[v1.0.0 GitHub release](https://github.com/cbava7142/text-to-json-converter/releases/tag/v1.0.0),
then install it and its dependencies with:

```bash
sudo apt install ./text-to-json-converter_1.0.0_amd64.deb
```

### Python CLI and API

Install the CLI and API directly from this GitHub repository:

```bash
python -m pip install "git+https://github.com/cbava7142/text-to-json-converter.git"
```

The `text-to-json` and `text-to-json-gui` commands will then be available in
your Python environment.

### Snap

Build the Snap from the project root and install the generated package:

```bash
snapcraft
sudo snap install --dangerous ./text-to-json-converter_1.0.0_amd64.snap
```

Once published to the Snap Store, install it with
`sudo snap install text-to-json-converter`.

### Development install

```bash
python -m pip install -e ".[dev]"
```

## Supported input

### Key/value and nested blocks

Use `:` or `=` between a field name and value. Dotted keys and indentation both
create nested objects:

```text
name: Ada Lovelace
age=36
active: true
address:
  city: London
  postal_code: 00123
```

Blank lines and lines beginning with `#` are ignored. Indented list items are
also accepted:

```text
languages:
  - Python
  - JavaScript
scores: [10, 9.5, 8]
```

JSON literals infer integers, floats, booleans and null. Bracketed lists and
comma-separated values infer lists; leading-zero numbers remain strings to
preserve identifiers. `|` preserves newlines in multiline values, while `>`
folds them into spaces:

```text
description: |
  First line
  Second line
```

### Tables and logs

CSV, TSV and Markdown tables with a header row become arrays of objects. Common
timestamped log lines (`timestamp LEVEL message`) become objects with
`timestamp`, `level` and `message` fields.

Malformed rows, duplicate keys, conflicting indentation and conflicting nested
paths produce explicit errors rather than guessed data.

## CLI

Run directly from this folder or use the installed entry point:

```bash
python cli.py input.txt -o output.json --pretty
cat data.txt | python cli.py
text-to-json input.txt --minified
```

Pretty output with two-space indentation is the default. `--minified` emits
compact JSON. `--schema schema.json` maps the parsed or unstructured fields to
the target schema and validates the result. `--schema-out schema.json` writes an
inferred Draft 2020-12 schema. Input defaults to standard input; `-` explicitly
selects standard input. Conversion errors are written to standard error and
return exit code `2`.

Schema mapping first matches field names case-insensitively (including schema
`title` and `x-aliases`), then maps remaining values by position. Positional
mapping is reported as ambiguous. Applications can inject a resolver to
disambiguate or extract values from the original text.

## Web API and UI

Start the app from this folder:

```bash
uvicorn app:app --reload
```

Open <http://127.0.0.1:8000>. The dark-mode single-page interface has raw input
on the left, optional comma-separated target keys, and formatted JSON on the
right, with copy and download controls.

`POST /convert` accepts:

```json
{
  "text": "Name: Ada\nAge: 36",
  "target_keys": ["full_name", "age"]
}
```

Provide either `target_keys` or a JSON Schema in the `schema` property. The
response includes converted data under `json`, an inferred schema under
`schema`, and unresolved decisions under `ambiguities`. Invalid input or
schema mismatches return HTTP `422`. `/api/convert` remains an alias, and
interactive API documentation is available at `/docs`.

## Linux desktop package

The Debian package installs the `text-to-json-gui` desktop launcher, application
menu entry, scalable SVG icon, and CLI command. The GUI starts the API on a
loopback-only free port and opens a dedicated app window using Google Chrome,
Brave, Chromium, or Microsoft Edge when available. Otherwise, it opens the
default browser. The `.deb` declares the Python runtime libraries as package
dependencies and recommends Chromium.

Build the requested amd64 package with:

```bash
./build_deb.sh
sudo apt install ./text-to-json-converter_1.0.0_amd64.deb
```

The build script accepts an optional output path as its first argument. To use
a different Chromium-compatible executable, set `TEXT_TO_JSON_BROWSER` before
launching `text-to-json-gui`.

## Snap package

The strict `core24` Snapcraft project exposes `text-to-json` and
`text-to-json-gui`, with desktop metadata and the app icon in `snap/gui/`.
Build it from the project root with Snapcraft:

```bash
snapcraft
```

Register the snap name and authenticate with the Snap Store before uploading
the generated `.snap` file.

## Inject an ambiguity resolver

Resolvers receive `(field_name, raw_value)` and return a JSON-compatible value,
or `None` when the field remains unresolved. In schema-mapping mode, a resolver
is called for positional mappings and values that cannot be coerced to the
target field type. Missing required fields are also offered with the full
original text. The default CLI and UI use no resolver and make no external calls.

```python
from text_to_json_converter.api import create_app


def resolve_field(key: str, raw_value: str):
    if key == "age":
        return int(raw_value)
    return None


app = create_app(ambiguity_resolver=resolve_field)
```

## Tests

```bash
pytest
```
