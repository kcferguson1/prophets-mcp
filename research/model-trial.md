# The model trial: EmbeddingGemma against granite

Trial for [#129](https://github.com/kcferguson1/prophets-mcp/issues/129), run 2026-12-22 on the Apple M5 laptop (10 cores, 16 GB) against a copy of `prophets.db` with verse footnotes (164,581 paragraphs, 42,033 verses). Rules from #110 and #117.

## Result: neither model wins

Both fail the rule that **no single yardstick question loses a must-find**. EmbeddingGemma also finds fewer must-finds in the top 10 than today's model. The shipped model stays `bge-small-en-v1.5` at `MIN_MEANING = 0.70`. No shipped code was changed.

| | Today (shipped) | Today, bar by the rule | granite-small-r2 | EmbeddingGemma-300m |
|---|---|---|---|---|
| `MIN_MEANING` (one rule for bars) | 0.70 (shipped) | 0.66 | 0.84 | 0.40 |
| Must-finds, top 10 (of 65) | **18** | 19 | 20 | 17 |
| Must-finds, top 50 (of 65) | **32** | 34 | 33 | 36 |
| Without cross-references, top 10 / top 50 | 13 / 27 | 14 / 29 | 15 / 28 | 12 / 31 |
| Questions losing a must-find vs today | – | 0 | 4 | 4 |
| Same-verse check (500 paragraphs) | 247 (49.4%) | 246 (49.2%) | 244 (48.8%) | 293 (58.6%) |
| Related-verse guard (94 verses) | 21 (22%) | 22 (23%) | 25 (27%) | 25 (27%) |
| Warm search, median / slowest | 130 / 150 ms | 143 / 176 ms | 107 / 125 ms | 145 / 170 ms |
| Model step of a search, median | 2.9 ms | 3.2 ms | 2.7 ms | 8.5 ms |
| Database after `VACUUM` | 438.6 MB | same | 438.6 MB | 522.5 MB (+84 MB) |
| Model download | 64 MB | same | 188 MB | 1.2 GB |
| Full rebuild on this Mac | – | – | 19.7 min | 2 h 26 min wall, of which much was sleep (5.1 CPU-hours) |
| Peak memory, rebuild | – | – | 3.1 GB | 2.7 GB |

"Today's model" in the rules is the shipped one: 18 and 32. The rule for bars applied to today's model gives 0.66 (19 and 34). It is shown for comparison only; this ticket doesn't change the shipped bar.

## The rules, one by one

**granite-embedding-small-english-r2**

- More must-finds in total: **yes**. 20 against 18 in the top 10, 33 against 32 in the top 50.
- No question loses a must-find: **fails**, on 4 questions.
  - Plural marriage: the Kirtland and Nauvoo essay drops from top 10 to top 50.
  - Moroni 10:4-5: two must-finds drop from top 10 to top 50 (the Hinckley Teachings chapter and the Come, Follow Me lesson). One other rises.
  - Repentance talk: one drops from top 50 to nowhere (another rises).
  - Teaching youth about the Sabbath: one drops from top 50 to nowhere.
- Under half a second: **yes**, 125 ms at the slowest.
- `related` no worse on the same-verse check: **fails narrowly**. 244 against 247 of 500. Paired, granite alone finds 47 and today's model alone finds 50. That is well inside the noise (one standard error is about 2.2 points), but the rule says "no lower", and it is lower.

**EmbeddingGemma-300m** (768 numbers, one byte each)

- More must-finds in total: **fails at the top 10** (17 against 18). It does pass at the top 50 (36 against 32).
- No question loses a must-find: **fails**, on 4 questions.
  - Sabbath over the decades: "The Sabbath and the Sacrament" goes from top 50 to nowhere, and one more drops from top 10 to top 50.
  - Moroni 10:4-5: the Come, Follow Me lesson drops from top 10 to top 50.
  - Teaching youth about the Sabbath: one drops from top 10 to top 50.
  - Stories of forgiveness: one drops from top 10 to top 50.
- Under half a second: **yes**, 170 ms at the slowest.
- `related` no worse: **yes, and clearly better**. 293 against 247 of 500. Paired, EmbeddingGemma alone finds 72 and today's model alone finds 26.

**EmbeddingGemma against granite** (moot, since neither is kept). The "clearly more" margin is 6% of 65 must-finds, rounded up: **4**. EmbeddingGemma has 3 *fewer* in the top 10 than granite, so granite would win that comparison.

**Mac mini limits** (model step under 50 ms, rebuild under 6 hours): **not measured**. They wait for Remote Login on the Mac mini, about 2026-12-28. On this Mac the model step is 2.7 ms for granite and 8.5 ms for EmbeddingGemma.

## Worth knowing

- **EmbeddingGemma is the stronger meaning model, but the yardstick shows it only partly.** It is best at finding parallels, on both the same-verse check and the guard, and has the most must-finds in the top 50. But it is worst at the top 10 for these short questions. The pilot in #101 measured paragraph-to-verse matching, which is closer to the same-verse check than to short questions.
- **Only the top 10 and the per-question rule decide.** Several of each model's losses are a single must-find slipping from top 10 to top 50 while another rises on the same question. If one swap on a 65-item list should not count as a loss, that is the user's call. The rule as written counts it.
- **granite needs a code change if it is ever adopted.** Its ONNX build returns vectors that aren't unit length (fastembed's own model note says so). The server's scores assume they are. The harness normalises every vector; `fetch.embed` does not.
- **The bars differ widely by model.** 0.84 for granite, 0.40 for EmbeddingGemma. Neither model's scores are comparable with 0.70.

## Downloads and instructions

