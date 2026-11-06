"""Write the API contract to docs/openapi.json for review.

    uv run python scripts/export_openapi.py

tests/test_openapi.py fails whenever the running app no longer matches this file,
so every change to the API shows up as a diff of docs/openapi.json in review.
"""

from pathlib import Path

from friis.api.app import openapi_document

OUT = Path(__file__).resolve().parents[1] / "docs" / "openapi.json"

if __name__ == "__main__":
    OUT.write_text(openapi_document(), encoding="utf-8")
    print(f"wrote {OUT.relative_to(OUT.parents[1])}")
