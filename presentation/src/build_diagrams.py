"""The presentation's diagrams, drawn as SVG and saved beside a PNG of each.

    uv run python presentation/src/build_diagrams.py

Six pictures, 1920 by 1080, for the slides and the project brief: the architecture, the
user flow, the backend wiring of one question, the multi-agent orchestration, the RAG
pipeline, and what one question looks like in Langfuse. Cobalt is what code does and
violet what GPT-5 Mini does, as in the product. Each PNG is rendered by headless Chrome
at twice the size, so it stays sharp on a projector.

Every name and figure here is taken from the repository (config/agents.yaml,
config/policy_limits.yaml, the code's own function names): change it there first.

An agent is named by what it does (Planner, Supervisor, Verifier), and its ID (A1 to A8)
is a small tag in the corner of its box, once in a picture. The IDs were not given in the
order of a run (A2 plans before A1 supervises), so a row of "A2, A1, A8, A7" read as a
muddle to an audience; the names carry the picture, and the tags tie it to the code, the
product's screens and Langfuse, which show the IDs. Boxes that belong together stand in
a titled frame (`group`).
"""

from __future__ import annotations

import html
import subprocess
import tempfile
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "diagrams"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W, H = 1920, 1080
TOP = (
    112  # the heading's height: left out of the picture a slide uses, which has a title of its own
)
INK, INK2, INK3 = "#0B1220", "#374159", "#5D6883"
LINE, BAND, BAND_LINE, GROUP_LINE = "#8A96B0", "#F6F8FC", "#D5DCEA", "#BCC6DB"
FONT = "'Helvetica Neue', Helvetica, Arial, sans-serif"
MONO = "Menlo, 'SF Mono', Consolas, monospace"
# fill, edge: cobalt is code, violet the model; green, amber and red say how it ended
TONES = {
    "code": ("#E8EDFF", "#2548E8"),
    "model": ("#F0EAFF", "#6B3FE0"),
    "ok": ("#E3F6EE", "#0A7A52"),
    "warn": ("#FFF3DC", "#B26A00"),
    "bad": ("#FDECEB", "#C2302A"),
    "plain": ("#FFFFFF", "#8A96B0"),
}


def wrap(text: str, width: float, size: float) -> list[str]:
    """Break a sentence into lines that fit `width`, by an average letter's width."""
    room = max(4, int(width / (size * 0.53)))
    lines: list[str] = []
    for word in text.split():
        if lines and len(lines[-1]) + 1 + len(word) <= room:
            lines[-1] += " " + word
        else:
            lines.append(word)
    return lines


