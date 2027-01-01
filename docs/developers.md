# For developers

[← Back to the README](../README.md)

## How it works

```mermaid
flowchart LR
    subgraph web["🌐&nbsp;Official&nbsp;websites"]
        GL["⛪ <b>Church website</b><br/>conference talks · devotionals<br/>magazines · scriptures"]
        BYU["🎓 <b>BYU Speeches</b><br/>devotionals · forums"]
    end

    subgraph mac["💻&nbsp;Your&nbsp;computer"]
        F["📥 <b>fetch.py</b><br/>the downloader<br/>checks every week"]
        DB[("🗄️ <b>prophets.db</b><br/>talks · footnotes<br/>verses · citations<br/>meanings")]
        S["🔌 <b>server.py</b><br/>the MCP server<br/>search · get_talk · get_verses"]
    end

    subgraph app["🤖&nbsp;Your&nbsp;AI&nbsp;app"]
        C["🙋 <b>You ask</b><br/>Claude · Cursor · Codex"]
        A("💬 <b>Your answer</b><br/>exact quotes + links")
    end

    GL -- "talk pages" --> F
    BYU -- "speech pages" --> F
    F -- "saves the exact words<br/>and what they mean" --> DB
    DB -- "finds the right paragraphs<br/>by words and meaning" --> S
    S <-- "asks a tool ·<br/>gets real passages" --> C
    C --> A

    classDef site fill:#eef4fb,stroke:#5b7fa6,stroke-width:1.5px,color:#1b2b3a
    classDef code fill:#f3eefb,stroke:#7a5ea8,stroke-width:1.5px,color:#2a1f3d
    classDef data fill:#fbf3e6,stroke:#b07d2b,stroke-width:1.5px,color:#3a2a10
    classDef person fill:#eaf6ee,stroke:#4f8a5f,stroke-width:1.5px,color:#17301f
    class GL,BYU site
    class F,S code
    class DB data
    class C,A person
    style web fill:transparent,stroke:#5b7fa6,stroke-dasharray:4 3
    style mac fill:transparent,stroke:#7a5ea8,stroke-dasharray:4 3
    style app fill:transparent,stroke:#4f8a5f,stroke-dasharray:4 3
```

**In four steps:**

1. **Download.** `fetch.py` reads each page on the Church's website and BYU Speeches. It keeps the exact words, paragraph by paragraph, with the footnotes and every verse each paragraph points to. Then it works out what each paragraph means, as a list of numbers.
2. **Store.** Everything goes into one file, `prophets.db`. It's a SQLite database: a whole searchable library packed into a single file.
3. **Serve.** `server.py` is the MCP server. It gives your AI app tools (search, read a talk, look up a verse) that answer from that file.
4. **Answer.** Your AI app calls those tools, gets back the real paragraphs with links, and quotes them to you. It doesn't have to remember a quote, though it can still shorten one, so check the link.

## Files

- [`fetch.py`](../fetch.py) downloads the talks and scriptures and builds the library. Running it again skips what's saved.
- [`server.py`](../server.py) is the MCP server, built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). It also starts the weekly update.
- [`test_prophets.py`](../test_prophets.py) is the self-check. It also runs on GitHub after every push.
- [`GLOSSARY.md`](../GLOSSARY.md) defines the project's words (talk, passage, footnote, citation, roster…). [`CODING_STANDARDS.md`](../CODING_STANDARDS.md) holds the rules every change is checked against.

## Commands

