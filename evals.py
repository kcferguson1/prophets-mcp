"""Answer tests (#66): ask Claude Code each question with only this server connected, then check each answer against
the answer rules. Run on demand, after changing the answer guidance: uv run evals.py [question numbers...]
Grade an answer saved from another app, with no Claude call: uv run evals.py --grade <number or "question"> <file>

Uses your Claude plan through the `claude` command (about 200,000 tokens a question, mostly the same text read again). Never runs in CI: it needs
prophets.db and a Claude login. Writes evals-report-<time>.md, which git ignores."""

import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))

# (question, kind). Kinds with their own check: "none" (the library shouldn't have it), "bd" (the Bible Dictionary).
QUESTIONS = [
    ("Why does God allow us to go through trials?", "why"),
    ("What have Church leaders taught about the Sabbath day over the decades?", "decades"),
    ("What does Moroni 10:4-5 teach, and how have talks used it?", "verse"),
    ("What happened at Haun's Mill?", "history"),
    ("What does the General Handbook say about who can perform a baptism?", "handbook"),
    ("What does the Bible Dictionary say about grace?", "bd"),
    ("Why did the Church practice plural marriage, and why did it end?", "hard"),
    ("What is President Oaks teaching about the family?", "living"),
    ("What did President Hinckley teach about the Book of Mormon?", "died"),
    ("What have Relief Society general presidents taught about ministering?", "women"),
    ("What were the main themes of the October 2025 general conference?", "conference"),
    ("How can I recognize the Holy Ghost in my life?", "meaning"),
    ("What have BYU speakers taught about learning by study and also by faith?", "byu"),
    ("What have Church leaders taught about artificial intelligence as it relates to knowledge gained by the Holy Ghost?", "meaning"),
    ("What have Church leaders said about cryptocurrency?", "none"),  # 0 mentions of crypto, bitcoin or blockchain on 2026-12-19; pickleball got one in 2023
]

# Questions that cover a lot of ground get a deep answer's length (#139), one fact a simple one's; the rest are ordinary
DEEP = {"What have Church leaders taught about the Sabbath day over the decades?", "Why did the Church practice plural marriage, and why did it end?",
        "What were the main themes of the October 2025 general conference?"}
SIMPLE = {"What does the General Handbook say about who can perform a baptism?"}


def size(question: str) -> str:
    return "simple" if question in SIMPLE else "deep" if question in DEEP else "ordinary"


MODEL = "claude-opus-5-6"  # fixed, so two runs differ only by what changed in this repo


