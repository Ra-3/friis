"""The policy documents that ship with FRIIS, as files (ADR-020).

They are the seven PDFs in `data/documents`, in the repository and in every image: what the
corpus is cut from (retrieval/ingest.py), named and shown on the Documents screen. A
person reads the PDF itself there, beside the passages FRIIS took from it.

An uploaded document is not among them. Its file is never kept (ADR-018), so there is none
to show, and nothing here can serve one: a file is picked by its document's ID from the
directory's own listing, and no part of an address is ever a path.
"""

from pathlib import Path

from friis.retrieval.ingest import DOCUMENTS_DIR, doc_id_for


def shipped_files(directory: Path = DOCUMENTS_DIR) -> dict[str, Path]:
    """Each shipped document's PDF, by the document's ID. Only a file named as the corpus
    names its documents ("07_….pdf") is one of them."""
    return {doc_id_for(path): path for path in sorted(directory.glob("[0-9][0-9]_*.pdf"))}
