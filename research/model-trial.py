"""The model trial's harness (#129): one meaning model on its own copy of the database, the shipped code unchanged.

uv run python research/model-trial.py KEY DB COMMAND [BAR]
  KEY: bge (today's model), granite or gemma. DB: that model's own copy of prophets.db; its models/ folder sits beside it.
  download            fetch the model (no sign-in) and list its files
  sample              time the model on the longest, middle and shortest texts and estimate a full rebuild
  fill                rebuild every meaning (fetch.fill_meanings; resumable: run it again after a stop)
  bars                the one rule for bars (#110): the highest MIN_MEANING keeping every must-find found with no bar
  score BAR           yardstick.py's must-finds and guard at that bar, plus the same-verse check, speed and size
The model and its card's question and passage instructions are set here by patching fetch and server, never by editing them.
"""

import json
import os
import random
import re
import resource
import sqlite3
import statistics
import sys
import time
from pathlib import Path

KEY, DBPATH, COMMAND = sys.argv[1:4]
os.environ["PROPHETS_DB"] = str(Path(DBPATH).resolve())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

import fetch  # noqa: E402

# (model, numbers, question instruction, passage instruction), each from the model's own card: fastembed 0.9.1 adds none.
SPECS = {
    "bge": ("BAAI/bge-small-en-v1.5", 384, "", ""),  # as shipped: its instruction was tried and not kept (#122)
    "granite": ("ibm-granite/granite-embedding-small-english-r2", 384, "", ""),  # card: no instruction
    "gemma": ("google/embeddinggemma-300m", 768, "task: search result | query: ", "title: none | text: "),
}
MODEL, DIMENSIONS, ASK, TEXT = SPECS[KEY]
fetch.MODEL, fetch.DIMENSIONS = MODEL, DIMENSIONS
fetch.MEANING_MODEL = f"{MODEL}, {DIMENSIONS} numbers"
_embed = fetch.embed


def embed(texts: list[str], query: bool = False) -> np.ndarray:
    # granite's ONNX build returns vectors that aren't unit length (fastembed's own note); the server's scores assume they are
    v = _embed([(ASK if query else TEXT) + t for t in texts], query)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


fetch.embed = embed

import server  # noqa: E402
import yardstick  # noqa: E402

server.DIMENSIONS = DIMENSIONS
HERE = Path(DBPATH).resolve().parent


def set_bar(bar: float) -> None:
    server.MIN_MEANING = server.MIN_RELATED_VERSE = bar
    skip, limit, _ = server.related_verses.__defaults__
    server.related_verses.__defaults__ = (skip, limit, bar)  # a default is fixed when the function is defined


def ro() -> sqlite3.Connection:
    fetch.connect().close()  # adds any table newer than the copy, as yardstick.py does
    return sqlite3.connect(f"file:{DBPATH}?mode=ro", uri=True)


def places(con, cross_refs: bool = True) -> dict:
    """Each question's must-finds as top 10, top 50 or nowhere, scored as yardstick.must_finds scores them; without
    cross_refs, a verse only related's cross-references return counts as not found."""
    out = {}
    for _, question, cites, wanted in yardstick.QUESTIONS:
        near, far = yardstick.searched(con, question, cites, 10), yardstick.searched(con, question, cites, 50)
        if not cross_refs:
            near, far = (*near[:3], [], *near[4:]), (*far[:3], [], *far[4:])

        def found(got, want) -> bool:
            if isinstance(want, tuple):
                return bool({yardstick.talk_id(u) for u in want} & (got[0] | got[1] | got[5]))
            return any(yardstick.is_verse(r, want) for refs in (got[2], got[3], got[4]) for r in refs)

        out[question] = ["top 10" if found(near, w) else "top 50" if found(far, w) else "nowhere" for w in wanted]
    return out


def totals(p: dict) -> tuple[int, int, int]:
    every = [x for v in p.values() for x in v]
    return every.count("top 10"), every.count("top 10") + every.count("top 50"), len(every)


def download():
    from fastembed import TextEmbedding

    os.environ.pop("HF_TOKEN", None)  # never sign in: what a fresh machine would see
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    TextEmbedding(MODEL, cache_dir=str(fetch.MODELS))
    for f in sorted(fetch.MODELS.rglob("*")):
        if f.is_file() and not f.is_symlink():
            print(f"{f.stat().st_size:>14,}  {f.relative_to(fetch.MODELS)}")
    for f in sorted(fetch.MODELS.rglob("*")):
        if f.is_symlink():
            print(f"link {f.relative_to(fetch.MODELS)}")