class Svg:
    def __init__(self, title: str, about: str) -> None:
        self.parts: list[str] = []
        self.text(60, 62, title, 38, 700, anchor="start")
        self.text(60, 98, about, 20, 400, INK3, anchor="start")

    def text(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 16,
        weight: int = 400,
        fill: str = INK,
        anchor: str = "middle",
        family: str = FONT,
    ) -> None:
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}">{html.escape(s)}</text>'
        )

    def band(
        self, x: float, y: float, w: float, h: float, name: str, about: str = "", gutter: float = 0
    ) -> None:
        self.parts.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="{BAND}" stroke="{BAND_LINE}" stroke-width="1.5"/>'
        )
        if gutter:
            lines = wrap(name, gutter - 30, 20)
            top = y + h / 2 - (len(lines) * 24 + (20 if about else 0)) / 2 + 18
            for i, line in enumerate(lines):
                self.text(x + 20, top + i * 24, line, 20, 700, INK, "start")
            if about:
                for i, line in enumerate(wrap(about, gutter - 30, 15)):
                    self.text(x + 20, top + len(lines) * 24 + i * 18, line, 15, 400, INK3, "start")
        else:
            self.text(x + 18, y + 26, name, 18, 700, INK2, "start")

    def group(self, x: float, y: float, w: float, h: float, title: str, about: str = "") -> None:
        """A titled frame round boxes that belong together: its name on the left, a few
        words about it on the right. Its boxes start 40 below its top."""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="14" fill="#FFFFFF" stroke="{GROUP_LINE}" stroke-width="1.5"/>'
        )
        self.text(x + 16, y + 27, title, 17, 700, INK, "start")
        if about:
            self.text(x + w - 16, y + 27, about, 14.5, 400, INK3, "end")

    def box(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        sub: str = "",
        tone: str = "code",
        shape: str = "rect",
        size: float = 20,
        sub_size: float = 15,
        mono_sub: bool = False,
        badge: str = "",
        foot: str = "",
    ) -> tuple[float, float, float, float]:
        """A box: its name, and a sentence under it. Two quiet extras: `badge`, an agent's
        ID as a small tag in the corner, and `foot`, a line of identifiers (its tools).
        Text that does not fit is refused, never shrunk or cut."""
        fill, edge = TONES[tone]
        if shape == "diamond":
            cx, cy = x + w / 2, y + h / 2
            self.parts.append(
                f'<polygon points="{x},{cy} {cx},{y} {x + w},{cy} {cx},{y + h}" fill="{fill}" stroke="{edge}" stroke-width="2.5"/>'
            )
            lines = wrap(title, w * 0.62, size)
            for i, line in enumerate(lines):
                self.text(
                    cx, cy + 6 - (len(lines) - 1) * (size + 2) / 2 + i * (size + 2), line, size, 700
                )
            return (x, y, w, h)
        rx = h / 2 if shape == "pill" else 12
        dash = ' stroke-dasharray="8 6"' if shape == "dashed" else ""
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" stroke="{edge}" stroke-width="2.5"{dash}/>'
        )
        titles = wrap(title, w - 20, size)
        subs = (
            wrap(sub, w - (36 if shape == "pill" else 22), sub_size * (1.12 if mono_sub else 1.0))
            if sub
            else []
        )
        foot_size = sub_size - 3
        needed = (
            len(titles) * (size + 4)
            + len(subs) * (sub_size + 4)
            + (6 if subs else 0)
            + (foot_size + 9 if foot else 0)
        )
        if needed > h - 10:
            raise ValueError(f"{title!r} does not fit its box: needs {needed:.0f} of {h}")
        if foot and len(foot) * foot_size * 0.6 > w - 16:
            raise ValueError(f"{title!r}: its foot, {foot!r}, is wider than its box")
        top = y + (h - needed) / 2 + size
        for i, line in enumerate(titles):
            self.text(x + w / 2, top + i * (size + 4), line, size, 700)
        last = top + (len(titles) - 1) * (size + 4)
        for i, line in enumerate(subs):
            last = top + len(titles) * (size + 4) + 2 + i * (sub_size + 4)
            self.text(x + w / 2, last, line, sub_size, 400, INK2, family=MONO if mono_sub else FONT)
        if foot:
            self.text(x + w / 2, last + foot_size + 9, foot, foot_size, 400, INK3, family=MONO)
        if badge:
            # Small and grey: it says which agent this is to someone who knows the IDs,
            # and stays out of the way of someone who does not.
            wide = 16 + len(badge) * 8.2
            self.parts.append(
                f'<rect x="{x + w - wide - 9:.1f}" y="{y + 8:.1f}" width="{wide:.1f}" height="22" rx="7" fill="#FFFFFF" stroke="{GROUP_LINE}" stroke-width="1.5"/>'
            )
            self.text(x + w - 9 - wide / 2, y + 23.5, badge, 12.5, 700, INK3, family=MONO)
        return (x, y, w, h)

    def arrow(
        self,
        points: list[tuple[float, float]],
        label: str = "",
        dashed: bool = False,
        color: str = INK3,
        at: float = 0.5,
        shift: tuple[float, float] = (0, -8),
        both: bool = False,
    ) -> None:
        d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in points)
        dash = ' stroke-dasharray="7 6"' if dashed else ""
        start = ' marker-start="url(#tail)"' if both else ""
        self.parts.append(
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.4"{dash} marker-end="url(#head)"{start}/>'
        )
        if label:
            (x1, y1), (x2, y2) = points[0], points[1]
            self.text(
                x1 + (x2 - x1) * at + shift[0], y1 + (y2 - y1) * at + shift[1], label, 15, 700, INK2
            )

    def note(
        self,
        x: float,
        y: float,
        s: str,
        size: float = 15,
        fill: str = INK3,
        anchor: str = "start",
        weight: int = 400,
    ) -> None:
        self.text(x, y, s, size, weight, fill, anchor)

    def row(
        self,
        y: float,
        h: float,
        x0: float,
        x1: float,
        items: list[tuple],
        gap: float = 22,
        arrows: bool = True,
        **kw: float,
    ) -> list[tuple[float, float, float, float]]:
        """Boxes of one width across [x0, x1], joined left to right. An item is
        (title, sub, tone, shape); the last two may be left out."""
        w = (x1 - x0 - gap * (len(items) - 1)) / len(items)
        boxes = []
        for i, item in enumerate(items):
            title, sub, tone, shape = (list(item) + ["", "code", "rect"][len(item) - 1 :])[:4]
            boxes.append(self.box(x0 + i * (w + gap), y, w, h, title, sub, tone, shape, **kw))
        if arrows:
            for a, b in zip(boxes, boxes[1:], strict=False):
                self.arrow([(a[0] + a[2] + 2, a[1] + a[3] / 2), (b[0] - 4, b[1] + b[3] / 2)])
        return boxes

    def legend(self, x: float, y: float, tones: list[tuple[str, str]]) -> None:
        for tone, words in tones:
            fill, edge = TONES[tone]
            self.parts.append(
                f'<rect x="{x}" y="{y - 15}" width="22" height="20" rx="5" fill="{fill}" stroke="{edge}" stroke-width="2"/>'
            )
            self.text(x + 30, y, words, 16, 400, INK2, "start")
            x += 44 + len(words) * 8.6

    def svg(self, bare: bool = False) -> str:
        defs = (
            f'<defs><marker id="head" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="13" markerHeight="13" orient="auto">'
            f'<path d="M 0 1 L 10 5 L 0 9 z" fill="{INK3}"/></marker>'
            f'<marker id="tail" viewBox="0 0 10 10" refX="1" refY="5" markerUnits="userSpaceOnUse" markerWidth="13" markerHeight="13" orient="auto">'
            f'<path d="M 10 1 L 0 5 L 10 9 z" fill="{INK3}"/></marker></defs>'
        )
        top = TOP if bare else 0
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {top} {W} {H - top}" width="{W}" height="{H - top}">'
            f'<rect y="{top}" width="{W}" height="{H - top}" fill="#FFFFFF"/>{defs}{"".join(self.parts)}</svg>'
        )


def mid(b: tuple[float, float, float, float]) -> tuple[float, float]:
    return (b[0] + b[2] / 2, b[1] + b[3] / 2)


def down(s: Svg, a: tuple, b: tuple, label: str = "", **kw) -> None:
    """From the foot of one box to the head of another."""
    s.arrow([(a[0] + a[2] / 2, a[1] + a[3] + 2), (b[0] + b[2] / 2, b[1] - 4)], label, **kw)


# --------------------------------------------------------------------------------------


