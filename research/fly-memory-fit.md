# Does the server fit on Fly.io's smallest machine with meaning search?

Research for [#17](https://github.com/kcferguson1/prophets-mcp/issues/17) (map: [#12](https://github.com/kcferguson1/prophets-mcp/issues/12)). Measured 2026-12-15 at commit `848735d`.

## Answer

- **The server alone fits a 512 MB machine, not a 256 MB one.** RSS is about 80-90 MB at rest. It rises to 320-350 MB once meaning search has loaded the embedding model and the stored vectors.
- **The weekly update does not fit 512 MB or 1 GB as the code stands.** `server.py` starts `fetch.py` as a second process on the same machine. Its embedding step (`batch_size=256`) peaked at **1.6 GB** for one General Conference's 984 new paragraphs and at **5.8 GB** for the 4,014 longest paragraphs. On a 512 MB or 1 GB machine, that process would be killed for running out of memory.
- **Lowering the embedding batch size fixes most of it.** For the same conference, `batch_size=32` peaked at 378 MB and `batch_size=8` at 274 MB. This is a one-line change in `fetch.embed`, left for a follow-on ticket.
- **Recommendation: shared-cpu-1x with 1 GB, always on, about $6.85 a month** ($6.70 machine plus $0.15 for a 1 GB volume). It needs the batch size lowered to 8-16 so the server (~350 MB) and an update (~275-450 MB) fit together. If the database is instead built off-host and uploaded (the open "where the database lives" question in #12), **512 MB always on at about $3.84 a month** is enough. Both are under the $10 budget.
- **Auto-stop works with claude.ai, but it saves only a few dollars.** The extra cold start is about 3-6 s, far under claude.ai's 240 s tool-call timeout. The catch is that Fly stops an idle machine based on request traffic, so an update still running in the background can be cut off. Each update saves in batches and the next run picks up where it stopped, so nothing is lost, but updates finish slower and less predictably. With the budget room, always-on is the simpler choice.

## Local measurements

Machine: Apple M5, 16 GB, macOS (Darwin 27.2), arm64. Python environment from `uv sync` (mcp 2.3.0, fastembed 0.9.1, onnxruntime 1.31.1). Data: a copy of the main checkout's `prophets.db` (221.7 MB; 80,989 paragraphs and 42,033 verses, all with meanings) and `models/` (64 MB, `BAAI/bge-small-en-v1.5`).

### Server (`server.py --http`)

| | Run 1 (cold disk cache) | Run 2 |
|---|---|---|
| Port answering after process start | 0.50 s | 0.34 s |
| First `search` (loads model and vectors) | 2.30 s | 0.28 s |
| **Process start to first search answered** | **2.80 s** | **0.62 s** |
| RSS at rest, before any search | 90 MB | 81 MB |
| RSS after first search | 323 MB | 300 MB |
| RSS after 5 `search`, 2 `search_scriptures`, 1 `get_talk` | **345 MB** | **317 MB** |
| Later `search` calls | 48-74 ms | 59-87 ms |
| `search_scriptures` | 16-36 ms | 16-33 ms |

The jump after the first search comes from the ONNX model loading (fastembed/onnxruntime) plus the int8 meaning vectors held in memory. The vectors are about 123k × 384 bytes ≈ 47 MB (`server.py` `meanings()`). No update process ran during these runs; a fresh `prophets.checked` kept `update_if_stale` from starting one.

### Weekly update (`fetch.py --meanings`, the embedding step)

On a scratch copy, meanings were deleted for a set of paragraphs, then refilled with `/usr/bin/time -l`:

| Paragraphs re-embedded | Peak RSS (`batch_size=256`, as in the code) |
|---|---|
| The 2026-10 General Conference (984 unique texts, longest 970 chars) | **1.67 GB** (10 s) |
| The 4,096 longest paragraphs (4,014 unique, up to 2,513 chars) | **5.78 GB** (116 s) |

The same texts embedded directly with fastembed at smaller batch sizes:

| Texts | batch 256 | batch 32 | batch 8 |
|---|---|---|---|
| 2026-10 conference (984) | 1,591 MB | 378 MB | 274 MB |
| The 1,024 longest paragraphs | not run | 962 MB | 452 MB |

The mechanism: fastembed pads each batch to its longest text, and onnxruntime holds attention activations for the whole batch at once. Activation memory therefore grows with batch size times sequence length squared. `fill_meanings` sorts texts shortest first, so the last batch is the most expensive.

### Caveats

- **macOS arm64, not Linux x86.** Fly machines run Linux on x86-64. RSS from onnxruntime and numpy should be in the same range, but it can differ by tens of MB (different allocator and wheels). The model also loads slower on a shared vCPU than on an M5, so expect a first search of a few seconds there. Not checked: Docker was installed but its daemon wasn't running.
- RSS doesn't count SQLite's file cache, which the kernel keeps. On a small machine that cache competes for the same RAM, so leave headroom.
- RSS was sampled every second, so a short spike during a search could be missed. A search's extra memory is one 8,192-row float slice at a time, about 12 MB.

### Commands used

```sh
# Copy the data read-only into scratch (an update lock file was present in the main checkout)
sqlite3 "file:$MAIN/prophets.db?mode=ro" ".backup $S/fly/prophets.db"
cp -R "$MAIN/models" $S/fly/ && touch $S/fly/prophets.checked

# Server: start, time to port, RSS at rest, timed MCP tool calls (JSON-RPC tools/call over
# streamable HTTP, stateless), then RSS. Script: scratch measure.py, summarised:
PROPHETS_DB=$S/fly/prophets.db PORT=8765 HF_HUB_OFFLINE=1 uv run python server.py --http
curl -s http://127.0.0.1:8765/mcp -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search","arguments":{"query":"faith in hard times"}}}'
ps -o pid,rss,vsz,command -p <server pid>

# Update: delete some meanings in a second copy, then refill and record peak memory
sqlite3 $S/upd/prophets.db "DELETE FROM meanings WHERE tbl='passages' AND id IN
  (SELECT rowid FROM passages WHERE source='General Conference' AND date='2026-10')"
PROPHETS_DB=$S/upd/prophets.db HF_HUB_OFFLINE=1 /usr/bin/time -l .venv/bin/python fetch.py --meanings

# Batch-size comparison (same texts, fastembed directly, ru_maxrss)
TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=models, local_files_only=True).embed(texts, batch_size=N)
```

## Fly.io facts

From [Fly.io pricing](https://docs.fly.io/about/pricing) (prices are for `iad` and `ewr`, Fly's cheapest regions; "Machine prices vary by region"):

| Item | Price |
|---|---|
| shared-cpu-1x, 256 MB, running all month | $2.19/mo |
| shared-cpu-1x, 512 MB | $3.69/mo |
| shared-cpu-1x, 1 GB | $6.70/mo |
| shared-cpu-2x, 2 GB | $13.39/mo |
| Extra RAM beyond a preset | $6.00/GB/mo |
| Stopped or suspended machine | $0.15/GB/mo of root filesystem only |
| Volume | $0.15/GB/mo of provisioned size, attached or not |
| Volume snapshots | $0.08/GB/mo, first 10 GB free each month |
| Outbound data, North America and Europe | $0.02/GB |
| IPv4 | shared IPv4 and IPv6 free; dedicated IPv4 $2/mo, optional |
| Free allowance | Free plan: "$5 of usage (with a card)" a month, personal organizations only; $1 of credit for new accounts without a card |

The free allowance would cover the 512 MB plan entirely, and most of the 1 GB plan, if this runs in a personal organization on the Free plan. Confirm this when signing up, since plan terms change.

**Auto-stop and auto-start** ([docs](https://docs.fly.io/launch/autostop-autostart/)): `auto_stop_machines` is `"off"`, `"stop"` or `"suspend"`. The Fly Proxy stops a machine "when the app is idle for several minutes", and its check "runs every few minutes". With `auto_start_machines = true`, the proxy "starts a stopped Machine and routes the request to it". A cold start takes "about 2 seconds or more for common apps"; resuming a suspended machine takes "a few hundred milliseconds". `min_machines_running = 0` lets it scale to zero.

**Suspend** ([docs](https://docs.fly.io/reference/suspend-resume/)) requires ≤ 2 GB of memory and **no swap**. A suspended machine is billed like a stopped one (storage only). After resume, the clock can lag a few seconds and the machine may hold network connections the other side has closed.

**Swap** ([fly.toml reference](https://docs.fly.io/reference/configuration/)): top-level `swap_size_mb` "enables Linux swap on Machines" and "can help avoid out-of-memory crashes on brief spikes". It rules out suspend. It could let a 512 MB machine survive an update spike slowly, but at batch size 256 the spike is 1.6 GB or more, so swap would be thrashing for the whole update, not just a brief spike.

**claude.ai side** ([Build an MCP server for Claude](https://claude.com/docs/connectors/building)): claude.ai and Desktop allow "240 seconds per tool call". A Fly cold start (~2 s) plus this server's start and first search (0.6-2.8 s measured locally, slower on a shared vCPU) is well inside that. The server runs with `stateless_http=True`, so a request that lands on a freshly started machine needs no session.

## Monthly totals (1 GB volume, `iad`/`ewr`, before any free allowance)

| Option | Fits? | Monthly |
|---|---|---|
| 256 MB always on | No: the server alone uses ~350 MB | $2.34 |
| 512 MB always on, updates as coded | Server yes; update killed for lack of memory | $3.84 |
| 512 MB always on, database built off-host | Yes, ~160 MB headroom | **$3.84** |
| 1 GB always on, batch size 8-16 | Yes: ~350 MB server plus ~275-450 MB update | **$6.85** |
| 1 GB always on, updates as coded | No: the update peaks at 1.6 GB or more | $6.85 |
| 1 GB auto-stop | Same fit as above; pays only while running | $0.15/GB of image while stopped, plus $0.15 volume, plus running hours (≤ $6.85) |

Outbound data at $0.02/GB is negligible for a small group: a search answer is a few KB.

## Unconfirmed

- Memory and cold start on Linux x86 shared-cpu-1x. Measured only on macOS arm64.
- The Fly docs give no exact idle timeout before auto-stop, and don't say whether the proxy holds the first request while a machine boots. Their wording implies it does.
- The image size, which sets the stopped-machine charge. The `.venv` is 178 MB locally, and the model adds 64 MB if baked into the image.
- The free-allowance terms (the Free plan's $5 of usage) apply only to personal organizations and could change.
