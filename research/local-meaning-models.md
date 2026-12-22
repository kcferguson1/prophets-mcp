# Which local meaning model and ranking method find the best passages?

Research for [#101](https://github.com/kcferguson1/prophets-mcp/issues/101) (map: [#98](https://github.com/kcferguson1/prophets-mcp/issues/98)). Written 2026-12-21 at commit `0c23ffc`. Model facts come from model cards and the `fastembed` 0.9.1 source. Retrieval and speed figures come from a small pilot run on this repo's own data (Apple M5, 16 GB; method and limits under [Pilot](#pilot-paragraph-to-cited-verse)).

## Answer

- **Fix first, for free: the query instruction is not being added.** `fetch.embed`'s docstring says "A query gets the model's search instruction added", but `fastembed` 0.9.1's `query_embed` just calls `embed` with no prefix (`fastembed/text/text_embedding_base.py`, lines 56-60). BGE's card gives the prefix `Represent this sentence for searching relevant passages: `. Adding it raised the pilot's hit@10 from **0.198 to 0.253** with the same model and the same stored vectors. Only queries change, so nothing needs re-embedding. Short questions may gain more or less than the paragraph queries tested here.
- **Best model in the pilot: EmbeddingGemma-300m** (`google/embeddinggemma-300m`). It **doubled bge-small's hit@10 (0.412 against 0.198)** and beat every other candidate, including the larger Qwen3-Embedding-0.6B. It is already in `fastembed` 0.9.1, so it needs no new dependency. It uses 768 numbers per text, so stored meanings grow from 99 MB to about 178 MB at int8. A query takes about 8 ms; a full re-embed takes roughly 1.3 hours on the M5. Its catch is the licence: the Gemma Terms of Use, not an open-source licence (see [Licences](#licences)).
- **A cheaper step: granite-embedding-small-english-r2** (Apache-2.0). Same 384 numbers as today, so **no database growth**, slightly faster than bge-small, and hit@10 0.290 (+46% over today, +15% over bge-small with the instruction).
- **Matryoshka truncation works but costs quality.** EmbeddingGemma cut to 256 numbers (72 MB at int8) still scored 0.360, above every other model at full size. Cutting non-Matryoshka models such as bge-small hurts more.
- **int8 storage, as the server does now, costs nothing measurable.** Every model scored within ±0.01 of its float32 score.
- **Re-ranking with a cross-encoder helps, but less than a better first model, and it is slow on CPU.** The best re-ranker tested, `jina-reranker-v1-turbo-en`, lifted bge-small's hit@10 from 0.198 to 0.280 and added about 0.33 seconds to a short query. Swapping the first model to granite-small-r2 gains as much (0.290) with no added time, and EmbeddingGemma gains far more (0.412). Re-ranking on top of a better first model was not tested.
- **Not worth it here:** Qwen3-Embedding-0.6B-Q (good on public benchmarks, but below EmbeddingGemma in the pilot, 6× slower to embed, 231 ms a query, 2.1 GB peak memory) and mxbai-embed-large-v1 (no better than bge-base, 1024 numbers, 2.1 GB peak).

## What the server does today

- `fetch.embed` loads `BAAI/bge-small-en-v1.5` through `fastembed.TextEmbedding` (the ONNX int8 build `Qdrant/bge-small-en-v1.5-onnx-Q`, 64 MB in `models/`). `fetch.compact` stores each vector as 384 signed bytes in the `meanings` table.
- `server.meanings` loads all vectors of a table into one numpy int8 array. `server.closest` scores every row by dot product, keeps those at or above `MIN_MEANING = 0.70`, and `server.blend` merges them with the FTS5 keyword ranking by reciprocal rank fusion (`fused`, `RRF_K = 60`).
- `server.related_passages` reuses a stored paragraph vector as the query (passage-to-passage), so it never calls the model.
- Database read-only, 2026-12-21: 164,581 paragraphs (151,197 distinct texts) and 42,033 verses, all 206,614 with meanings. The `meanings` table takes **98.5 MB** of the 395 MB file (`dbstat`): 384 bytes of vector plus about 93 bytes of row overhead each. Paragraphs average 295 characters; 89 are over 2,000 characters, roughly where a 512-token limit starts to cut text.
- Thresholds such as `MIN_MEANING = 0.70` are tuned to bge-small's scores. **Any model change needs that threshold re-tuned**, since other models spread their cosine scores differently.

## Candidates

Every model below is already in `fastembed` 0.9.1's supported list (`TextEmbedding.list_supported_models()` and `TextCrossEncoder.list_supported_models()`), so it loads with the same one-line `TextEmbedding(name, ...)` the project uses now. "Disk" is the measured download in the `fastembed` cache. "DB" is the `meanings` table for 206,614 rows at int8 (1 byte per number) plus row overhead. "Peak" is the pilot process's maximum resident memory (`/usr/bin/time -l`), which includes Python, the data and the 10,543-verse float32 matrix, so read it as an upper bound for the server.

| Model | Licence | Disk | Numbers | DB at int8 | Max tokens | Public benchmark (retrieval) | Pilot hit@10 | Embed speed (verses/s · paragraphs/s) | Short query | Peak |
|---|---|---|---|---|---|---|---|---|---|---|
| bge-small-en-v1.5 (today) | MIT | 64 MB | 384 | 99 MB | 512 | MTEB v1 51.68; MTEB-v2 retrieval 53.9 | 0.198 | 184 · 68 | 2.4 ms | 0.64 GB |
| bge-small-en-v1.5 + query instruction | MIT | 64 MB | 384 | 99 MB | 512 | same | **0.253** | 177 · 64 | 3.5 ms | 0.59 GB |
| granite-embedding-small-english-r2 | Apache-2.0 | 188 MB | 384 | 99 MB | 8,192 | MTEB-v2 retrieval 53.9; BEIR 50.9 | **0.290** | 224 · 89 | 2.6 ms | 0.95 GB |
| nomic-embed-text-v1.5-Q | Apache-2.0 | 132 MB | 768 (Matryoshka) | 178 MB | 8,192 | MTEB v1 average 62.28 | 0.310 | 81 · 32 | 5.8 ms | 1.2 GB |
| bge-base-en-v1.5 | MIT | 208 MB | 768 | 178 MB | 512 | MTEB v1 53.25; MTEB Eng v2 retrieval 54.8 | 0.325 | 48 · 17 | 10.4 ms | 1.1 GB |
| mxbai-embed-large-v1 | Apache-2.0 | 1.2 GB | 1024 (Matryoshka) | 231 MB | 512 | MTEB Eng v2 retrieval 55.4 | 0.307 | 29 · 11 | 18.2 ms | 2.1 GB |
| Qwen3-Embedding-0.6B-Q | Apache-2.0 | 1.1 GB | 1024 (Matryoshka, 32-1024) | 231 MB | 32,768 | MTEB Eng v2 retrieval 61.83 | 0.367 | 14 · 5.7 | 231 ms | 2.1 GB |
| **EmbeddingGemma-300m** | Gemma Terms | 1.2 GB | 768 (Matryoshka 512/256/128) | 178 MB | 2,048 | MTEB Eng v2 mean 69.67; retrieval 55.7 | **0.412** | 86 · 36 | 7.8 ms | 1.6 GB |

The public benchmarks are not all the same suite, so compare within a column only where the suite matches. MTEB v1 (BGE card) and MTEB English v2 (Qwen3 and EmbeddingGemma cards, EmbeddingGemma paper) score differently. The granite card's "MTEB-v2 Retrieval (10)" column puts bge-small and granite-small level at 53.9. On public English retrieval benchmarks every candidate except Qwen3 is within about 2 points of bge-base. The pilot shows much larger gaps on this collection's scripture English, which is why a test on our own data matters more than the leaderboard.

### Smaller vectors: Matryoshka and int8

Same pilot, hit@10, stored as int8 (the server's `compact`) and, where shown, cut to the first N numbers and re-normalised:

| Model | full float32 | full int8 | 512 int8 | 256 int8 |
|---|---|---|---|---|
| bge-small (+instr.) | 0.253 | 0.255 | – | 0.198 |
| bge-base | 0.325 | 0.318 | 0.295 | 0.273 |
| granite-small-r2 | 0.290 | 0.285 | – | 0.258 |
| nomic-v1.5-Q | 0.310 | 0.318 | 0.275 | 0.258 |
| mxbai-large | 0.307 | 0.310 | 0.297 | 0.260 |
| Qwen3-0.6B-Q | 0.367 | 0.370 | 0.347 | 0.287 |
| EmbeddingGemma | 0.412 | 0.415 | 0.395 | 0.360 |

- int8 is free: every row changes by 0.01 or less, in line with the project's own earlier prototype ("kept 93 of 100 top-10 meaning results unchanged", `fetch.compact`). EmbeddingGemma's own quantisation-aware int8/int4 weights lose 0.2-0.4 points on MTEB Eng v2 (paper Table 1).
- Matryoshka cuts cost more on this task than the model cards suggest. EmbeddingGemma's card shows 69.67 → 68.37 (768 → 256) on MTEB Eng v2, about 2% lower; in the pilot the same cut lost 13% of hits. 256 numbers still beat every other model at full size, so it is a fallback if memory is tight, not the default.
- Binary vectors (1 bit per number) with rescoring are described in the Sentence Transformers docs as keeping "up to ~96%" of retrieval quality with 32× less memory. At 206,614 rows even float32 768 numbers is only 635 MB of vector data, so the database budget doesn't need it. Not tested.

### Database and memory growth (206,614 rows)

| Stored as | `meanings` table | Database total (from 395 MB) |
|---|---|---|
| 384 int8 (today) | 99 MB | 395 MB |
| 256 int8 | 72 MB | ~368 MB |
| 512 int8 | 125 MB | ~421 MB |
| 768 int8 | 178 MB | ~474 MB |
| 1024 int8 | 231 MB | ~527 MB |
| 768 float32 | 654 MB | ~950 MB |
| 1024 float32 | 865 MB | ~1.16 GB |

All fit the 2 GB budget. The server holds the same vector bytes in memory (`server.meanings`), so a 768-number model adds about 80 MB of RAM for vectors, plus the model itself (about 1.2 GB on disk for EmbeddingGemma, loaded on first search).

### Re-embedding time (rough, M5)

From the pilot's rates (paragraph rate measured on paragraphs of 25+ words, so somewhat pessimistic for the average): 151,197 distinct paragraph texts and about 42,000 verses.

| Model | Full re-embed |
|---|---|
| granite-small-r2 | ~30 min |
| bge-small | ~40 min |
| EmbeddingGemma | ~1.3 h |
| nomic-v1.5-Q | ~1.5 h |
| bge-base | ~2.7 h |
| Qwen3-0.6B-Q | ~8 h |

A weekly update adds about 1,000 paragraphs, which is under a minute for any of these except Qwen3.

## Re-ranking (cross-encoder)

A cross-encoder reads the query and a passage together and outputs one relevance score. BGE's card calls it "more accurate but less efficient" than an embedding model and suggests using it to re-rank an embedding model's top-k. The pilot re-ranked bge-small's (no instruction) top 50 for each query; the ceiling is therefore bge-small's hit@50 of 0.357.

| Re-ranker | Licence | MRR@10 | hit@10 | Time to re-rank 50, paragraph query | Time to re-rank 50, short query |
|---|---|---|---|---|---|
| none (bge-small alone) | – | 0.118 | 0.198 | – | – |
| ms-marco-MiniLM-L-6-v2 | Apache-2.0 | 0.160 | 0.250 | 0.65 s | 0.29 s |
| **jina-reranker-v1-turbo-en** | Apache-2.0 | **0.194** | **0.280** | 0.74 s | 0.33 s |
| bge-reranker-base | MIT | 0.154 | 0.268 | 3.2 s | 1.6 s |
| bge-reranker-v2-m3 (int8) | Apache-2.0 | not measured: too slow on this machine | – | – | – |

- The larger `bge-reranker-base` was five times slower than the two small re-rankers and scored no better.
- **`bge-reranker-v2-m3` was too slow to measure.** It used about 172 minutes of CPU time (10,318 s user, at about 450% CPU, 6.8 GB peak) without finishing the 400 queries, and was stopped. That is itself the finding: it is not practical on a laptop CPU. Its 12.3-hour wall time crossed hours of laptop sleep and means nothing.
- **Timings and sleep:** speeds here are the script's own per-call medians, not wall time. The `bge-reranker-base` run was kept awake with `caffeinate`, and the power log shows no sleep during it.
- Every tool answers in under 0.3 seconds today, so a small re-ranker would about double a search's tool time. Tool time is about 3% of an answer, so the cost is small if the gain is real.

- The Sentence Transformers card for `ms-marco-MiniLM-L6-v2` gives 1,800 docs/s, measured on a V100 GPU; the pilot got about 175 pairs/s on the M5's CPU for short queries.
- Re-ranking is trained on web search (MS MARCO) for most of these models. The pilot tests a sermon paragraph against KJV verses, which is far from that training data.
- `fastembed` 0.9.1 has `TextCrossEncoder` with these models, so re-ranking needs no new dependency either.

## Licences

- MIT: bge-small, bge-base, bge-reranker-base. Apache-2.0: granite-small-r2, nomic-v1.5, mxbai-large, Qwen3-Embedding, ms-marco-MiniLM, jina-reranker-v1-turbo-en, bge-reranker-v2-m3.
- **EmbeddingGemma: Gemma Terms of Use.** The terms allow use and redistribution under the agreement, bar the uses in the Gemma Prohibited Use Policy, require passing those restrictions on and including a notice when redistributing, and say Google may restrict use "remotely or otherwise" where it believes the agreement is broken. For one person's private study on their own machines this is no practical obstacle. It matters if the model file is ever bundled in the ready-made download (it isn't today: `models/` is fetched separately) or the server is hosted for a group.
- `jina-reranker-v2-base-multilingual` and `jina-embeddings-v3` are CC BY-NC 4.0 (non-commercial) and were not considered.

## Pilot: paragraph to cited verse

The collection already holds Church-made links: 145,614 citations from a talk paragraph to a verse. The pilot used them as a free answer key.

- **Queries:** 400 paragraphs (fixed seed) of 25 or more words that cite 1 to 3 verses, keeping only *allusions*: paragraphs that share no run of 5 words with any verse they cite. Quotations were dropped because word search already finds those.
- **Corpus:** the 543 verses those paragraphs cite plus 10,000 other verses picked at random: 10,543 verses.
- **Score:** a query counts as a hit@10 if any verse it cites is in the model's top 10 (hit@50 likewise); MRR@10 is the mean of 1/rank of the first cited verse.
- **Prefixes:** each model's own card prefix (`search_query:`/`search_document:` for nomic; `task: search result | query:` and `title: none | text:` for EmbeddingGemma; an `Instruct: … Query:` line for Qwen3; BGE's sentence for bge-base and mxbai; none for granite).
- Embedding batch size 8, as in `fetch.embed`; `fastembed` 0.9.1, onnxruntime 1.31.1, CPU only.