def architecture() -> Svg:
    """Five layers, top to bottom. The agents' layer is the large one: behind one gate
    they stand in three groups, left to right in the order a run takes them, and each
    carries its ID as a small tag."""
    s = Svg(
        "FRIIS architecture",
        "One question, from the browser down to the trace. Five layers; behind one gate, the eight agents stand in three groups.",
    )
    x, w, gutter = 60, 1800, 230
    left, right = x + gutter, x + w - 22
    cx = (left + right) / 2
    tall, gap, bh = 104, 30, 78  # a plain layer, the space under it, a box in it
    kw = {"size": 25, "sub_size": 18}

    def layer(top: float, name: str, about: str, items: list[tuple], arrows: bool = True):
        s.band(x, top, w, tall, name, about, gutter)
        return s.row(top + (tall - bh) / 2, bh, left, right, items, arrows=arrows, **kw)

    def onward(top: float, words: str, dashed: bool = False) -> None:
        """From the foot of the layer that ends at `top` into the one under it."""
        s.arrow([(cx, top - 6), (cx, top + gap - 4)], dashed=dashed)
        s.note(cx + 18, top + gap / 2 + 5, words, 15, INK3)

    y1 = 124
    user, web, auth0 = layer(
        y1,
        "Users and web client",
        "the browser",
        [
            ("User", "an asker or a reviewer, in one of four roles", "plain", "pill"),
            ("Web client", "Next.js, built as static files: five screens"),
            ("Auth0", "login in the browser; the role is on the token", "plain"),
        ],
        arrows=False,
    )
    s.arrow([(user[0] + user[2] + 2, mid(user)[1]), (web[0] - 4, mid(web)[1])])
    # One head, as its neighbour has: two heads in this gap were a smudge on a slide. The
    # box says what comes back ("the role is on the token").
    s.arrow([(web[0] + web[2] + 2, mid(web)[1]), (auth0[0] - 4, mid(auth0)[1])])
    onward(y1 + tall, "HTTPS: JSON, and the answer as server-sent events")

    y2 = y1 + tall + gap
    layer(
        y2,
        "One container",
        "one public address",
        [
            ("nginx", "serves the pages, limits the rate"),
            ("FastAPI middleware", "a request ID, a trace, CORS"),
            ("Login check", "the role comes from the token"),
            ("Query service", "one bounded run; fails closed"),
        ],
    )
    onward(y2 + tall, "the question, the caller's role, the run's budgets")

    # The agents: a gate, then three groups. Five boxes across the first row, the four
    # specialists across the second; the supervisor stands on the picture's centre line.
    y3 = y2 + tall + gap
    box_w, box_h, inner, between = 268.8, 98, 26, 34
    frame = 40 + box_h + 14
    spec_h = 104
    spec_frame = 40 + spec_h + 14
    link = 30  # between the two rows: the supervisor sends a stage down, reports come up
    agents_h = 14 + frame + link + spec_frame + 28 + 4
    s.band(x, y3, w, agents_h, "The agents", "LangGraph: one bounded run", gutter)
    akw = {"size": 25, "sub_size": 17}
    ga = y3 + 14
    gate_x = left
    orch_x = gate_x + box_w + 28 + between
    ctrl_x = orch_x + 2 * box_w + inner + 28 + between
    s.group(gate_x, ga, box_w + 28, frame, "Gate", "code, not an agent")
    s.group(
        orch_x, ga, 2 * box_w + inner + 28, frame, "Orchestration", "plans the run, carries it out"
    )
    s.group(ctrl_x, ga, 2 * box_w + inner + 28, frame, "Controls", "check the answer, hand over")
    by = ga + 40
    guard = s.box(
        gate_x + 14,
        by,
        box_w,
        box_h,
        "Guardrails",
        "the input and access rules, before any agent",
        **akw,
    )
    planner = s.box(
        orch_x + 14,
        by,
        box_w,
        box_h,
        "Planner",
        "GPT-5 Mini names the specialists, once",
        "model",
        badge="A2",
        **akw,
    )
    boss = s.box(
        orch_x + 14 + box_w + inner,
        by,
        box_w,
        box_h,
        "Supervisor",
        "runs the plan in stages; drafts the cited answer",
        badge="A1",
        **akw,
    )
    verifier = s.box(
        ctrl_x + 14,
        by,
        box_w,
        box_h,
        "Verifier",
        "every number has a source; no advice wording",
        badge="A8",
        **akw,
    )
    escalation = s.box(
        ctrl_x + 14 + box_w + inner,
        by,
        box_w,
        box_h,
        "Escalation",
        "nine triggers: the answer, or a ticket for a person",
        badge="A7",
        **akw,
    )
    for one, other in ((guard, planner), (planner, boss), (boss, verifier), (verifier, escalation)):
        s.arrow([(one[0] + one[2] + 2, mid(one)[1]), (other[0] - 4, mid(other)[1])])

    gb = ga + frame + link
    s.group(left, gb, right - left, spec_frame, "Specialists", "gather the evidence")
    spec_w = (right - left - 28 - 18 - between - 18) / 4
    xs = [left + 14, left + 14 + spec_w + 18]
    xs += [xs[1] + spec_w + between, xs[1] + spec_w + between + spec_w + 18]
    specialists = [
        ("Documents", "finds the clauses, with citations", "hybrid_search · rewrite_query", "A3"),
        ("Data", "runs allow-listed SQL templates", "sql_query · benchmark_returns", "A4"),
        (
            "Risk",
            "tiers, limits, the approval route",
            "risk_tier · limit_check · approval_route",
            "A5",
        ),
        ("Compliance", "regulatory duties, flags on the rows", "hybrid_search · web_search", "A6"),
    ]
    made = [
        s.box(bx, gb + 40, spec_w, spec_h, name, does, badge=tag, foot=tools, **akw)
        for bx, (name, does, tools, tag) in zip(xs, specialists, strict=True)
    ]
    s.arrow([(made[1][0] + made[1][2] + 2, mid(made[1])[1]), (made[2][0] - 4, mid(made[2])[1])])
    for pair, words in (
        (made[:2], "stage 1: these two together"),
        (made[2:], "stage 2: these two together"),
    ):
        s.note((pair[0][0] + pair[1][0] + pair[1][2]) / 2, gb + 27, words, 15, INK2, "middle", 700)
    s.arrow([(mid(boss)[0], boss[1] + boss[3] + 3), (mid(boss)[0], gb - 4)], both=True)
    s.note(
        mid(boss)[0] + 18,
        ga + frame + link / 2 + 5,
        "one stage at a time; each specialist reports back",
        15,
        INK3,
    )
    foot = y3 + agents_h - 12
    s.note(
        left + 14,
        foot,
        "A1 to A8 are the agents' IDs in the code, on the screens and in Langfuse.",
        15,
        INK3,
    )
    s.note(
        right - 14,
        foot,
        "Each specialist has two or three registered tools; every call is guarded.",
        15,
        INK3,
        "end",
    )
    onward(y3 + agents_h, "model calls, searches, SQL templates")

    y4 = y3 + agents_h + gap
    layer(
        y4,
        "Model and data",
        "three services",
        [
            ("Azure OpenAI", "GPT-5 Mini, and text-embedding-3-small", "model"),
            ("Astra DB", "374 vectors, one for each chunk", "plain"),
            ("PostgreSQL on Neon", "chunks, portfolio data, tickets, audit log", "plain"),
        ],
        arrows=False,
    )
    onward(y4 + tall, "every request and every step is a span", dashed=True)

    y5 = y4 + tall + gap
    layer(
        y5,
        "Observability and evaluation",
        "beside every step",
        [
            ("Langfuse", "traces, prompt versions, scores", "plain"),
            ("Log and metrics", "a JSON log, Prometheus counters"),
            ("Operations screen", "live flow, SLO tiles, each request"),
            ("Evaluation", "129 golden questions, 40 attacks"),
        ],
        arrows=False,
    )
    s.legend(
        1300, 62, [("code", "code"), ("model", "GPT-5 Mini"), ("plain", "outside FRIIS's own code")]
    )
    return s


