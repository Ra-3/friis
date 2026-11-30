# SLO 4 with uploads on, where FRIIS runs (Nov 30, 2026)

The owner's word: "measure SLO". Uploads were switched on at the live site the same evening, and with them every question's vector search carries a filter. The figure of Nov 27 was measured without one.

- **What ran:** the live image (`friis:8111a04-202611301622`), at the live size (half a CPU, 1 GiB, one replica), in the live environment (Azure Container Apps, East US 2), with `FRIIS_UPLOADS=on`, GPT-5 Mini and text-embedding-3-small on Azure OpenAI (East US 2), Neon PostgreSQL and Astra DB (AWS us-east-2), Langfuse on. No document was uploaded: Astra DB held the 374 vectors of the seven.
- **How:** `scripts/cloud_check.py --latency eval/golden_v1.jsonl`, the 129 golden questions one at a time, as a reviewer; the time to the checked answer is read from each request's own timeline on the service. The same protocol as on [Nov 27](../sprint9-2026-11-27/cloud-deployment-2026-11-27.md). Two runs, one after the other, 16:38 to 16:56 UTC (a Monday, midday on the US east coast).
- **Beside the live site, not on it:** a second revision of the app with no traffic, FRIIS's own login and the check database (`neondb`, which holds the test tickets of Nov 27). The live site kept its Auth0 login, its database and all of its traffic throughout. Its traces are in Langfuse's environment `evaluation` (272), none in the live one.

| SLO | Name | Target | Value | Measured on | Status |
| --- | --- | --- | --- | --- | --- |
| 4 | P95 latency to the checked answer (s), as the deployed service timed it | <= 3.0 single route | 2.950 | 101 / 129 | pass |

The row is the first run, which is also the slower. The second run was decided on before it was made, because the first is 50 ms inside the target, and it counts whichever way it fell:

| Run | Route | Questions | P50 to the checked answer (s) | P95 (s) | Target (s) | | P95, complete response (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Single route | 101 | 1.953 | 2.950 | 3.0 | met | 6.868 |
| 1 | Full risk review (multi-agent) | 28 | 2.016 | 2.618 | 6.0 | met | 2.618 |
| 2 | Single route | 100 | 1.939 | 2.431 | 3.0 | met | 9.810 |
| 2 | Full risk review (multi-agent) | 29 | 2.168 | 2.559 | 6.0 | met | 2.559 |
| Nov 27, uploads not built yet | Single route | 100 | 1.904 | 2.573 | 3.0 | met | 8.092 |
| Nov 27, uploads not built yet | Full risk review (multi-agent) | 29 | 2.177 | 2.875 | 6.0 | met | 2.875 |

- 129 asked in each run, none failed, none unmeasured; the 22 checks passed in each ([run 1](cloud-check-uploads-on-run1-2026-11-30.log), [run 2](cloud-check-uploads-on-run2-2026-11-30.log)).
- **SLO 4 is met in both runs, and the single route is close to its line.** P95 of about 100 questions rests on the five slowest.

## Uploads do not slow a question

| Step | Nov 27, the hour that run began | Run 1 | Run 2 |
| --- | --- | --- | --- |
| The planner's call to GPT-5 Mini (A2): P50 / P95 / slowest (s) | 1.667 / 2.306 / 2.500 | 1.738 / 2.524 / 5.001 | 1.742 / 2.037 / 5.002 |
| The vector search in Astra DB: P50 / P95 (ms) | 131 / 235, with no filter | 47 / 207, with the filter | 45 / 230, with the filter |
| The keyword search in PostgreSQL: P50 (ms) | 28 | 27 | 28 |

Read from Langfuse (Nov 27, 13:00 to 14:00 UTC: 71 planner calls and 53 searches; run 1: 118 and 108; run 2: 120 and 110).

- **The slow answers are the planner's call.** In run 1, five single-route answers took more than 3 s: 3.6, 4.2, 4.9, 5.0 and 6.6 s. The planning step alone took 3.3, 4.0, 4.8, 4.8 and 6.3 s of them. Everything but the plan took 0.27 s (P50) and 0.58 s (P95) in the questions the service still held (104); 0.26 s and 0.61 s in run 2 (106).
- **One planner call in each run ran into its 5 s limit** and was asked again, which is where the 6.6 s and the 7.1 s come from.
- So the figure moves with the model's response time from run to run (2.950 s, 2.431 s, and 2.573 s on Nov 27), and not with the filter.

## What this is not

A measurement under load (Nov 27: 2.95 s with 8 users, 3.63 s with 16; not repeated), of a cold start, of answer quality, or with documents uploaded. The first question after five quiet minutes still waits about 2 s more for the database (F103): the questions were asked back to back.

## How the app was put back

The traffic was pinned to the live revision (`friis--0000010`) before the check revision (`friis--0000011`) was made, and a revision with the live settings (`friis--0000012`) was asked directly before it took the traffic. Afterwards the revision mode, the traffic rule, the image, the size, the scaling, the 19 settings and the names of the secrets were compared with how they stood before: all the same. The temporary secret (the check database's address) and the four check users are removed. The live site runs as `friis--0000012` since then: the same image, the same settings. The two runs opened 137 tickets on `neondb`, and none on the live database, which the check revision did not use.