Full results (MRR@10 / hit@10 / hit@50, float32 vectors):

| Model | MRR@10 | hit@10 | hit@50 |
|---|---|---|---|
| bge-small (today) | 0.118 | 0.198 | 0.357 |
| bge-small + instruction | 0.135 | 0.253 | 0.398 |
| granite-small-r2 | 0.164 | 0.290 | 0.460 |
| mxbai-large | 0.179 | 0.307 | 0.480 |
| nomic-v1.5-Q | 0.184 | 0.310 | 0.472 |
| bge-base | 0.198 | 0.325 | 0.490 |
| Qwen3-0.6B-Q | 0.222 | 0.367 | 0.583 |
| **EmbeddingGemma** | **0.246** | **0.412** | **0.618** |

### What the pilot does not show

- **Only one of the three jobs.** It measures paragraph-to-verse (an allusion finder), not a short question to a talk paragraph, and not talk paragraph to talk paragraph (`related_passages`). There is no answer key for those in the database yet.
- **No keyword blend.** Production fuses FTS5 with meaning search. Allusions with no shared 5-word run are where meaning search matters most, so the gaps here are probably larger than what users would see.
- **400 queries.** A gap of about 0.03 in hit@10 is within noise (one standard error at p ≈ 0.3 is about 0.023). The order bge-small < granite < bge-base/nomic/mxbai < Qwen3 < EmbeddingGemma is clear at the ends, less so in the middle.
- **One machine.** Speeds are from an M5 laptop. The Mac mini's chip wasn't checked; an older M-series chip will be slower. CoreML (Apple's Neural Engine) is included in the macOS onnxruntime wheel but must be registered explicitly; untested, and its docs warn dynamic shapes may run slower.

## Worth testing

1. **Add BGE's query instruction to `fetch.embed` (query side only).** One line, no re-embed, +28% hits in the pilot. Re-check `MIN_MEANING`, since scores shift with the prefix.
2. **EmbeddingGemma-300m at 768 int8**, with its query and document prompts. Biggest gain; +80 MB of database; ~1.3 h one-time re-embed; ~8 ms a query. Decide on the Gemma Terms first.
3. **granite-embedding-small-english-r2** if the licence or the re-embed time matters more: Apache-2.0, no database growth, a ~30-minute re-embed, +46% hits.
4. **`jina-reranker-v1-turbo-en` over the top 50, last and only if still needed.** Test it on top of whichever first model wins, since its gain was only measured over bge-small. Skip `bge-reranker-base` (slow, no better).

**How to test cheaply:** build a yardstick from the database itself, with no labelling:

- *Question to passage:* the 15 answer tests in `test_prophets.py`, plus questions whose expected talk is known.
- *Passage to verse:* this pilot (`bench.py`, below), scaled to all 42,033 verses.
- *Passage to passage:* two paragraphs that cite the same verse and were given by different speakers count as a parallel. Score `related_passages` by how often its top 6 contain one.

Embed a copy of the database in a scratch folder (`fetch.py` with `MODEL` and `DIMENSIONS` changed), run the yardstick against both copies, and compare. The server and the real database stay untouched until a model wins.

### Command used

```sh
# From a checkout, read-only against the main prophets.db; models cached in a scratch folder
uv run python bench.py embed BAAI/bge-small-en-v1.5          # once first: writes bge-small's top 50 for the re-rankers
uv run python bench.py embed google/embeddinggemma-300m       # each model, under /usr/bin/time -l for peak memory
uv run python bench.py rerank Xenova/ms-marco-MiniLM-L-6-v2   # each re-ranker
```

`bench.py` (scratch, not committed) builds the query set from `citations`, `passages` and `verses` with `sqlite3` in `mode=ro`, embeds with `fastembed.TextEmbedding(...).embed(batch_size=8)`, normalises, and scores by dot product. Re-rankers use `fastembed.rerank.cross_encoder.TextCrossEncoder.rerank(query, docs, batch_size=50)`.

## Sources

- BGE model card (scores, query instruction, reranker advice): https://huggingface.co/BAAI/bge-small-en-v1.5
- granite-embedding-small-english-r2 card (BEIR, MTEB-v2 retrieval for bge-small and granite, licence, 8,192 tokens): https://huggingface.co/ibm-granite/granite-embedding-small-english-r2
- EmbeddingGemma card (Matryoshka and QAT scores, prompts, no float16): https://huggingface.co/google/embeddinggemma-300m
- EmbeddingGemma paper, Tables 1, 5 and 7 (MTEB Eng v2 retrieval for sub-500M models; quantisation): https://arxiv.org/html/2509.20354v3
- Qwen3-Embedding-0.6B card (MTEB Eng v2, MRL 32-1024, instruction format): https://huggingface.co/Qwen/Qwen3-Embedding-0.6B
- nomic-embed-text-v1.5 card (Matryoshka table, prefixes): https://huggingface.co/nomic-ai/nomic-embed-text-v1.5
- ms-marco-MiniLM-L6-v2 card (TREC DL / MS MARCO scores, V100 speed): https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2
- bge-reranker-v2-m3 card (0.6B, Apache-2.0; BEIR results only as images): https://huggingface.co/BAAI/bge-reranker-v2-m3
- Sentence Transformers, embedding quantization: https://sbert.net/examples/sentence_transformer/applications/embedding-quantization/README.html
- Gemma Terms of Use: https://gemma.ai/resources/terms/
- onnxruntime CoreML execution provider: https://onnxruntime.ai/docs/execution-providers/CoreML-ExecutionProvider.html
- `fastembed` 0.9.1 source in `.venv` (`text/text_embedding_base.py` `query_embed`; model lists in `text/*.py` and `rerank/cross_encoder/*.py`)

## Unconfirmed

- The column mapping of the EmbeddingGemma paper's Table 7 (headers were garbled in the HTML; retrieval 55.7, bge-base 54.8, mxbai 55.4 are read from value order).
- bge-reranker-v2-m3's published BEIR gains (shown only as images on its card), and its pilot score (it did not finish).
- Speeds and memory on the Mac mini; CoreML acceleration.
- Whether a re-ranker still helps on top of EmbeddingGemma or granite.
- Whether the gains hold for short questions and for passage-to-passage parallels (no answer key yet).
- Whether a smaller EmbeddingGemma ONNX build (q8/q4 weights from `onnx-community`) loads through `fastembed`'s `add_custom_model`; `fastembed` uses the float32 `onnx/model.onnx`.