def user_flow() -> Svg:
    s = Svg(
        "FRIIS user flow",
        "Who does what, left to right: the asker, the web client, FRIIS, and the reviewer who signs off.",
    )
    x, w, gutter = 60, 1800, 150
    lanes = [
        ("Asker", "any role", 124, 172),
        ("Web client", "the page", 308, 162),
        ("FRIIS", "API and agents", 482, 356),
        ("Reviewer", "sign-off", 850, 196),
    ]
    for name, about, top, tall in lanes:
        s.band(x, top, w, tall, name, about, gutter)
    cols = [x + gutter + 12 + i * 163 for i in range(10)]
    bw, bh = 149, 104
    kw = {"size": 17, "sub_size": 13.5}

    def at(
        col: int,
        y: float,
        title: str,
        sub: str = "",
        tone: str = "code",
        shape: str = "rect",
        span: int = 1,
        tall: float = bh,
    ):
        return s.box(cols[col], y, bw + (span - 1) * 163, tall, title, sub, tone, shape, **kw)

    # the rows: the asker, the page, FRIIS on the way to an answer and on the way to a person, the reviewer
    ay, wy, fy, py, ry = 158, 337, 520, 700, 896
    opens = at(0, ay, "Opens FRIIS", "", "plain", "pill")
    signs = at(1, ay, "Signs in", "at Auth0")
    asks = at(2, ay, "Asks a question", "may review the plan first")
    told = at(3, ay, "Told why", "refused: no advice, no override", "bad")
    reads = at(7, ay, "Reads the answer", "clauses, rows, sources", "ok")
    summ = at(8, ay, "Reads the summary", "if one was kept", "ok")
    held = at(9, ay, "Told: with a person", "ticket ID, evidence so far", "warn")

    wait = at(0, wy, "Waits for approval", "no role yet: 403", "warn")
    login = at(1, wy, "Login screen", "PKCE, no secret")
    ask = at(2, wy, "Ask screen", "POST /queries/stream")
    live = at(4, wy, "Draws the run live", "from the stream's events: the plan, each step", span=2)
    card = at(7, wy, "Answer card", "Answer, Sources, Trace; or: with a person", span=3)

    allowed = at(2, fy - 12, "Allowed?", "", "code", "diamond", tall=128)
    own = at(3, fy - 12, "Own portfolio?", "", "code", "diamond", tall=128)
    plans = at(4, fy, "Plans", "the planner proposes, code completes", "model")
    gathers = at(5, fy, "Gathers", "two specialists at a time")
    checks = at(6, fy, "Drafts, checks", "drafted, then verified by code")
    person = at(7, fy - 12, "A person?", "", "code", "diamond", tall=128)
    writes = at(8, fy, "Summarises", "written, then critiqued", "model")
    ticket = at(8, py, "Opens a ticket", "six parts, an audit row", "warn")
    audit = at(9, py, "Audit log", "the decision, who, when", "plain")
    s.note(cols[2] + bw / 2, fy + 140, "input guardrail:", 13.5, INK3, "middle")
    s.note(cols[2] + bw / 2, fy + 158, "injection, advice", 13.5, INK3, "middle")
    s.note(cols[3] + bw / 2, fy + 140, "a portfolio manager", 13.5, INK3, "middle")
    s.note(cols[3] + bw / 2, fy + 158, "reads only their own", 13.5, INK3, "middle")
    s.note(cols[4], fy + 134, "At most 8 model calls, $0.05 and 15 s;", 13.5, INK3)
    s.note(cols[4], fy + 152, "a failure is a handover, never a guess.", 13.5, INK3)
    s.note(
        cols[4],
        py + 40,
        "The nine triggers, E1 to E9, decide whether a person is needed:",
        13.5,
        INK3,
    )
    s.note(cols[4], py + 58, "a flagged asset, a breached limit, an override request,", 13.5, INK3)
    s.note(
        cols[4], py + 76, "sources that disagree, confidence below 0.70, missing data.", 13.5, INK3
    )

    s.note(cols[0], fy + 30, "FastAPI: the middleware gives the request", 13.5, INK3)
    s.note(cols[0], fy + 48, "an ID and a trace; the role comes from", 13.5, INK3)
    s.note(cols[0], fy + 66, "the token, never from the page.", 13.5, INK3)
    s.note(
        cols[0],
        ry + 40,
        "Reviewers are the risk manager, the compliance officer and the CIO.",
        13.5,
        INK3,
    )
    s.note(
        cols[0],
        ry + 58,
        "They also have the Operations and Admin screens; a portfolio manager has neither.",
        13.5,
        INK3,
    )
    queue = at(8, ry, "Sign-off queue", "the ticket and its packet", "warn")
    decide = at(9, ry - 12, "Approves?", "", "code", "diamond", tall=128)
    s.note(cols[9] + bw / 2, ry + 136, "never their own ticket", 13.5, INK3, "middle")

    def over(a, b, label="", **k):
        s.arrow([(a[0] + a[2] + 2, mid(a)[1]), (b[0] - 4, mid(b)[1])], label, **k)

    def up(a, b, label="", x=None, **k):
        px = mid(a)[0] if x is None else x
        s.arrow([(px, a[1] - 2), (px, b[1] + b[3] + 4)], label, **k)

    over(opens, signs)
    over(signs, asks)
    down(s, signs, login, dashed=True)
    s.arrow([(login[0] - 2, mid(login)[1]), (wait[0] + wait[2] + 4, mid(wait)[1])])
    down(s, asks, ask)
    down(s, ask, allowed)
    over(ask, live)
    over(live, card)
    over(allowed, own, "yes", shift=(0, -12))
    over(own, plans, "yes", shift=(-4, -12))
    over(plans, gathers)
    over(gathers, checks)
    over(checks, person)
    over(person, writes, "no", shift=(-2, -12))
    # a refusal goes up to the asker, through the page's empty column
    lift = lanes[2][2] + 16
    s.arrow(
        [
            (mid(allowed)[0] + 37, allowed[1] + 34),
            (mid(allowed)[0] + 37, lift),
            (mid(told)[0] - 30, lift),
            (mid(told)[0] - 30, told[1] + told[3] + 4),
        ]
    )
    s.note(mid(allowed)[0] + 62, lift - 7, "no", 15, INK2, "middle", 700)
    up(own, told, "no", at=0.12, shift=(18, 4))
    # the reply goes out either way; the summary follows it
    up(person, card, "the checked reply", at=0.5, shift=(-66, 4))
    up(writes, card, "then the summary", dashed=True, at=0.5, shift=(64, 4))
    up(card, reads, x=mid(reads)[0])
    up(card, summ, x=mid(summ)[0])
    up(card, held, x=mid(held)[0])
    s.arrow(
        [
            (mid(person)[0], person[1] + person[3] + 2),
            (mid(person)[0], mid(ticket)[1]),
            (ticket[0] - 4, mid(ticket)[1]),
        ],
        "yes",
        at=0.5,
        shift=(18, 4),
    )
    down(s, ticket, queue)
    over(queue, decide)
    up(decide, audit, "yes or no", at=0.5, shift=(46, 4))
    s.legend(
        1210,
        62,
        [
            ("code", "code"),
            ("model", "GPT-5 Mini"),
            ("ok", "answered"),
            ("warn", "with a person"),
            ("bad", "refused"),
        ],
    )
    return s