def sample():
    """Every distinct text, sorted by length as fill_meanings embeds them, cut into 10 equal slices plus the 64 longest;
    64 consecutive texts from the middle of each are timed, and each slice's time is its rate times its size."""
    con = ro()
    embed(["warm up"])
    estimate = 0.0
    for table in ("passages", "verses"):
        texts = sorted({t for (t,) in con.execute(f"SELECT text FROM {table}")}, key=len)
        n = len(texts)
        slices = [(i * n // 10, (i + 1) * n // 10) for i in range(10)]
        for a, b in slices + [(n - 64, n)]:
            mid = (a + b) // 2
            batch = texts[max(a, mid - 32):max(a, mid - 32) + 64]
            start = time.perf_counter()
            embed(batch)
            per = (time.perf_counter() - start) / len(batch)
            size = b - a
            if b - a != 64:
                estimate += per * size
            print(f"{table} texts {a:>7,}-{b:>7,}: {statistics.median(map(len, batch)):>6,.0f} characters, {per * 1000:7.1f} ms a text"
                  f"{'' if size == 64 else f', {per * size / 60:5.1f} min for the slice'}", flush=True)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**30  # bytes on macOS
    print(f"Estimated full rebuild: {estimate / 3600:.2f} hours. Peak memory: {peak:.2f} GB")


def fill():
    con = fetch.connect()
    fetch.fill_meanings(con)
    print("Done:", fetch.meaning_model(con), con.execute("SELECT tbl, COUNT(*) FROM meanings GROUP BY tbl").fetchall(), flush=True)


_queries: dict = {}


def cached_embed(texts, query=False):
    if not query:
        return embed(texts)
    key = tuple(texts)
    if key not in _queries:
        _queries[key] = embed(texts, True)
    return _queries[key]


def bars():
    """The one rule for bars (#110): from 0.95 down, the first bar at which no must-find is placed worse than with no bar."""
    fetch.embed = cached_embed  # the same question gives the same numbers; this only skips recomputing them
    con = ro()
    set_bar(-1.0)
    free = places(con)
    rank = {"top 10": 0, "top 50": 1, "nowhere": 2}
    print(f"No bar: top 10 {totals(free)[0]}, top 50 {totals(free)[1]} of {totals(free)[2]}", flush=True)
    for bar in [round(0.95 - i / 100, 2) for i in range(96)]:
        set_bar(bar)
        p = places(con)
        worse = [(q, i) for q in p for i, x in enumerate(p[q]) if rank[x] > rank[free[q][i]]]
        print(f"{bar:.2f}: top 10 {totals(p)[0]}, top 50 {totals(p)[1]}, {len(worse)} placed worse than with no bar", flush=True)
        if not worse:
            print(f"Bar by the rule: {bar:.2f}")
            return


def same_verse(con, n: int = 500, seed: int = 129) -> tuple[list[bool], int]:
    """The same-verse check (#110): paragraphs that cite a verse some other speaker's paragraph also cites, a fixed seeded
    sample; a hit when related's top 6 holds a paragraph by another speaker citing one of the same verses."""
    cites: dict = {}
    for url, para, chapter, verse in con.execute("SELECT url, para, chapter, verse FROM citations WHERE verse IS NOT NULL"):
        cites.setdefault((url, para), set()).add((chapter, verse))
    speakers: dict = {}
    for url, speaker in con.execute("SELECT DISTINCT url, speaker FROM passages"):
        speakers.setdefault(url, set()).add(speaker)
    by_verse: dict = {}
    for (url, para), verses in cites.items():
        for v in verses:
            by_verse.setdefault(v, set()).add(url)
    eligible = sorted(k for k, verses in cites.items() if k[0] in speakers and any(
        any(not speakers.get(u, set()) & speakers[k[0]] for u in by_verse[v]) for v in verses))
    chosen = random.Random(seed).sample(eligible, n)
    hits = []
    for url, para in chosen:
        text = server.related_passages(con, server.talk_id(url), para)
        found = re.findall(r"^## \d+\. .*¶(\d+)\n.*\nTalk ID: (.+)$", text, re.M)
        hits.append(any(cites.get((server.talk_link(tid), int(p)), set()) & cites[url, para]
                        and not speakers.get(server.talk_link(tid), set()) & speakers[url] for p, tid in found))
    return hits, len(eligible)


def score():
    bar = float(sys.argv[4])
    set_bar(bar)
    con = ro()
    p, alone = places(con), places(con, cross_refs=False)
    print(f"Bar {bar}: top 10 {totals(p)[0]}, top 50 {totals(p)[1]} of {totals(p)[2]}; without cross-references "
          f"top 10 {totals(alone)[0]}, top 50 {totals(alone)[1]}", flush=True)
    print(yardstick.guard(con), flush=True)
    hits, eligible = same_verse(con)
    parts = [sum(hits[i:i + 100]) for i in range(0, len(hits), 100)]
    print(f"Same-verse check: {sum(hits)} of {len(hits)} ({sum(hits) / len(hits):.1%}) from {eligible:,} eligible paragraphs; "
          f"per 100: {parts}", flush=True)
    questions = [q for _, q, _, _ in yardstick.QUESTIONS]
    server.search_passages(con, "warm up", None, 10), server.search_verses(con, "warm up", None, 10)
    model = []
    for q in questions:
        start = time.perf_counter()
        embed([q + " "], True)  # a new string: the model step itself
        model.append(time.perf_counter() - start)
    whole = []
    for q in questions:
        start = time.perf_counter()
        server.search_passages(con, q + "  ", None, 10)  # spaces: never a cached question, so the model step is in it
        whole.append(time.perf_counter() - start)
    print(f"Warm search (search, 10 results, {len(whole)} questions): median {statistics.median(whole) * 1000:.0f} ms, "
          f"slowest {max(whole) * 1000:.0f} ms; model step median {statistics.median(model) * 1000:.1f} ms, slowest {max(model) * 1000:.1f} ms")
    table = con.execute("SELECT SUM(pgsize) FROM dbstat WHERE name = 'meanings'").fetchone()[0]
    print(f"Meanings table {table / 1e6:.1f} MB; file {Path(DBPATH).stat().st_size / 1e6:.1f} MB "
          f"(after VACUUM: run sqlite3 DB 'VACUUM INTO ...' to compare)")
    out = HERE / f"score-{bar}.json"
    out.write_text(json.dumps({"bar": bar, "places": p, "alone": alone, "same_verse": hits}, indent=1))
    print("Saved", out)


{"download": download, "sample": sample, "fill": fill, "bars": bars, "score": score}[COMMAND]()
