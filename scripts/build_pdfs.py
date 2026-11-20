"""Builds docs/pdf/*.pdf from the Markdown docs, with Mermaid diagrams rendered.

First exports the canonical architecture drawing (docs/architecture/index.html) to
docs/architecture/friis-architecture.png, which the docs embed.

Run: uv run --with markdown --with websocket-client python scripts/build_pdfs.py
Needs Google Chrome and network access (Mermaid and fonts load from CDNs).
Fails if any Mermaid diagram does not render.
"""

import base64
import html
import itertools
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import markdown
import websocket

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "pdf"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9333
_ids = itertools.count(1)

DOCS = [
    (["docs/requirements.md"], "FRIIS_Requirements.pdf"),
    (["docs/use-cases.md"], "FRIIS_Use_Case_Specification.pdf"),
    (["docs/memory-strategy.md"], "FRIIS_Memory_Strategy.pdf"),
    (["docs/solution-architecture.md"], "FRIIS_Solution_Architecture.pdf"),
    (["docs/api.md"], "FRIIS_API_Reference.pdf"),
    (["docs/codebase-guide.md"], "FRIIS_Codebase_Guide.pdf"),
    (["docs/component-reference.md"], "FRIIS_Component_Reference.pdf"),
    (["docs/review-log.md"], "FRIIS_Code_Review_Log.pdf"),
    (["docs/testing.md"], "FRIIS_Testing_Framework.pdf"),
    (["docs/smoke-test.md"], "FRIIS_Smoke_Test.pdf"),
    (["docs/mentor-brief-2026-11-06.md"], "FRIIS_Mentor_Brief_2026-11-06.pdf"),
    (["docs/mentor-qa-2026-11-13.md"], "FRIIS_Mentor_QA_2026-11-13.pdf"),
    (["docs/mentor-qa-2026-11-15.md"], "FRIIS_Mentor_Evaluation_2026-11-15.pdf"),
    (["docs/demo-langfuse-tracing.md"], "FRIIS_Demo_Langfuse_Tracing.pdf"),
    (["docs/rag-pipeline.md"], "FRIIS_RAG_Pipeline.pdf"),
    (["docs/prompt-engineering.md"], "FRIIS_Prompt_Engineering.pdf"),
    (["docs/evaluation-datasets-plan.md"], "FRIIS_Evaluation_Datasets_Plan.pdf"),
    (["docs/blueprint.md"], "FRIIS_Blueprint.pdf"),
    (["docs/evaluation-plan.md"], "FRIIS_Evaluation_Plan.pdf"),
    (["docs/FRIIS_Project_Approach_Document.md"], "FRIIS_Project_Approach_Document.pdf"),
    (
        sorted(str(p.relative_to(ROOT)) for p in (ROOT / "docs/adr").glob("ADR-*.md")),
        "FRIIS_ADRs.pdf",
    ),
]

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm; }
:root { --ink:#14212b; --muted:#566572; --rule:#d3dae0; --band:#f1f5f7; --accent:#0b6b76; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font: 10pt/1.5 "Source Sans 3", "Segoe UI", Arial, sans-serif; color: var(--ink); margin: 0; }
h1, h2, h3, h4 { font-family: "Archivo", "Arial Narrow", Arial, sans-serif; font-stretch: 85%; line-height: 1.15; }
h1 { font-size: 26pt; margin: 0 0 4pt; letter-spacing: -0.01em; }
h1 + p { color: var(--muted); font: 600 8.5pt "JetBrains Mono", Menlo, monospace; text-transform: uppercase;
         letter-spacing: 0.06em; border-bottom: 2pt solid var(--ink); padding-bottom: 8pt; margin-bottom: 14pt; }
h2 { font-size: 16pt; margin: 20pt 0 6pt; padding-top: 6pt; border-top: 1pt solid var(--rule); break-after: avoid; }
h3 { font-size: 12.5pt; margin: 14pt 0 4pt; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: var(--accent); text-decoration: none; }
code { font: 8.6pt "JetBrains Mono", Menlo, monospace; background: var(--band); padding: 0 3pt; border-radius: 2pt; }
pre { background: var(--band); border: 0.6pt solid var(--rule); border-radius: 3pt; padding: 7pt 9pt;
      font: 8.2pt/1.4 "JetBrains Mono", Menlo, monospace; white-space: pre-wrap; break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 8.6pt; break-inside: auto; }
tr { break-inside: avoid; }
th { background: var(--ink); color: #fff; text-align: left; font: 600 7.6pt "JetBrains Mono", Menlo, monospace;
     text-transform: uppercase; letter-spacing: 0.04em; padding: 4pt 6pt; }
td { border-bottom: 0.6pt solid var(--rule); padding: 3.5pt 6pt; vertical-align: top; }
tr:nth-child(even) td { background: #f8fafb; }
blockquote { margin: 8pt 0; padding: 6pt 10pt; border-left: 3pt solid var(--accent); background: #eef7f8; }
blockquote p { margin: 0; }
pre.mermaid { background: #fff; border: 0.6pt solid var(--rule); text-align: center; padding: 8pt; white-space: normal; }
pre.mermaid svg { max-width: 100% !important; height: auto; max-height: 235mm; }
.doc + .doc { break-before: page; }
img { max-width: 100%; max-height: 235mm; display: block; margin: 6pt auto; border: 0.6pt solid var(--rule); }
"""

HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<base href="{base}">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@75..100,400..700&family=JetBrains+Mono:wght@400;600&family=Source+Sans+3:wght@400;600&display=swap">
<style>{css}</style></head><body>{body}
<script src="https://cdn.jsdelivr.net/npm/mermaid@11.4.1/dist/mermaid.min.js"></script>
<script>
mermaid.initialize({{ startOnLoad: false, theme: "neutral", securityLevel: "loose",
  flowchart: {{ htmlLabels: true, curve: "basis" }}, themeVariables: {{ fontSize: "13px" }} }});
document.fonts.ready.then(() => mermaid.run()).then(() => {{ window.__done = true; }})
  .catch((e) => {{ window.__error = String(e); window.__done = true; }});
</script></body></html>"""

FENCE = re.compile(r"```mermaid\n(.*?)```", re.S)


def to_html(md_text: str) -> str:
    diagrams: list[str] = []

    def stash(m: re.Match[str]) -> str:
        diagrams.append(m.group(1))
        return f'\n<div class="mmd-{len(diagrams) - 1}"></div>\n'

    body = markdown.markdown(
        FENCE.sub(stash, md_text), extensions=["tables", "fenced_code", "sane_lists", "attr_list"]
    )
    for i, src in enumerate(diagrams):
        body = body.replace(
            f'<div class="mmd-{i}"></div>', f'<pre class="mermaid">{html.escape(src)}</pre>'
        )
    return body


def cdp(ws: websocket.WebSocket, method: str, params: dict | None = None) -> dict:
    msg_id = next(_ids)
    ws.send(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == msg_id:
            if "error" in msg:
                raise RuntimeError(f"{method}: {msg['error']}")
            return msg.get("result", {})


def render(ws: websocket.WebSocket, page: Path, pdf: Path, title: str) -> int:
    cdp(ws, "Page.navigate", {"url": page.as_uri()})
    deadline = time.time() + 40
    while time.time() < deadline:
        state = cdp(
            ws, "Runtime.evaluate", {"expression": "window.__done === true", "returnByValue": True}
        )
        if state["result"].get("value"):
            break
        time.sleep(0.3)
    else:
        raise TimeoutError(f"{page.name}: Mermaid did not finish")
    bad = cdp(
        ws,
        "Runtime.evaluate",
        {
            "expression": "[...document.querySelectorAll('pre.mermaid')].filter(e => /Syntax error|Parse error/.test(e.textContent)).length + (window.__error ? 1 : 0)",
            "returnByValue": True,
        },
    )["result"]["value"]
    footer = (
        '<div style="font:7px Arial,sans-serif;color:#667;width:100%;padding:0 15mm;display:flex;'
        f'justify-content:space-between"><span>{html.escape(title)}</span>'
        '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>'
    )
    result = cdp(
        ws,
        "Page.printToPDF",
        {
            "printBackground": True,
            "preferCSSPageSize": True,
            "displayHeaderFooter": True,
            "headerTemplate": "<div></div>",
            "footerTemplate": footer,
        },
    )
    pdf.write_bytes(base64.b64decode(result["data"]))
    return int(bad)


def _wait_for(ws: websocket.WebSocket, condition: str, timeout_s: float = 30.0) -> None:
    """Wait until `condition` holds and the web fonts have loaded, not a fixed time:
    the Google Fonts stylesheet blocks rendering and is slow on some networks."""
    deadline = time.monotonic() + timeout_s
    expression = f"({condition}) && document.fonts.status === 'loaded'"
    while time.monotonic() < deadline:
        result = cdp(ws, "Runtime.evaluate", {"expression": expression, "returnByValue": True})
        if result["result"].get("value") is True:
            time.sleep(0.3)  # one more layout pass
            return
        time.sleep(0.25)
    raise TimeoutError(f"page not ready after {timeout_s:.0f} s: {condition}")


def export_architecture(ws: websocket.WebSocket) -> None:
    """Screenshot the static architecture drawing at 2x for the Markdown docs."""
    page = ROOT / "docs" / "architecture" / "index.html"
    cdp(
        ws,
        "Emulation.setDeviceMetricsOverride",
        {"width": 1400, "height": 1200, "deviceScaleFactor": 2, "mobile": False},
    )
    cdp(ws, "Page.navigate", {"url": page.as_uri() + "#print"})
    _wait_for(ws, "!!document.querySelector('#print-root svg')")
    box = cdp(
        ws,
        "Runtime.evaluate",
        {
            "expression": """(() => {
        const svg = document.querySelector('#print-root svg');
        const box = document.createElement('div');
        box.style.cssText = 'position:absolute;left:0;top:0;width:1280px;background:#fff';
        svg.style.cssText = 'display:block;width:1280px;height:auto;max-height:none;background:#fff';
        box.appendChild(svg);  // move it (markers move with it), then hide the paged layout
        document.body.prepend(box);
        document.getElementById('print-root').style.display = 'none';
        const r = svg.getBoundingClientRect();
        return JSON.stringify({x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height});
    })()""",
            "returnByValue": True,
        },
    )["result"]["value"]
    clip = dict(json.loads(box), scale=1)
    shot = cdp(
        ws, "Page.captureScreenshot", {"format": "png", "clip": clip, "captureBeyondViewport": True}
    )
    (page.parent / "friis-architecture.png").write_bytes(base64.b64decode(shot["data"]))
    cdp(ws, "Emulation.clearDeviceMetricsOverride")
    print(f"{'architecture/friis-architecture.png':42} OK")


def export_diagrams_pdf(ws: websocket.WebSocket) -> None:
    """Print the architecture page's paged layout (#print) to its A4 landscape PDF."""
    page = ROOT / "docs" / "architecture" / "index.html"
    # A fresh load: export_architecture rearranged the same #print document.
    cdp(ws, "Page.navigate", {"url": "about:blank"})
    cdp(ws, "Page.navigate", {"url": page.as_uri() + "#print"})
    time.sleep(2.5)  # fonts and layout
    result = cdp(ws, "Page.printToPDF", {"printBackground": True, "preferCSSPageSize": True})
    out = page.parent / "FRIIS_Solution_Architecture_Diagrams.pdf"
    out.write_bytes(base64.b64decode(result["data"]))
    print(f"{'architecture/FRIIS_Solution_Architecture_Diagrams.pdf':42} OK")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="friis-pdf-"))
    chrome = subprocess.Popen(
        [
            CHROME,
            "--headless=new",
            f"--remote-debugging-port={PORT}",
            f"--user-data-dir={tmp / 'profile'}",
            "--no-first-run",
            "--disable-gpu",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT"
                )
                target = json.load(urllib.request.urlopen(req))
                break
            except OSError:
                time.sleep(0.2)
        ws = websocket.create_connection(target["webSocketDebuggerUrl"], timeout=60)
        cdp(ws, "Page.enable")
        export_architecture(ws)
        export_diagrams_pdf(ws)
        failures = 0
        for sources, name in DOCS:
            parts = [(ROOT / s).read_text(encoding="utf-8") for s in sources]
            title = re.search(r"^# (.+)$", parts[0], re.M).group(1)
            if len(parts) > 1:
                title = "FRIIS Architecture Decision Records"
            body = "".join(f'<section class="doc">{to_html(p)}</section>' for p in parts)
            page = tmp / (Path(name).stem + ".html")
            page.write_text(
                HEAD.format(
                    title=html.escape(title),
                    base=(ROOT / "docs").as_uri() + "/",
                    css=CSS,
                    body=body,
                ),
                encoding="utf-8",
            )
            bad = render(ws, page, OUT / name, title)
            failures += bad
            print(f"{name:42} {'OK' if not bad else f'{bad} diagram error(s)'}")
        ws.close()
    finally:
        chrome.terminate()
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