def wiring() -> Svg:
    s = Svg(
        "Backend wiring: one question, call by call",
        "How Python joins the parts, from the server's start to the answer leaving as events. The file under each call is where it lives.",
    )
    steps = [
        (
            "1  create_app()",
            "at start, once: settings, connection pool, retriever, tracer, compiled graph",
            "api/app.py",
            "plain",
        ),
        (
            "2  CORSMiddleware",
            "outermost: its headers are on every reply, the fail-closed 500 included",
            "api/app.py",
            "code",
        ),
        (
            "3  RequestContext",
            "middleware: request ID, root span, timing, metrics, the live feed; an unhandled error becomes one error shape",
            "api/middleware.py",
            "code",
        ),
        (
            "4  Depends(…)",
            "the caller's role from the token, never from the page; the service and the stores a route needs",
            "api/deps.py",
            "code",
        ),
        (
            "5  QueryService.events()",
            "one bounded run: a limit on steps, model calls, cost and time; a failure is a handover",
            "services/query_service.py",
            "code",
        ),
        (
            "6  graph.astream()",
            "LangGraph runs the nodes: guard, classify, supervise, the specialists, draft, verify, triggers",
            "orchestration/graph.py",
            "code",
        ),
        (
            "7  LLMClient.complete()",
            "the one way to GPT-5 Mini: pinned prompt version, token cap, timeout, cost",
            "llm/client.py",
            "model",
        ),
        (
            "8  call_tool(name, fn)",
            "every tool call guarded: a timeout, three attempts at most, its own step in the trace",
            "tools/guarded.py",
            "code",
        ),
        (
            "9  tracer.span()",
            "each step is a span; the log, the metrics and Langfuse observe the tracer",
            "observability/tracing.py",
            "code",
        ),
        (
            "10  EventSourceResponse",
            "the reply leaves as events: the plan, each step, the checked answer, the summary",
            "api/routers/queries.py",
            "code",
        ),
    ]
    bw, bh, gx, gy = 344, 300, 20, 60
    x0 = 60
    boxes = []
    for i, (call, does, where, tone) in enumerate(steps):
        col, line = i % 5, i // 5
        bx, by = x0 + col * (bw + gx), 150 + line * (bh + gy)
        fill, edge = TONES[tone]
        s.parts.append(
            f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" rx="14" fill="{fill}" stroke="{edge}" stroke-width="2.5"/>'
        )
        # A call is set in the mono face, whose letters are wider than the average `wrap`
        # counts by: it is drawn at 21 and measured as 24, so the longest keeps a margin.
        calls = wrap(call, bw - 30, 24)
        if any(len(part) * 21 * 0.6 > bw - 36 for part in calls):
            raise ValueError(f"{call!r} is wider than its box")
        for j, part in enumerate(calls):
            s.text(bx + 20, by + 48 + j * 30, part, 21, 700, INK, "start", MONO)
        top = by + 48 + len(calls) * 30 + 12
        for j, part in enumerate(wrap(does, bw - 36, 19)):
            s.text(bx + 20, top + j * 26, part, 19, 400, INK2, "start")
        s.text(bx + 20, by + bh - 22, where, 16, 400, INK3, "start", MONO)
        boxes.append((bx, by, bw, bh))
    for a, b in zip(boxes, boxes[1:], strict=False):
        if a[1] == b[1]:
            s.arrow([(a[0] + a[2] + 1, mid(a)[1]), (b[0] - 3, mid(b)[1])])
    last, first = boxes[4], boxes[5]
    s.arrow(
        [
            (mid(last)[0], last[1] + last[3] + 2),
            (mid(last)[0], last[1] + last[3] + 30),
            (mid(first)[0], last[1] + last[3] + 30),
            (mid(first)[0], first[1] - 4),
        ]
    )
    s.note(
        60,
        900,
        "Middleware order matters: CORS is added last, so it is outermost. Inside the request context, a 500 left without CORS headers and a browser hid it from the page (review log F50).",
        18,
        INK2,
    )
    s.note(
        60,
        940,
        "Only a question and a reviewer's decision are sent to Langfuse as traces. Page loads and tool checks are logged and counted; the dashboard's own reads are probes.",
        18,
        INK2,
    )
    s.note(
        60,
        980,
        "Dependency injection is what lets the tests swap the model, the vector store and the ticket store: 1,312 backend tests run with no network.",
        18,
        INK2,
    )
    s.legend(1480, 62, [("code", "code"), ("model", "GPT-5 Mini"), ("plain", "at start")])
    return s


