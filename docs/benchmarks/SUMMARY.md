# Model benchmark summary (21 December 2026)

Run on a standard GitHub-hosted Ubuntu runner (4 CPUs, 16 GB RAM) with llama.cpp release b13551.
Each model wrote the same three articles (a news story, a scholarship listing and a technical guide)
from fixed fact sheets. Full drafts are in the per-model `.md` files beside this one.

| Model | File size | Peak memory | Load time | Generation speed | Average time per article | Average words |
|---|---|---|---|---|---|---|
| Qwen3.5-2B Q4_K_M | 1.3 GB | 2.5 GB | 2 s | 20.0 tokens/s | 71 s | 586 |
| Gemma 4 E4B Q4_0 | 4.6 GB | 7.2 GB | 4 s | 11.9 tokens/s | 74 s | 303 |
| Qwen3.5-4B Q4_K_M | 3.0 GB | 5.4 GB | 4 s | 10.2 tokens/s | 118 s | 371 |

Quality gates applied to the benchmark drafts (scored checks out of 100; the scholarship deadline check is
not applicable in the benchmark):

| Model | News | Scholarship | Guide | Problems the gates caught |
|---|---|---|---|---|
| Qwen3.5-2B | 100, passes | 85 | 80, held | Calculated two new numbers in the guide's worked example; one dense scholarship draft |
| Gemma 4 E4B | 90, held (too short) | 85, held (too short) | 90 | Short drafts; repeats a fact several times |
| Qwen3.5-4B | 75, held | 85, held | 100, held (too short) | Copied 14 to 16% of the source's 8-word phrases; added speculative claims; ignored citation markers |

Decision: Qwen3.5-2B is the default for the daily run. It produced the most usable drafts, is twice as
fast as the others, and leaves the most memory free. Gemma 4 E4B is the second choice: its drafts were the
most faithful to the facts but often too short. Qwen3.5-4B wrote the most fluent prose but also the most
unsupported interpretation, which the gates reject.

Three articles per model is a small sample. Re-run the benchmark (Actions > Model benchmark) after a few weeks
of real runs, and compare with the hold rates in the daily reports.
