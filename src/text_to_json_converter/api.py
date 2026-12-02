"""FastAPI application and minimal browser interface."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .core import AmbiguityResolver, ConversionError, convert_text
from .schema import SchemaValidationError, generate_schema

_INDEX_HTML = """<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Text to JSON Converter</title>
    <style>
      :root { color-scheme: dark; font: 16px system-ui, sans-serif; background: #0d1117; color: #e6edf3; }
      * { box-sizing: border-box; }
      body { margin: 0; min-height: 100vh; }
      main { max-width: 1440px; margin: 0 auto; padding: 2rem; }
      h1 { margin: 0 0 .4rem; }
      .muted, label { color: #8b949e; }
      .workspace { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 1rem; margin-top: 1.5rem; }
      .panel { min-width: 0; padding: 1rem; border: 1px solid #30363d; border-radius: 10px; background: #161b22; }
      textarea, pre { width: 100%; color: #e6edf3; background: #0d1117; border: 1px solid #30363d; border-radius: 6px; }
      textarea { min-height: 280px; padding: .85rem; resize: vertical; font: 14px ui-monospace, monospace; }
      #target-keys { min-height: 72px; margin-top: .45rem; }
      pre { min-height: 280px; max-height: 65vh; overflow: auto; padding: .85rem; white-space: pre-wrap; overflow-wrap: anywhere; }
      button { padding: .55rem .85rem; color: #f0f6fc; border: 1px solid #3d444d; border-radius: 6px; background: #21262d; cursor: pointer; }
      button:hover { background: #30363d; }
      .primary { background: #238636; border-color: #238636; }
      .primary:hover { background: #2ea043; }
      .actions { display: flex; gap: .6rem; margin-top: .75rem; }
      .error { color: #ff7b72; }
      @media (max-width: 760px) { main { padding: 1rem; } .workspace { grid-template-columns: 1fr; } }
    </style>
  </head>
  <body>
    <main>
      <h1>Text to JSON Converter</h1>
      <p class="muted">Convert key/value text, nested blocks, tables, logs, and JSON. Add target keys to guide mapping.</p>
      <div class="workspace">
        <section class="panel" aria-label="Input">
          <label for="source">Raw text</label>
          <textarea id="source" placeholder="name: Ada Lovelace&#10;age: 36&#10;active: true"></textarea>
          <label for="target-keys">Optional target keys (comma-separated)</label>
          <textarea id="target-keys" placeholder="full_name, age, active"></textarea>
          <div class="actions">
            <button id="convert" class="primary" type="button">Convert</button>
          </div>
        </section>
        <section class="panel" aria-label="Output">
          <label for="output">Formatted JSON</label>
          <pre id="output" aria-live="polite"></pre>
          <div class="actions">
            <button id="copy" type="button">Copy JSON</button>
            <button id="download" type="button">Download JSON</button>
          </div>
          <p id="status" role="status" class="muted"></p>
        </section>
      </div>
    </main>
    <script>
      const source = document.querySelector("#source");
      const targetKeys = document.querySelector("#target-keys");
      const output = document.querySelector("#output");
      const status = document.querySelector("#status");
      document.querySelector("#convert").addEventListener("click", async () => {
        status.textContent = "";
        status.className = "";
        try {
          const keys = targetKeys.value.split(",").map(key => key.trim()).filter(Boolean);
          const response = await fetch("/convert", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: source.value, target_keys: keys })
          });
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || "Conversion failed");
          output.textContent = JSON.stringify(result.json, null, 2);
          status.textContent = result.ambiguities.length
            ? "Converted with fields that may need review."
            : "Conversion complete.";
        } catch (error) {
          output.textContent = "";
          status.className = "error";
          status.textContent = error.message;
        }
      });
      document.querySelector("#copy").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(output.textContent);
          status.className = "muted";
          status.textContent = "JSON copied.";
        } catch (error) {
          status.className = "error";
          status.textContent = "Clipboard access failed: " + error.message;
        }
      });
      document.querySelector("#download").addEventListener("click", () => {
        const blob = new Blob([output.textContent], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "converted.json";
        link.click();
        URL.revokeObjectURL(url);
      });
    </script>
  </body>
</html>
"""


class ConversionRequest(BaseModel):
    text: str = Field(min_length=1)
    schema_: dict[str, Any] | None = Field(default=None, alias="schema")
    target_keys: list[str] | None = None


def create_app(
    *,
    ambiguity_resolver: AmbiguityResolver | None = None,
) -> FastAPI:
    """Create the app, optionally injecting a resolver for ambiguous values."""
    app = FastAPI(title="Text-to-JSON Converter", version="1.0.0")
    app.state.ambiguity_resolver = ambiguity_resolver

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _INDEX_HTML

    @app.post("/convert")
    @app.post("/api/convert", include_in_schema=False)
    def convert(request: ConversionRequest) -> dict[str, Any]:
        try:
            if request.schema_ is not None and request.target_keys:
                raise ConversionError("Provide either schema or target_keys, not both")
            target_schema = request.schema_
            if request.target_keys:
                if any(not key.strip() for key in request.target_keys):
                    raise ConversionError("target_keys cannot contain empty names")
                if len(set(request.target_keys)) != len(request.target_keys):
                    raise ConversionError("target_keys must be unique")
                target_schema = {
                    "type": "object",
                    "properties": {key: {} for key in request.target_keys},
                    "required": request.target_keys,
                    "additionalProperties": False,
                }
            result = convert_text(
                request.text,
                ambiguity_resolver=app.state.ambiguity_resolver,
                schema=target_schema,
            )
            generated_schema = generate_schema(result.data)
        except (ConversionError, SchemaValidationError, TypeError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        return {
            "json": result.data,
            "schema": generated_schema,
            "ambiguities": [
                {
                    "key": item.key,
                    "value": item.value,
                    "reason": item.reason,
                }
                for item in result.ambiguities
            ],
        }

    return app


app = create_app()
