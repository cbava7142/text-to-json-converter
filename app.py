"""FastAPI application import target for ``uvicorn app:app``."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from text_to_json_converter.api import app, create_app  # noqa: E402

__all__ = ["app", "create_app"]