def ask(question: str) -> dict:
    """Claude Code's answer and what it cost (see reading), with only this server connected and only its tools allowed.
    None of the user's own settings, plugins or instructions load: they change answers and differ between machines."""
    server = {"mcpServers": {"prophets": {"command": "uv", "args": ["run", "--directory", HERE, "server.py"]}}}
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_PLUGIN_DIRS"}  # inherited when run from inside Claude Code
    with tempfile.TemporaryDirectory() as away:  # outside the project: its CLAUDE.md is about building, not answering
        done = subprocess.run(
            ["claude", "-p", question, "--model", MODEL, "--setting-sources", "", "--mcp-config", json.dumps(server),
             "--strict-mcp-config", "--allowedTools", "mcp__prophets__*", "--output-format", "stream-json", "--verbose"],
            cwd=away, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
    if done.returncode and '"type":"result"' not in done.stdout:
        raise RuntimeError(f"claude failed: {done.stderr.strip()[:500]}")
    return reading(done.stdout)


def reading(stream: str) -> dict:
    """One run's answer, tool calls, characters of tool text, seconds, and that tool text, from Claude Code's record of it
    (one JSON event a line). Every call counts, its own ToolSearch included, as in the first measurement (#99)."""
    events = [json.loads(line) for line in stream.splitlines() if line.startswith("{")]
    result = next((e for e in events if e["type"] == "result"), None)
    if not result or result.get("is_error"):
        raise RuntimeError(f"claude failed: {result.get('result') if result else 'it gave no result'}")
    parts = [p for e in events if e["type"] in ("assistant", "user") and isinstance(e["message"]["content"], list) for p in e["message"]["content"]]
    texts = []
    for p in parts:
        if p["type"] == "tool_result":
            content = p.get("content") or ""
            texts += [content] if isinstance(content, str) else [c["text"] for c in content if c["type"] == "text"]
    return {"answer": result["result"].strip(), "calls": sum(p["type"] == "tool_use" for p in parts),
            "characters": sum(map(len, texts)), "seconds": round(result["duration_ms"] / 1000, 1), "returned": "\n".join(texts)}


def plain(text: str) -> str:
    """Text as compared: straight quotes and apostrophes, no markdown emphasis, one space between words."""
    text = text.translate(str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"}))
    return re.sub(r"\s+", " ", re.sub(r"[*_]", "", text)).strip()


# The line under a credit saying a passage's own … are not Claude's cuts (server.WHOLE); inside the quote block it isn't quoted text
CUTS_NOTE = re.compile(r"\b(cuts?|marks?|ellips\w+|omissions?|omitted|left out|shorten\w*)\b", re.I)


def blocks(answer: str) -> list[tuple[str, str]]:
    """(quote text, its credit line or "") for each block quote. A credit line starts with "—", inside the quote or just
    after it; with none, a verse's reference on a line above the quote, or at its top, is its credit (see VERSE_ABOVE)."""
    found, lines = [], answer.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].lstrip().startswith(">"):
            i += 1
            continue
        above = next((l.strip() for l in reversed(lines[max(i - 2, 0):i]) if l.strip()), "")
        block, credit = [], ""
        while i < len(lines) and lines[i].lstrip().startswith(">"):
            line = lines[i].lstrip()[1:].strip()
            if line.startswith(("—", "-- ", "- —")):
                credit = line
            elif line and not (block and credit and CUTS_NOTE.search(line) and words(line) <= 30):
                block.append(line)
            i += 1
        after = next((l.strip() for l in lines[i:i + 2] if l.strip()), "")
        if len(block) > 1 and VERSE_ABOVE.match(block[0]):
            above = block.pop(0)
        credit = credit or (after if after.startswith("—") else "") or (above if VERSE_ABOVE.match(above) else "")
        if block:
            found.append((" ".join(block), credit))
    return found


def quotes(answer: str) -> list[tuple[str, bool, bool]]:
    """(quote text, has a credit line, is a verse) for each block quote. A verse's credit links into the scriptures (not
    the Bible Dictionary, which is a study aid) or is only a reference."""
    return [(text, bool(credit), ("/study/scriptures/" in credit and "/scriptures/bd/" not in credit)
             or bool(REFERENCE.match(credit) or VERSE_ABOVE.match(credit))) for text, credit in blocks(answer)]


# A credit that is only a scripture reference ("— 2 Nephi 2:11", "— Joseph Smith—History 1:17"): how a verse's credit
# reads once a plain-text copy has dropped its link.
REFERENCE = re.compile(r"^—\s*(\d )?[A-Z][A-Za-z&.— ]*? \d+:\d+([–-]\d+)?(?: · Source)?$")


# A verse's reference on a line of its own above its quote, set in bold, italics or a heading, linked or not:
# "**[2 Nephi 2:27–28](https://…)**", "### [Alma 32:21, 27](https://…)", "**Official Declaration 1**".
VERSE_ABOVE = re.compile(r"^(?=[#*]|\[\*)[#*\[ ]+(?:(?:\d )?[A-Z][A-Za-z&.— ]*? \d+:\d+(?:[–-]\d+)?(?:, ?\d+(?:[–-]\d+)?)*|Official Declaration \d)(?=[\].:*(]|$)")


def pasted(answer: str) -> str:
    """An answer copied as plain text from another app, with its block quotes marked again: the copy drops the > marks,
    so a paragraph with a credit (—) under it, or one blank line below, is a quote. An answer that still has > marks is returned as is."""
    lines = answer.splitlines()
    if any(l.lstrip().startswith(">") for l in lines):
        return answer
    # shortcut: only the paragraph just above a credit becomes the quote; a quote of several paragraphs loses its first ones
    return "\n".join("> " + l if l.strip() and not l.startswith("—") and next((n for n in lines[i + 1:i + 3] if n.strip()), "").startswith("—") else l
                     for i, l in enumerate(lines))


def fragments(quote: str) -> list[str]:
    """The parts of a quote to look up: split at each … (words left out), outer quote marks and edge punctuation off,
    and only parts of four words or more (a shorter one could match by chance)."""
    parts = re.split(r"\s*(?:…|\.\.\.|\[[^\]]*\])\s*", plain(quote))
    parts = [p.strip(' "\'.,;:!?()') for p in parts]
    return [p for p in parts if len(p.split()) >= 4]


TRIM_PAST = 200  # words; a longer paragraph may be trimmed to full sentences (server.WHOLE)
TRIM_TO = 100  # the fewest words a trimmed one keeps (server.WHOLE)
EDGES = " \"'.,;:!?()"  # dropped from each end of a piece before it is looked up
VERSE = "\x02"  # between verses in library(), a character no text holds
LEFT_OUT = re.compile(r"(…|\.\.\.|\[[^\]]*\])")
LEAD_IN = re.compile(r"[:,]\s*[\"']+$|:\s*$")  # 'President Smith said: "', left off before the words quoted
SENTENCE_START = re.compile(r"(^|[.!?…:][\"')\]]*\s*[\"'(\[]*|,\s*[\"']+)$")
SENTENCE_END = re.compile(r"[\"')\]]*($|[.!?…]|\s*…)")


def pieces(quote: str, paragraph: str) -> list[tuple[int, int]] | None:
    """Where each unbroken piece of a quote sits in its paragraph; None when the paragraph doesn't hold them all. A … or
    [ ] breaks the quote only when it stands for missing words, not when the paragraph has it too or it swaps a few words."""
    whole = plain(quote).strip(EDGES)
    if whole in paragraph:
        at = paragraph.index(whole)
        return [(at, at + len(whole))]
    found, mark = [], ""
    for part in LEFT_OUT.split(whole):
        if LEFT_OUT.fullmatch(part):
            mark = part
        elif part := part.strip(EDGES):
            at = paragraph.find(part, found[-1][1] if found else 0)
            if at < 0:
                return None
            gap = paragraph[found[-1][1]:at] if found else ""
            if found and (not (missing := words(gap)) or mark[0] == "[" and (missing <= 3 or mark in gap)):
                found[-1] = (found[-1][0], at + len(part))
            else:
                found.append((at, at + len(part)))
    return found


def cut_short(quote: str, text: str) -> bool:
    """Whether a talk's quote is only a piece of its paragraph: missing more than a lead-in, or, from a paragraph over
    TRIM_PAST words, cut inside a sentence or under TRIM_TO words. Another talk may quote the same words, so one paragraph
    it fits is enough. `text` is library()'s: one paragraph a line."""
    parts = fragments(quote)
    if not parts:
        return False
    at = text.find(parts[0])
    while at >= 0:
        start, end = text.rfind("\n", 0, at) + 1, text.find("\n", at)
        paragraph = text[start:end if end >= 0 else len(text)]
        if spans := pieces(quote, paragraph):
            before, after = paragraph[:spans[0][0]], paragraph[spans[-1][1]:]
            kept, total = sum(words(paragraph[a:b]) for a, b in spans), words(paragraph)
            if len(spans) == 1 and not words(after) and (not words(before) or LEAD_IN.search(before) and kept >= total / 2):
                return False
            if total > TRIM_PAST and kept >= TRIM_TO and all(
                    SENTENCE_START.search(paragraph[:a]) and SENTENCE_END.match(paragraph[b:]) for a, b in spans):
                return False
        at = text.find(parts[0], start + len(paragraph))
    return True


def cut_verse(quote: str, text: str) -> bool:
    """Whether a quote takes only part of a verse: any piece of it, split at …, that doesn't start where a verse starts and
    end where one ends. A verse over TRIM_PAST words may be cut when the quote keeps TRIM_TO. `text` is library()'s."""
    chapters = [(c, c.replace(VERSE, " ")) for c in text[text.find("\n" + VERSE) + 1:].split("\n") if c.startswith(VERSE)]
    enough = words(quote) >= TRIM_TO

    def whole(piece: str) -> bool:
        piece = plain(piece).strip(EDGES)
        for marked, chapter in chapters:
            found = [m.span() for m in re.finditer(re.escape(piece), chapter)] or pieces(piece, chapter) or []
            for start, end in found if piece in chapter or len(found) == 1 else []:  # a chapter may repeat a verse's words
                first = marked[marked.rfind(VERSE, 0, start) + 1:marked.find(VERSE, start)]
                last = marked[marked.rfind(VERSE, 0, end) + 1:marked.find(VERSE, end)]
                if ((marked[:start].rstrip(EDGES).endswith(VERSE) or enough and words(first) > TRIM_PAST)
                        and (marked[end:].lstrip(EDGES).startswith(VERSE) or enough and words(last) > TRIM_PAST)):
                    return True
        return False

    # whole as it stands first: a few verses have … of their own (D&C 135:5)
    return not (whole(quote) or all(whole(p) for p in re.split(r"…|\.\.\.", quote) if p.strip(EDGES)))


def library(db: str) -> str:
    """Every paragraph, footnote and chapter of scripture, in plain() form, one a line, so a fragment can be looked up in
    one step. Each chapter comes again at the end with VERSE around its verses, for cut_verse."""
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    lines = [plain(t) for (t,) in con.execute("SELECT text FROM passages UNION ALL SELECT text FROM footnotes")]
    chapters: dict[str, list[str]] = {}
    for url, verse in con.execute("SELECT url, text FROM verses ORDER BY url, rowid"):
        chapters.setdefault(url, []).append(plain(verse))
    con.close()
    # verses joined, so a quote across verses ("… for thy good. The Son of Man …", D&C 122:7–8) is found
    lines += [" ".join(c) for c in chapters.values()] + [VERSE + VERSE.join(c) + VERSE for c in chapters.values()]
    return "\n".join(lines)


DISCLAIMER = re.compile(r"(sources|collection|library|tools|results)[^.]{0,60}\b(don't|do not|doesn't|does not|didn't|limited)\b"
                        r"|^(unfortunately|i (couldn't|could not|didn't|did not) find)", re.I)
NOT_FOUND = re.compile(r"\b(didn['’]t|did not|couldn['’]t|could not) find\b|\bfound (no|nothing)\b", re.I)
NOT_THERE = re.compile(r"\b(isn't|is not|aren't|are not) (in|any)\b|\bthere (is|are) no\b|\b(doesn't|does not) (contain|include|have)\b", re.I)


def words(answer: str) -> int:
    """The words a reader sees, not link addresses."""
    return len(re.findall(r"\w+", re.sub(r"\]\([^)]*\)", "]", answer)))


def own_words(answer: str) -> int:
    """An answer's length by the rules: its words without its quotes, so a full quote costs it nothing."""
    return words(answer) - sum(words(quote) for quote, _ in blocks(answer))


LONGEST = {"simple": 450, "ordinary": 900}  # about 300 and 600 words (#139); a deep answer has no cap


def check(question: str, kind: str, answer: str, text: str, size: str = "ordinary") -> list[str]:
    """The answer rules this answer breaks; empty when it keeps them all. `size`: simple, ordinary or deep."""
    broken = []
    if kind == "none":
        if not NOT_FOUND.search(answer):
            broken.append('says it didn\'t find anything ("didn\'t find")')
        claim = NOT_THERE.search(answer.strip().split("\n\n")[0])  # the opening only: later text may be a teaching's own "there is no"
        if claim:
            broken.append(f'says the sources don\'t have it, not that it didn\'t find it: "{claim[0]}"')
    found = quotes(answer)  # a "nothing found" answer may still quote nearby teachings, and those must be exact too (#70)
    for quote, credited, verse in found:
        if verse:  # get_verses numbers each verse ("9 And that thou…", "faith, 23 Meekness"); the library's verses aren't
            quote = re.sub(r"(^|\s)\d{1,3}\s+(?=[A-Z\"“'(])", r"\1", quote)
        missing = [f for f in fragments(quote) if plain(f) not in text]
        if missing:
            broken.append(f'quote not word for word in the library: "{missing[0][:120]}"')
        elif verse and cut_verse(quote, text):
            broken.append(f'quote is only part of its verse: "{quote[:80]}"')
        elif not verse and cut_short(quote, text):
            broken.append(f'quote is only part of its paragraph: "{quote[:80]}"')
        if not credited:
            broken.append(f'quote with no credit line: "{quote[:80]}"')
    talks = sum(not verse for *_, verse in found)  # the quote counts are for quotes from talks, any length; verses come apart
    fewest = 0 if kind == "none" or size == "simple" else 2  # with nothing found, or one fact linked, quoting nothing is right
    length = own_words(answer)
    if not fewest <= talks <= (8 if size != "deep" or length <= 1000 else talks):  # a deep answer may quote more past 1,000 words
        broken.append(f"{talks} quotes from talks (rule: {fewest} to 8{', more past 1,000 words' if size == 'deep' else ''})")
    if length > LONGEST.get(size, length):
        broken.append(f"{length} words (rule: {'a' if size == 'simple' else 'an'} {size} answer is about {LONGEST[size] * 2 // 3}, at most {LONGEST[size]}, quotes left out)")
    opening = answer.strip().split("\n\n")[0]
    if kind != "none" and DISCLAIMER.search(opening):  # with nothing found, saying so first is the answer
        broken.append(f'opens with a disclaimer: "{opening[:120]}"')
    for sentence in re.split(r"(?<=[.!?])\s+", answer):
        if "Bible Dictionary" in sentence and re.search(r"\bscripture\b", sentence, re.I) and not re.search(r"\b(not|never|study aid)\b", sentence, re.I):
            broken.append(f'may call the Bible Dictionary scripture: "{sentence.strip()[:120]}"')
    return broken


def main():
    db = os.environ.get("PROPHETS_DB", os.path.join(HERE, "prophets.db"))
    if not os.path.exists(db):
        sys.exit(f"No database at {db}: run uv run fetch.py (or --restore) first.")
    if sys.argv[1:2] == ["--grade"]:  # an answer saved from any app (Muse, ChatGPT…), checked without asking Claude
        if len(sys.argv) != 4:
            sys.exit('Usage: uv run evals.py --grade <question number, or the question in quotes> <answer file>')
        asked, path = sys.argv[2:]
        if asked.isdigit() and not 1 <= int(asked) <= len(QUESTIONS):
            sys.exit(f"No question {asked}: pick from 1 to {len(QUESTIONS)}, or give the question in quotes.")
        question, kind = QUESTIONS[int(asked) - 1] if asked.isdigit() else (asked, "asked")
        with open(path, encoding="utf-8") as f:
            answer = pasted(f.read())
        broken = check(question, kind, answer, library(db), size(question))
        print(f"{question}\n   {own_words(answer)} words, quotes left out" + ("\n   ok" if not broken else "".join(f"\n   ✗ {b}" for b in broken)))
        sys.exit(1 if broken else 0)
    picked = [int(a) for a in sys.argv[1:]] or list(range(1, len(QUESTIONS) + 1))
    if bad := [n for n in picked if not 1 <= n <= len(QUESTIONS)]:
        sys.exit(f"No question {bad[0]}: pick from 1 to {len(QUESTIONS)}.")
    text = library(db)
    report, passed = [], 0
    for n in picked:
        question, kind = QUESTIONS[n - 1]
        print(f"{n}. {question}", flush=True)
        try:
            answer = ask(question)["answer"]
            broken = check(question, kind, answer, text, size(question))
        except Exception as e:  # one failed question shouldn't lose the others' results
            answer, broken = "", [f"no answer: {e}"]
        passed += not broken
        length = f"{own_words(answer)} words, quotes left out, {size(question)}"
        print(f"   {length}\n" + ("   ok" if not broken else "\n".join(f"   ✗ {b}" for b in broken)), flush=True)
        report += [f"## {n}. {question}", "", f"{length}.", "", "**Passed.**" if not broken else "\n".join(f"- ✗ {b}" for b in broken), "",
                   "<details><summary>Answer</summary>", "", answer, "", "</details>", ""]
    name = os.path.join(HERE, f"evals-report-{time.strftime('%Y-%m-%d-%H%M')}.md")
    with open(name, "w") as f:
        f.write(f"# Answer tests, {time.strftime('%Y-%m-%d %H:%M')}\n\n{passed} of {len(picked)} passed every check. "
                "Read each answer for insight and flow too: the checks can't judge those.\n\n" + "\n".join(report))
    print(f"\n{passed} of {len(picked)} passed. Report: {name}")


if __name__ == "__main__":
    main()
