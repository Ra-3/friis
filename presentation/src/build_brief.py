"""The project brief as a PDF, in the same dress as the documents in docs/pdf.

    uv run --with markdown --with websocket-client python presentation/src/build_brief.py

It borrows scripts/build_pdfs.py (the page's style, Mermaid, headless Chrome) and points
it at presentation/FRIIS_Project_Brief.md, so the brief and the thirteen documents look
alike. Pictures are read from presentation/diagrams.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("builder", ROOT / "scripts" / "build_pdfs.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)

builder.DOCS = [(["presentation/FRIIS_Project_Brief.md"], "FRIIS_Project_Brief.pdf")]
builder.OUT = ROOT / "presentation"
# A picture's address in the brief is relative to the brief, not to docs/.
builder.HEAD = builder.HEAD.replace("{base}", (ROOT / "presentation").as_uri() + "/")
builder.export_architecture = lambda *args, **kwargs: None
builder.export_diagrams_pdf = lambda *args, **kwargs: None

if __name__ == "__main__":
    builder.main()