def orchestration() -> Svg:
    """The supervisor and its four specialists, then the checks. An agent is named by its
    role and carries its ID once; the steps after the stages are the supervisor's, the
    verifier's and the escalation manager's, and say so in words."""
    s = Svg(
        "Multi-agent orchestration",
        "A hierarchical supervisor (ADR-013): the model plans once, code completes the plan and runs it in two parallel stages.",
    )
    kw = {"size": 22, "sub_size": 16}
    guard = s.box(60, 186, 230, 124, "Guardrails", "input and access rules, before any agent", **kw)
    planner = s.box(
        334,
        186,
        250,
        124,
        "Planner",
        "GPT-5 Mini proposes the specialists, once",
        "model",
        badge="A2",
        **kw,
    )
    boss = s.box(
        670,
        166,
        310,
        164,
        "Supervisor",
        "completes the plan, holds it to the rules' floor, sends out one stage at a time",
        badge="A1",
        **kw,
    )
    s.arrow([(guard[0] + guard[2] + 2, mid(guard)[1]), (planner[0] - 4, mid(planner)[1])])
    s.arrow(
        [(planner[0] + planner[2] + 2, mid(planner)[1]), (boss[0] - 4, mid(boss)[1])], "the plan"
    )
    for i, words in enumerate(
        (
            "Every specialist has one edge, back to the supervisor: a hub and its spokes.",
            "A specialist writes only its own state fields, so a stage is order-free.",
            "One line of configuration (execution: sequential) runs them one at a time.",
        )
    ):
        s.note(1020, 232 + i * 28, words, 17, INK2)

    for bx, words in (
        (60, "Stage 1: these two run together"),
        (980, "Stage 2: these two run together"),
    ):
        s.band(bx, 392, 880, 246, "")
        s.note(bx + 30, 626, words, 18, INK2, "start", 700)
    specialists = [
        (
            90,
            "Documents",
            "finds the clauses; grades the search and rewrites it once if it is weak",
            "hybrid_search · rewrite_query",
            "A3",
        ),
        (
            510,
            "Data",
            "runs allow-listed SQL templates; the model never writes SQL",
            "sql_query · benchmark_returns",
            "A4",
        ),
        (
            1010,
            "Risk",
            "tiers, limits and the approval route, all by code: no model call",
            "risk_tier · limit_check · approval_route",
            "A5",
        ),
        (
            1430,
            "Compliance",
            "regulatory duties, and the flags on the rows",
            "hybrid_search · web_search",
            "A6",
        ),
    ]
    made = [
        s.box(bx, 428, 400, 170, name, does, badge=tag, foot=tools, **kw)
        for bx, name, does, tools, tag in specialists
    ]
    for one, out in zip(made, (62, 134, 217, 279), strict=True):
        s.arrow([(boss[0] + out, boss[1] + boss[3] + 4), (mid(one)[0], one[1] - 5)], both=True)

    # After the stages: what is checked before the answer goes out, and what follows it.
    box_w, inner, between = 270.3, 22, 34
    top, box_h = 704, 112
    check_w = 4 * box_w + 3 * inner + 28
    s.group(60, top, check_w, 40 + box_h + 14, "Check and release", "all by code")
    s.group(
        60 + check_w + between,
        top,
        2 * box_w + inner + 28,
        40 + box_h + 14,
        "Then explain",
        "after the answer is out",
    )
    ckw = {"size": 21, "sub_size": 15.5}
    steps = [
        ("Draft", "the supervisor renders the cited evidence; rows are listed by code", "code", ""),
        (
            "Verify",
            "the verifier: every number has a source; no approval or advice wording",
            "code",
            "A8",
        ),
        (
            "Triggers",
            "the escalation manager applies E1 to E9 from policy_limits.yaml",
            "code",
            "A7",
        ),
        ("Answer released", "the checked answer goes out", "ok", ""),
        ("Summary", "the supervisor asks GPT-5 Mini to restate; never to instruct", "model", ""),
        (
            "Critique",
            "the verifier, by code and then the model; one rewrite, then dropped",
            "model",
            "",
        ),
    ]
    chain = []
    bx = 60 + 14
    for i, (name, does, tone, tag) in enumerate(steps):
        chain.append(s.box(bx, top + 40, box_w, box_h, name, does, tone, badge=tag, **ckw))
        bx += box_w + (inner if i != 3 else 14 + between + 14)
    for one, other in zip(chain, chain[1:], strict=False):
        s.arrow([(one[0] + one[2] + 2, mid(one)[1]), (other[0] - 4, mid(other)[1])])
    s.arrow([(960, 644), (960, 676), (mid(chain[0])[0], 676), (mid(chain[0])[0], top - 4)])
    s.note(940, 668, "the stages' reports, combined in the plan's own order", 15, INK2, "end", 700)
    ticket = s.box(
        chain[2][0],
        892,
        box_w,
        96,
        "Ticket for a person",
        "six parts; a reviewer decides",
        "warn",
        **ckw,
    )
    down(s, chain[2], ticket, "a trigger fired", at=0.5, shift=(78, 8))
    for i, words in enumerate(
        (
            "Budgets: 20 graph steps, 8 model calls, $0.05, a 15 s hard stop.",
            "A step that cannot get its data adds to 'missing', and missing",
            "data goes to a person (E9): the graph fails closed.",
        )
    ):
        s.note(60, 944 + i * 28, words, 16, INK2)
    for i, words in enumerate(
        (
            "Patterns: planning, tool use, multi-agent, reflection, sequential, human-in-the-loop.",
            "Not ReAct: the model never picks its next action from an observation.",
            "The plan is the only thing that can differ between two runs.",
            "A1 to A8 are the agents' IDs in the code, on the screens and in Langfuse.",
        )
    ):
        s.note(960, 944 + i * 28, words, 16, INK3 if i == 3 else INK2)
    s.legend(
        1300,
        62,
        [("code", "code"), ("model", "GPT-5 Mini"), ("ok", "answered"), ("warn", "with a person")],
    )
    return s


