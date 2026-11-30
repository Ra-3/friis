# ADR-017: Figures on an answer, drawn by code

- Date: Nov 28, 2026
- Status: Implemented on Nov 28 at the owner's decision D26. Checked on the laptop, in tests and in a browser. **On the live site since Nov 30** (revision `friis--0000009`, image `friis:8111a04-202611301622`)
- Related: ADR-013 (the answer is the evidence), ADR-012 (nothing cached), ADR-014 (static web client), ADR-015 (a portfolio manager's own portfolios), FR-21 (cited answers)

## Context

On Nov 28 the owner asked: "can you add recharts for the answers to make the dashboard more informatic use some form of pictography to showcase information".

An answer reaches the page as one string of lines (ADR-013). The page already sets a lookup's rows as a table. Everything else a reader must take from sentences: "Global Growth Fund: sector Technology at 31.2% exceeds the strictest limit of 25%". The numbers behind such a sentence (the weight, the limit, a fund's returns month by month, a score's history) are in the rows the question read, and reach the page only as words.

The web client had no charting library. Its two charts, on the Operations screen, are hand-drawn SVG.

## Decision

1. **An answer carries its figures, and code builds them** (`QueryResponse.figures`). A figure is made in the function that computes the finding it illustrates (`orchestration/figures.py`, called from `analytics.py`), from the rows the question already read and the values the tools returned. There is no model call and no further query. GPT-5 Mini supplies no number, no label and no title of a figure, and does not choose whether one is drawn.
2. **Four kinds, and no other.**
   - `bars`: named rows, one value each, largest first; a row may carry a second value it is held against (its limit, or its benchmark), and may be marked.
   - `lines`: one or two series over the same dates.
   - `share`: a pictograph of "so many of so many" (2 of 5 portfolios).
   - `ladder`: a pictograph of ordered steps with one marked (the approval levels, the risk tiers).
3. **Which finding gets which:**

   | Question | Figure |
   | --- | --- |
   | A lookup (UC-02) | The rows' own figure, for the templates that have one: weights, scores or values as bars; an indicator or a fund's returns as lines |
   | A limit check (UC-03) | For one portfolio, its sectors and its largest holdings, each against the strictest limit; for several, how many breach, and the breaches |
   | Risk thresholds (UC-04) | The held assets' latest scores against the score that must be reported |
   | Exposure (UC-05) | The volatility reading over time, with the figures of the two checks above |
   | Performance (UC-06) | A named fund against its benchmark, month by month; for all funds, how many trail, and each one's return against its benchmark |
   | Compliance flags (UC-07) | The flagged holdings by weight |
   | Risk patterns (UC-08) | Each reported asset's score history |
   | A proposed investment (UC-09) | The approval levels with the one required marked, and the asset's risk tier |

   An answer from the documents alone (UC-01) has no number that code computed, and gets no figure.
4. **A figure is cut to size, and says so.** At most 4 figures an answer, 12 rows a bar chart and 24 points a line. What is left out is counted in the figure's note ("12 of 31 shown"), never dropped silently.
5. **A figure goes out with the answer it belongs to, and never without it.** None on a refusal, none on an override request, and none when the verifier withheld the draft. A portfolio manager's figures show only their own portfolios, because they are drawn from rows that were already limited (ADR-015).
6. **Every number of a figure is a number of the rows the question read, or of a tool's result.** A test holds each kind to its rows. A figure may show the rows behind a sentence (a fund's twelve months, where the sentence gives the compounded total); it never shows a number from anywhere else. It is a second reading of the same evidence, so it is not part of `answer`, and the factual signature of a run does not include it.
   - **One bar beside nothing is no figure.** A single row is drawn only with the limit or the line it is held against: alone it would say no more than its sentence.
7. **The page draws bars and lines with Recharts, and loads it only when an answer has one.** The library is a separate file that the first load of a page does not fetch. The two pictographs are FRIIS's own SVG: Recharts has no such chart.
8. **A figure never depends on colour or on a pointer.** Its title says what is plotted, a key names each mark, its values are also a table under it, and a marked row says why in words. Cobalt is what code computed, grey is what it is held against, and red only stands beside the words that say why a row is marked ("over its limit", "trails its benchmark"). The three colours were chosen with a validator for each theme: 3:1 against the surface, and apart for a reader with or without full colour vision.
   - A row's limit differs from row to row (a sector's cap, a holding's tier), so it is a tick on the row, not one line across the chart.
   - A row's value is printed in a column at the right of the plot. At the bar's tip it was crossed by the row's own limit tick.
9. **The Operations screen's charts stay as they are.** The request was for the answers.

## Approaches considered

| Where a figure's numbers come from | Why, or why not |
| --- | --- |
| **Code builds each figure beside the finding, and the response carries it (chosen)** | The figure and the sentence come from the same values, so they cannot disagree. Its cost: one more field in the contract, and each findings function gains a few lines |
| The page reads the numbers out of the answer's sentences | No change to the contract. A sentence is written for a reader, not for a parser: a reworded finding would silently lose or misread its figure |
| GPT-5 Mini chooses a chart and fills it | Any question could get a figure. The model would be supplying numbers, which nothing in FRIIS allows (ADR-013), and a second model call on every answer |

## Consequences

- **The contract gains one field**, `QueryResponse.figures`, an empty list for an answer that has none. Nothing else of a response changes.
- **A question's path does not change:** the same steps, the same queries, the same model calls. A figure is built from what a step already holds.
- **A new finding gets its figure where it is computed.** `tests/test_figures.py` holds every use case that computes a number to a figure.
- **Recharts is a new dependency of the web client**, with a row in the Tech stack tab. It is pinned to one release, 3.10.1: the 3.11 releases were under two weeks old on the day.
- **What a page loads** (measured Nov 28, scripts, gzip): the first load of the Ask page is 244.6 kB, of which the figure block and the pictographs are 2.0 kB. The chart library is 130.0 kB in two files that no page's first load names; the page fetches them when the first chart is drawn.
- **Latency was not measured again.** No step, no query and no model call was added, so SLO 4's figures are still those of the runs named in the README.
- **Not decided here:** figures on a ticket in the sign-off queue, and a figure for an answer from the documents alone.
- **How it was checked** (Nov 28): 25 tests in `tests/test_figures.py` and three in `tests/test_graph.py` (a released answer carries its findings' figures; a refusal, a policy answer and a withheld answer carry none); 12 client tests of the words around a drawing. The drawings themselves need a real layout: one figure of each kind was rendered with the real components and looked at in both themes, which found four faults (review log F124), and the browser check asks three questions and measures the result, 70 of 70 ([log](../../eval/reports/sprint9-2026-11-28/ui-figures-2026-11-28.log), [screenshots](../../eval/reports/sprint9-2026-11-28/ui-figures/)). All of it on a throwaway database with the offline stand-in: no live question was asked for it.
