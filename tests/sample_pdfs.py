"""Small real PDFs for the upload tests (ADR-018), written by hand: no library to trust.

`pdf(pages)` gives the bytes of a PDF whose pages hold the lines given, in Helvetica.
An empty line leaves a paragraph's gap. The file has a correct cross-reference table,
so a reader takes it as any PDF, and nothing in it but text.
"""

LINES_A_PAGE = 48  # what fits under the top margin at this size


def _escaped(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def pdf(
    pages: list[list[str]], font: str = "Helvetica", table: list[list[str]] | None = None
) -> bytes:
    """`table`: rows of cells, drawn with ruled lines at the foot of the first page."""
    face = f"<< /Type /Font /Subtype /Type1 /BaseFont /{font} >>".encode()
    objects: list[bytes] = [b"", b"", face]
    kids: list[int] = []
    for lines in pages:
        ops = ["BT", "/F1 11 Tf", "14 TL", "72 730 Td"]
        for line in lines:
            if line:
                ops.append(f"({_escaped(line)}) Tj")
            ops.append("T*")
        ops.append("ET")
        if table and not kids:  # the first page only
            for r, row in enumerate(table):
                for c, cell in enumerate(row):
                    x, y = 72 + 180 * c, 300 - 24 * r
                    ops.append(f"{x} {y} 180 24 re S")
                    ops.append(f"BT /F1 10 Tf {x + 5} {y + 8} Td ({_escaped(cell)}) Tj ET")
        stream = "\n".join(ops).encode("latin-1")
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content = len(objects)
        objects.append(
            (
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792]"
                f" /Contents {content} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
            ).encode()
        )
        kids.append(len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    refs = " ".join(f"{kid} 0 R" for kid in kids)
    objects[1] = f"<< /Type /Pages /Kids [{refs}] /Count {len(kids)} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode() + b"0000000000 65535 f \n"
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode()
    out += f"startxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


# A two-page policy with a heading, a first paragraph, bullets and a second paragraph.
POLICY = pdf(
    [
        [
            "Vendor Risk Policy",
            "",
            "1. Scope and purpose",
            "This policy sets how the firm takes on a vendor that holds client data. It applies",
            "to every business unit and to each contract signed after its date.",
            "",
            "The Chief Risk Officer owns this policy and reviews it once a year.",
            "",
            "2. Limits",
            "- A single vendor may hold at most 15% of client records.",
            "- A vendor rated below B is not taken on without the Risk Committee.",
        ],
        [
            "A vendor is reviewed every twelve months, and at once after a breach is reported",
            "by the vendor or by a regulator.",
            "",
            "Page 2",
        ],
    ]
)
