"""Run the Text-to-JSON Converter CLI directly from the project folder."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from text_to_json_converter.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