| Command | What it does |
|---|---|
| `uv run fetch.py` | A full update: every source. |
| `uv run fetch.py <slug> ...` | Only those roster speakers' conference talks and BYU speeches. |
| `uv run fetch.py --meanings` | Only fills in missing meanings. |
| `uv run fetch.py --conference` | Only the General Conference tables of contents and any talks on them not yet saved, then their meanings. The server runs this once a day after a conference until its talks are in: one request while the table isn't up, about 40 once it is. |
| `uv run fetch.py --snapshot` | Uploads a compressed copy to the private data repo. |
| `uv run fetch.py --restore [file]` | Downloads the newest copy, or uses a file you have. Never overwrites an existing `prophets.db`. |
| `uv run test_prophets.py` | Runs the self-check, including a re-read of every saved page. |
| `uv run evals.py [n ...]` | Asks Claude Code 15 gospel questions (or the numbers given) with only this server, and checks each answer against the answer rules: exact quotes of whole paragraphs and verses, credit lines, the number of quotes and the length for the answer's size, and no opening disclaimer. It shows every answer's length in words, quotes left out. A simple answer (one fact) fails past 450 words, not counting its quotes, and an ordinary one past 900; a deep one has no limit. Writes `evals-report-<time>.md`. It leaves out your own Claude settings and plugins, so they can't change the answers. Uses your Claude plan, about 200,000 tokens a question (mostly the same text read again), so run it after changing the answer rules, not every day. |
| `uv run evals.py --grade <n> <file>` | Checks an answer you saved from another app, such as Muse, by the same answer rules, without asking Claude, so it costs nothing. Give a question number from the list, or your own question in quotes (checked as an ordinary one). A plain-text copy works too: a paragraph with a credit line (—) under it counts as a quote. |
| `uv run yardstick.py` | The yardstick: checks where search (and, for a verse question, `get_verses`'s study result) puts each of the 65 must-finds (passages and verses a good search has to surface) for 13 study questions. Then the related-verse guard: how often the computer's related verses for a sample of 94 verses include one of the Church's cross-references, a number that must not get worse after a change: 21 of 94 (22%) on 22 December 2026. No Claude call; takes about 25 seconds. |
| `uv run yardstick.py --ask [job ...]` | Asks Claude all 25 yardstick questions and 3 simple ones (one fact, verse or quote), or only the jobs named: 1 to 5 for that study job's five, `simple` for the simple three. The simple three are scored apart, so the 25's scores still compare with older runs. Gives each answer's length, quotes left out, and counts the must-find talks it uses and the ones it only lists under "More on this". Grades the 12 questions whose right answer moves with the calendar, such as this week's lesson, and records each answer's tool calls, text and seconds. Saves it all in `yardstick-runs/`, which stays on your computer. A full run is about 5 million tokens, so keep it for milestones. |
| `uv run yardstick.py --rescore <run>` | Grades a saved run again by today's checks, without asking Claude, so two runs can be compared on the same rules. Saves it beside the old one as `<run>-rescored.json` and `.md`. |
| `uv run yardstick.py --compare <old> <new> [job ...]` | Opens two saved runs' answers side by side without saying which is which, asks you which is better, and records your choices. |
| `uv run server.py [--speaker slug]` | Starts the MCP server over stdio. |

## How the pieces work

- **Sources.** The Church's Gospel Library pages supply General Conference talks (found through each conference's table of contents and each speaker's page), broadcasts and devotionals, the Liahona (2021 on), For the Strength of Youth (2021 on), the Ensign and New Era (1971–2020), the Gospel Topics essays, Topics and Questions, Saints, the General Handbook, Preach My Gospel, the For the Strength of Youth guide, the Bible Dictionary, the Come, Follow Me manuals, the Teachings of Presidents of the Church books, Jesus the Christ, the proclamations and the standard works. BYU devotionals and forums come from the BYU Speeches data API, with footnotes from each speech's page.
- **Who spoke.** Each talk is matched to its speakers by the byline and the speaker in the Church's own page data. Devotionals and magazines are listed by event and issue, so a one-speaker run (`fetch.py <slug>`) covers only conference and BYU; a full run covers everything.
- **Search.** Two rankings are mixed. SQLite's full-text search (FTS5) ranks paragraphs by their words with BM25, a standard way to score a match. Porter stemming lets "repenting" find "repentance", and a matching title helps. Meaning search ranks paragraphs by how close their meaning is to the question. Reciprocal rank fusion (RRF) merges the two lists, so a paragraph high on both comes first. Quoted phrases and `cites` searches use words alone. Footnotes aren't searched, and at most two passages come from one talk.
- **Meanings.** [`fastembed`](https://github.com/qdrant/fastembed) runs a small open model, [`bge-small-en-v1.5`](https://huggingface.co/BAAI/bge-small-en-v1.5), on your own computer. It turns each paragraph and verse into 384 numbers (an embedding), stored at one byte per number. The model (64 MB) downloads once into a `models` folder. Until it's there, search uses words alone. The library records which model made its meanings. If the code's model is different, search uses words alone, and the next update makes every meaning again with the new model. Old and new meanings are never mixed.
- **Footnotes and citations.** Church pages link each scripture to its exact verses. BYU speeches before 2010 type their references in parentheses, so those are read from the text and checked against the verses. A verse quoted without a reference isn't counted, and a whole-chapter citation doesn't count toward any one verse. Each talk's page is kept, compressed, so it can be re-read later without downloading it again ([ADR 0001](adr/0001-keep-page-html-and-reread-talks.md)).
- **Verse footnotes.** Each chapter page holds its verses' footnotes at the bottom. `fetch.py` saves each kind of note with the verse and the word it hangs on (`verse_footnotes`), and every verse a note points to (`verse_links`), with ranges spread out verse by verse in the same form as the `verses` table. A link like "D&C 76:24 (20–24)" names verse 24 and asks you to read 20 to 24, so verse 24 is marked as the one it points at. Each chapter's page is kept, compressed, like a talk's.
- **Answers.** The server tells the AI app how to answer: start with the answer itself, write mostly in its own words with each point linked, quote whole paragraphs exactly, with their credit lines, and retell stories briefly. Only a paragraph over about 200 words may be trimmed, to at least 100 words of full sentences, with each cut marked "…". Verses are quoted whole too, and only one over about 200 words may be trimmed, to at least 100. When a "…" is in the passage itself, the answer keeps it and says so. Every search and verse result comes with its credit line ready to paste. For verses, it says to use the Church's cross-references first, and never to call a related verse the Church's link. The answer's size fits the question, counting the app's own words and not the quotes: about 300 words for a simple question (one fact, verse or quote), where one quote is enough; about 600 words and 2–8 quotes for most; and 1,000 words or more for a deep one that covers a lot of ground, with more than 8 quotes allowed once it passes 1,000 words. Asking for more or less always wins. A simple or ordinary answer ends with "More on this": up to five more good talks or verses it found but didn't use. It says to search before saying the sources don't cover something. Questions about Church policies, callings and ordinances count as gospel questions too: the app searches the General Handbook, reads the whole section, and gives its current wording.
- **Weekly update.** A running server checks when it starts and then once a day. When the last full check is more than 7 days old, it runs `fetch.py` in the background. An operating-system lock makes sure only one update runs at a time.
- **After General Conference.** A conference is all in when the library has as many of its talks with their text (100 words or more, so a summary page doesn't count) as the smallest earlier conference since April 2021 (32 talks). Until then (conferences are dated by their month, like `2026-10`, even when the Saturday is 30 September), from the Wednesday after it to 14 days after its Sunday, the server tries once a day: a full update if neither a full update nor a try has run since that Wednesday, otherwise `fetch.py --conference`. The day of the last try, full or light, is kept in `prophets.conference`, so a restarted server doesn't try again the same day. A computer asleep through those two weeks just gets the weekly update when it wakes.

## Upgrading an older install

After a `git pull`, the next update catches up on its own. If your library is from before footnotes and citations were kept, the server downloads every saved talk once more in the background, and `whats_new` shows how far along it is. A few older talks' ¶ numbers may shift by one or two; talk IDs never change. If your library is from before verse footnotes were kept, the next weekly update downloads the 1,584 chapters once more for them (about 15 minutes; it picks up where it stopped if cut short). Your verses, talks and citations stay as they are. If your library is from before December 22, 2026, the next full update adds about 1,000 older conference talks by the First Presidency and the Twelve, Preach My Gospel, the For the Strength of Youth guide and Topics and Questions, once. It reads the 100 conference contents pages from 1971 to 2020 again, not every saved talk. On a Mac it took about 40 minutes, most of it making meanings for the new paragraphs, and the library grew by about 85 MB (the ready-made download by about 18 MB). It picks up where it stopped if cut short, and a page that fails is tried again next time. If meanings are missing, or were made by a different meaning model, the server fills them in on its own.

## Adding next year's Come, Follow Me manual

Each January brings a new manual (2028 is the Book of Mormon again). Add one line to `COME_FOLLOW_ME` in [`fetch.py`](../fetch.py): the manual's contents address from Gospel Library, such as `/manual/come-follow-me-for-home-and-church-book-of-mormon-2028`, with its book and year. The next full update reads it. Lessons get their dates from their titles, so nothing else changes.

## Serving over the internet

ChatGPT and phone apps only connect to servers at a public HTTPS address. `PROPHETS_TOKENS="key1 key2" uv run server.py --http` serves the same tools over streamable HTTP at `/mcp` on `$PORT`. It only answers requests that send `Authorization: Bearer` with one of those keys (one per person). Without `PROPHETS_TOKENS` it won't start. There's no public server. Its log lists the time, tool and search words of every call, so the log is as private as the questions people ask. Tell anyone you give a key to.