def rag() -> Svg:
    s = Svg(
        "RAG pipeline",
        "Ingestion happens once (or from the Admin screen); retrieval happens for each question the plan sends to the documents.",
    )
    s.band(60, 130, 1800, 290, "Ingestion: python -m friis.retrieval ingest")
    s.row(
        190,
        190,
        90,
        1830,
        [
            (
                "7 policy PDFs",
                "data/documents: the golden set's ground truth is tied to them",
                "plain",
            ),
            ("pdfplumber", "text, tables, and the fonts that draw a sign"),
            ("read_signs", "a sign is read as a sign: ≤, →, not a letter"),
            ("Chunking", "one chunk for each clause and each table row, with its citation"),
            ("374 chunks", "text, citation and keyword index in PostgreSQL", "plain"),
            ("Embeddings", "text-embedding-3-small, 1536 dimensions", "model"),
            ("Astra DB", "collection friis_chunks: one vector for each chunk", "plain"),
        ],
        gap=20,
        size=19,
        sub_size=15,
    )
    s.band(
        60, 450, 1800, 430, "Retrieval: the document specialist's hybrid_search, for one question"
    )
    top = s.row(
        510,
        150,
        90,
        1830,
        [
            ("The question", "embedded once: nothing is cached (ADR-012)", "model"),
            ("Vector search", "Astra DB, top 20 by cosine"),
            ("Keyword search", "PostgreSQL full-text, top 20"),
            ("Rank fusion", "reciprocal rank fusion of the two lists"),
            ("Best per section", "one clause for each section: no near-duplicates"),
        ],
        gap=24,
        size=20,
        sub_size=15.5,
    )
    bottom = s.row(
        700,
        150,
        90,
        1830,
        [
            ("Grade", "correct, ambiguous or incorrect: counted by code"),
            (
                "One rewrite",
                "if not correct: GPT-5 Mini rewrites the query once, and the search runs again",
                "model",
            ),
            ("Cited clauses", "to the supervisor, quoted with document and section"),
            ("Verified", "the verifier: every number in the answer has a source"),
            ("Or a person", "still not correct: missing data, trigger E9", "warn"),
        ],
        gap=24,
        size=20,
        sub_size=15.5,
    )
    s.arrow(
        [
            (mid(top[4])[0], top[4][1] + top[4][3] + 2),
            (mid(top[4])[0], 675),
            (mid(bottom[0])[0], 675),
            (mid(bottom[0])[0], bottom[0][1] - 4),
        ]
    )
    patterns = [
        ("Naive", "search, then answer"),
        ("Hybrid", "vector and keyword, fused"),
        ("Corrective", "grade, one rewrite, or escalate"),
        ("Agentic", "the plan decides whether to retrieve"),
        ("Self", "the verifier checks draft and summary"),
        ("Graph", "policy limits as a rule graph"),
    ]
    s.note(60, 925, "The six RAG patterns of the course, and where each is:", 19, INK, "start", 700)
    for i, (name, what) in enumerate(patterns):
        bx = 60 + i * 302
        s.box(bx, 945, 286, 96, name, what, "plain", size=19, sub_size=15)
    s.legend(1480, 62, [("code", "code"), ("model", "the model"), ("plain", "data")])
    return s