- **Question and passage instructions**, taken from each model's own card, not from memory. `fastembed` 0.9.1 applies none of them: `query_embed` just calls `embed`, and the built-in class adds no prompt. So the harness adds them.
  - EmbeddingGemma: `task: search result | query: ` before a question and `title: none | text: ` before a passage. These are the card's "Retrieval" prompts with its default title.
  - granite: none. Its card gives no instruction.
  - Today's model: none, as shipped. Its instruction was tried and not kept in #122.
- **Where the models came from.** Both are in `fastembed` 0.9.1's built-in list, so no custom-model route was needed. `fastembed` downloads them from Hugging Face's `onnx-community` conversions:
  - `onnx-community/embeddinggemma-300m-ONNX` at `5090578`
  - `onnx-community/granite-embedding-small-english-r2-ONNX` at `1dc7835`
  - Each conversion's card names the official model as its `base_model`.
- **This doesn't fully meet "official pages only".** The official pages (`google/embeddinggemma-300m`, `ibm-granite/granite-embedding-small-english-r2`) carry no ONNX file. Google's is also gated: it needs a Hugging Face sign-in to accept the Gemma terms. So the ONNX build is the only form the shipped code could use, and the only one that downloads without a sign-in.
- **What was downloaded.** Only `config.json`, tokenizer files, `onnx/model.onnx` and `onnx/model.onnx_data`. No code files. Each graph takes `input_ids` and `attention_mask` and returns `sentence_embedding` (384 or 768 numbers).
- **No sign-in was used.** No Hugging Face token existed or was sent (`HF_TOKEN` unset, `HF_HUB_DISABLE_IMPLICIT_TOKEN=1`). EmbeddingGemma downloaded in full anyway, so a fresh machine needs no sign-in.

## Rebuild estimate before rebuilding

Each model was timed on every distinct text, sorted by length as `fill_meanings` embeds them. The texts were cut into 10 equal slices, plus the 64 longest. 64 consecutive texts from the middle of each slice were embedded, and each slice's time is its rate times its size.

| | Shortest slice | Middle slice | Longest slice (median 737 characters) | 64 longest (median 2,434 characters) | Estimate |
|---|---|---|---|---|---|
| granite, ms a paragraph | 1.5 | 5.6 | 12.5 | 114 | 0.27 h |
| EmbeddingGemma, ms a paragraph | 5.4 | 16.7 | 34.8 | 263 | 0.80 h |

Peak memory while sampling was 4.0 GB for granite and 2.7 GB for EmbeddingGemma. Granite's long, 8,192-token texts cost it more memory. Neither model was near 4 hours, so both were rebuilt in full. A partial rebuild wasn't needed, and wouldn't have been sound: meaning search ranks every paragraph against every other, so any paragraph left with old meanings could change the rankings.

The estimate is a little low, because the middle of the last slice understates its long tail. Granite's real rebuild took 19.7 minutes. EmbeddingGemma's took 2 h 26 min of wall time, but the laptop was on battery with its lid closed and slept for much of it. Its 5.1 CPU-hours at the roughly 5 cores it uses match the estimate. Both ran at `nice 10`, one at a time.

## How to reproduce

From a checkout, each model on its own copy (`cp -c` clones it on APFS):

```sh
T=/some/scratch; for m in bge granite gemma; do mkdir -p $T/$m; cp -c prophets.db $T/$m/; done; cp -c -R models $T/bge/
uv run python research/model-trial.py granite $T/granite/prophets.db download   # likewise gemma; no sign-in
uv run python research/model-trial.py granite $T/granite/prophets.db sample     # timing and rebuild estimate
nice -n 10 uv run python -u research/model-trial.py granite $T/granite/prophets.db fill   # resumable
uv run python research/model-trial.py granite $T/granite/prophets.db bars       # prints "Bar by the rule"
uv run python research/model-trial.py granite $T/granite/prophets.db score 0.84
```

How the harness works:

- `research/model-trial.py` patches `fetch.MODEL`, `fetch.DIMENSIONS`, `fetch.MEANING_MODEL`, `fetch.embed` (instructions and normalising) and the server's bars. It never edits them.
- It scores with `yardstick.py`'s own `QUESTIONS`, `searched` and `guard`. A sanity run of today's model at 0.70 reproduces `uv run yardstick.py`: 18 and 32, guard 21 of 94.
- **Bars:** from 0.95 down in steps of 0.01, the first bar at which no must-find is placed worse than with no bar at all. `MIN_RELATED_VERSE` follows `MIN_MEANING`, as in `server.py`.
- **Same-verse check:**
  - Eligible paragraphs: those citing a verse that a paragraph by a different speaker also cites. There are 33,639.
  - Sample: 500 of them, drawn with `random.Random(129)`.
  - A hit: `related`'s top 6 holds a paragraph by another speaker that cites one of the same verses.
  - How much it varies: one standard error is about 2.2 points. Hits per block of 100 ranged 45 to 53 for today's model, 46 to 52 for granite and 54 to 65 for EmbeddingGemma.
- **Speed:** each of the 13 yardstick questions through `search` (10 results), after a warm-up. A changed string each time, so the model step is included.

## Not measured

- The Mac mini limits (model step, full rebuild). They wait for Remote Login, about 2026-12-28.
- A clean EmbeddingGemma rebuild wall time on this Mac (the laptop slept through it).
- Answers: no `yardstick.py --ask` and no `evals.py`. Only where the tools place must-finds was scored, not what Claude writes.
- EmbeddingGemma with a real passage title instead of `none` (its card says a title helps). Meanings are stored once per distinct text, and one text can sit under several titles.
- Smaller forms of EmbeddingGemma (Matryoshka cuts, q8/q4 weights), and any re-ranker (left out by #110).
