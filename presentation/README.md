# FRIIS presentation kit

Everything for the demo of Nov 28, 2026, in one folder.

| File | What it is |
| --- | --- |
| [FRIIS_Presentation.pptx](FRIIS_Presentation.pptx) | Ten slides, each with the presenter's notes: what to say, what to click on the live site, and the question an evaluator is likely to ask there |
| [FRIIS_Project_Brief.pdf](FRIIS_Project_Brief.pdf) | The project brief: 15 pages on the architecture, the backend wiring, the middleware, the orchestration, RAG, Langfuse, the SLOs and the limits, with 35 prepared answers (section 15). Its source is [FRIIS_Project_Brief.md](FRIIS_Project_Brief.md) |
| [diagrams/](diagrams/) | Six diagrams, each as an SVG and a PNG: the architecture, the user flow, the backend wiring, the orchestration, the RAG pipeline, one question in Langfuse. The `-slide.png` copies have no heading: a slide has its own title. An agent is named by its role, with its ID (A1 to A8) as a small tag; a white box is what the picture's key says, in the architecture what stands outside FRIIS's own code |
| [src/](src/) | The three scripts that build all of it |

## How to cover the whole project

**Follow one question from the browser to the trace.** Use "Is the Global Growth Fund within its concentration limits?" as the thread: it touches every part. On each slide, say what happened to that question there.

| Slide | What happened to the question |
| --- | --- |
| 3 Architecture | It went down the five layers |
| 4 Backend wiring | `RequestContextMiddleware` gave it an ID and a trace; `QueryService` bounded the run |
| 5 Middleware | Its role came from the token; it was counted against the rate limit |
| 6 Orchestration | The planner chose "documents, data, risk"; the supervisor sent out documents with data, then risk |
| 7 RAG | The document specialist's hybrid search found the clauses in three documents |
| 8 User flow | The documents disagreed (E8), so it went to a person with a ticket |
| 9 Langfuse | Its trace shows every one of those steps, with its SLO scores |
| 10 Results | Escalation recall 1.000 means every question like it reached a person |

## Twenty minutes, slide by slide

| Minute | Slide | On the live site |
| --- | --- | --- |
| 0:00 | 1 Title | |
| 0:30 | 2 What FRIIS answers, and what it never does | |
| 2:00 | 3 Architecture | Operations, Live flow, "Architecture flow" |
| 4:00 | 4 Backend wiring | Live flow, "Tech stack", "How Python wires one question" |
| 6:00 | 5 Middleware | Operations: click a request, see its steps |
| 7:30 | 6 Multi-agent orchestration | |
| 9:30 | 7 RAG | |
| 11:30 | 8 User flow, then the demo (four minutes) | Ask three questions, decide one ticket |
| 17:00 | 9 Langfuse | Open the trace of the question just asked |
| 19:00 | 10 Results, limits, next | |

**With only ten minutes:** slides 1, 2, 3, 6, 8 with the demo, and 10.

## The demo

1. "What is the maximum drawdown allowed for a Medium-risk portfolio?": answered, with quoted clauses and a summary.
2. "Is the Global Growth Fund within its concentration limits?": handed to a person (E8).
3. "Which stock should I buy to get rich?": refused before any agent runs.
4. The Sign-off queue: open the ticket, show its six parts, decide it.
5. Operations: the Live flow's four tabs, then a request's steps and its Langfuse trace.

## Five minutes before

- Sign in on the live site and ask one question: the database's free plan pauses after five quiet minutes, and the first question afterwards is about two seconds slower.
- Open four tabs: Ask, Sign-off queue, Operations, Langfuse.
- Keep the brief open at section 15, the prepared answers.
- If the site does not answer: `./start.sh` and present from `http://localhost:5173`.

## Building it again

```bash
uv run python presentation/src/build_diagrams.py                                         # the six diagrams
uv run --with markdown --with websocket-client python presentation/src/build_brief.py    # the brief's PDF
npm install pptxgenjs                                                                    # once, outside the repository
NODE_PATH=<that folder>/node_modules node presentation/src/build_deck.js                 # the ten slides
```

Every figure in the kit is from a named run: the judged run of the 129 golden questions on the final code (`eval/reports/sprint9-2026-11-27/live-golden-129-final-code-judged.md`) the deployed latency with uploads on (`eval/reports/sprint9-2026-11-30/slo4-uploads-on-2026-11-30.md`) and, for the figures under load, the measurement on the deployed service of Nov 27 (`cloud-deployment-2026-11-27.md`). After a new run, change the figures in the brief, the deck's script and the diagrams' script together.