def langfuse() -> Svg:
    s = Svg(
        "One question in Langfuse",
        "A trace is the run of the graph, step by step, with the two SLOs one question can be held to written on it as scores.",
    )
    s.band(60, 130, 1060, 900, "The trace: LangGraph · hybrid")
    # This picture keeps the IDs in front: it shows a trace as Langfuse names its steps.
    s.note(
        1102,
        156,
        "steps as Langfuse names them; A1 to A8 are the agents' IDs",
        14.5,
        INK3,
        "end",
    )
    tree = [
        (0, "LangGraph", "the request's root: route, status, request ID", "code"),
        (1, "guard", "guardrail: blocked or not", "code"),
        (1, "A2 classify", "agent: route, use case, decided by rule or model", "code"),
        (
            2,
            "ChatModel a2_intent_classifier.v5 · Azure OpenAI",
            "generation: tokens, cost, the linked prompt version",
            "model",
        ),
        (1, "A1 supervise", "the plan's stages, proposed, added, dropped", "code"),
        (1, "A3 retrieve", "grade, chunks, withheld", "code"),
        (2, "hybrid_search (search)", "retriever", "code"),
        (
            3,
            "vector.search · Astra DB, keyword.search · PostgreSQL",
            "tools, with their service",
            "code",
        ),
        (1, "A4 query_data", "the templates used; masked fields", "code"),
        (2, "sql_query (holdings_with_risk) · PostgreSQL", "tool", "code"),
        (1, "A5 assess, then A1 draft", "facts, risk level; the evidence renderer", "code"),
        (1, "A8 verify", "verdict, confidence", "code"),
        (2, "Output guardrail (answer)", "ungrounded numbers, forbidden wording", "code"),
        (1, "A7 triggers", "which of E1 to E9 fired; the ticket", "code"),
    ]
    for i, (depth, name, what, tone) in enumerate(tree):
        fill, edge = TONES[tone]
        by = 178 + i * 60
        bx = 90 + depth * 44
        s.parts.append(
            f'<rect x="{bx}" y="{by}" width="{1000 - depth * 44}" height="50" rx="9" fill="{fill}" stroke="{edge}" stroke-width="2"/>'
        )
        s.text(bx + 16, by + 32, name, 18, 700, INK, "start", MONO if depth else FONT)
        s.text(1074, by + 32, what, 15, 400, INK2, "end")
    s.band(1150, 130, 710, 430, "On the trace")
    facts = [
        ("Scores", "confidence, verified, escalated, summarised"),
        ("SLO scores", "slo.answer_ms, slo.latency_met, slo.cost_usd, slo.cost_met"),
        ("Code evaluators", "langfuse.released, cited, wording_ok, handoff_consistent, plan_valid"),
        ("Tags", "friis, role, route, use case, each trigger's ID"),
        ("Content", "question, prompts and answer only with FRIIS_TRACE_CONTENT=1"),
    ]
    for i, (name, what) in enumerate(facts):
        by = 178 + i * 74
        s.text(1176, by + 22, name, 19, 700, INK, "start")
        for j, line in enumerate(wrap(what, 650, 16)):
            s.text(
                1176,
                by + 46 + j * 20,
                line,
                16,
                400,
                INK2,
                "start",
                MONO if "slo." in what or "langfuse." in what else FONT,
            )
    s.band(1150, 590, 710, 440, "Beside the traces")
    more = [
        (
            "Prompt management",
            "15 prompt versions, published from the repository's files; a model call links to the version it used",
        ),
        (
            "Datasets",
            "golden (129), adversarial (40), reworded (36), each naming the prompt versions in force",
        ),
        (
            "Experiments",
            "an evaluation run on a dataset: code.<check> and judge.<check> on every item",
        ),
        (
            "Skills, score definitions, dashboard",
            "the four specialists as skills; 40 score definitions; nine widgets",
        ),
        ("One command makes it all", "python -m friis.observability langfuse"),
    ]
    for i, (name, what) in enumerate(more):
        by = 638 + i * 78
        s.text(1176, by + 22, name, 19, 700, INK, "start")
        for j, line in enumerate(wrap(what, 650, 16)):
            s.text(
                1176,
                by + 46 + j * 20,
                line,
                16,
                400,
                INK2,
                "start",
                MONO if "python" in what else FONT,
            )
    s.legend(1480, 62, [("code", "code"), ("model", "GPT-5 Mini")])
    return s


PICTURES = {
    "architecture": architecture,
    "user-flow": user_flow,
    "backend-wiring": wiring,
    "orchestration": orchestration,
    "rag-pipeline": rag,
    "langfuse-trace": langfuse,
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        for name, draw in PICTURES.items():
            picture = draw()
            svg = OUT / f"{name}.svg"
            svg.write_text(picture.svg(), encoding="utf-8")
            bare = Path(profile) / f"{name}-slide.svg"
            bare.write_text(picture.svg(bare=True), encoding="utf-8")
            for source, png, tall in (
                (svg, f"{name}.png", H),
                (bare, f"{name}-slide.png", H - TOP),
            ):
                subprocess.run(
                    [
                        CHROME,
                        "--headless=new",
                        "--disable-gpu",
                        "--hide-scrollbars",
                        f"--user-data-dir={profile}",
                        "--force-device-scale-factor=2",
                        f"--window-size={W},{tall}",
                        f"--screenshot={OUT / png}",
                        source.as_uri(),
                    ],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            print(f"{name}: {svg.name}, {name}.png, {name}-slide.png")


if __name__ == "__main__":
    main()
