<div align="center">

# The Prophets and Apostles MCP

**Let your AI app look up what Church leaders really said, word for word, with a link to every quote.**

It holds talks, speeches and articles by the prophets, apostles and other leaders of The Church of Jesus Christ of Latter-day Saints, plus the scriptures, Saints, the Gospel Topics essays, the General Handbook, Preach My Gospel, the For the Strength of Youth guide, the Bible Dictionary, Topics and Questions, the Come, Follow Me manuals, the Teachings of Presidents of the Church books, Jesus the Christ and the proclamations of the First Presidency and the Twelve.<br>
It works with Claude, Cursor and Codex.

[Get started](#get-started) · [Ask it things](#ask-it-things) · [What's inside](#whats-inside) · [Tools](#tools) · [How it works](#how-it-works) · [FAQ](#faq) · [Who's included](#whos-included)

[![License: MIT](https://img.shields.io/badge/license-MIT-1f6feb.svg)](LICENSE)
[![Speakers](https://img.shields.io/badge/speakers-237-202020.svg)](#whos-included)
[![Talks](https://img.shields.io/badge/talks%20%26%20articles-6%2C560-202020.svg)](#whats-inside)
[![Self-check](https://github.com/kcferguson1/prophets-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/kcferguson1/prophets-mcp/actions/workflows/test.yml)
[![MCP](https://img.shields.io/badge/MCP-stdio-4a4a4a.svg)](https://modelcontextprotocol.io)

</div>

---

## What is this?

When you ask an AI app about the Church, it answers from memory. Memory can mix up words, or who said them.

This project gives your AI app a library to look things up in. The library is one file on your computer, called `prophets.db`. It holds the exact words from the Church's website and BYU Speeches.

When you ask a question, the AI app searches the library first. Then it answers with real quotes and a link to each one, so you can check every word yourself.

**Why you'll like it:**

- **Exact words.** Every quote is copied straight from the source, never rewritten.
- **A link for every quote.** Each link jumps to the very paragraph on the Church's website.
- **Search by meaning.** Ask in your own words, like *"when prayers seem unanswered"*. It also finds paragraphs that say the same thing in other words.
- **Footnotes.** You can see when a speaker is quoting someone else, and who.
- **Scriptures.** Look up any verse, and see which talks quote it.
- **Living leaders first.** Leaders who have died are marked, like "Russell M. Nelson (died 2025)", so today's teaching comes first.
- **Stays current.** New talks arrive on their own every week.
- **Private.** Everything stays on your own computer.

## Get started

There are four steps. The fastest way skips the long download by using a ready-made copy of the library.

### Step 1: Install two free tools

- [**uv**](https://docs.astral.sh/uv/) runs this project's Python code.
- [**GitHub CLI**](https://cli.github.com) (the `gh` command) downloads the ready-made library. You only need it for Option A below.

### Step 2: Get the code

Open a terminal and run:

```bash
git clone https://github.com/kcferguson1/prophets-mcp.git
cd prophets-mcp
uv sync
```

<a id="setting-up-on-another-computer"></a>

### Step 3: Get the library

Do this **before** Step 4. When the server starts for the first time, it makes an empty library, and the download never replaces a library that's already there.

#### Option A: Download the ready-made library (fastest, a few minutes) ⭐

The whole library, already built: about 201 MB to download.

1. **Ask for access.** [Fill in the access request](https://github.com/kcferguson1/prophets-mcp/issues/new?template=access-request.yml) while signed in to the GitHub account you'll use. You agree to keep the copy to your own personal, noncommercial use. You're approved automatically, read-only, in a minute or two.
2. **Accept the invitation.** GitHub emails you an invitation. Accept it within 7 days.
3. **Sign in to GitHub on your computer** (once):

   ```bash
   gh auth login
   ```

4. **Download the library:**

   ```bash
   uv run fetch.py --restore
   ```

That's it. The download checks the copy before using it. The next weekly update adds anything newer than your copy. The meaning model (64 MB) downloads itself the first time you search.

Someone gave you a copy as a file? Use it instead: `uv run fetch.py --restore prophets.db.gz` (a `.db` file works too).

#### Option B: Build the library yourself (a few hours)

```bash
uv run fetch.py
```

This visits the Church's website and BYU Speeches and saves everything itself. It takes a few hours the first time. You can stop it and run it again any time; it skips what's already saved. You can use the server while it works.

### Step 4: Connect it to your AI app

Run these from inside the `prophets-mcp` folder.

**Claude Code**

```bash
claude mcp add --scope user prophets -- uv run --directory "$PWD" server.py
```

**Codex**

```bash
codex mcp add prophets -- uv run --directory "$PWD" server.py
```

**Claude Desktop and Cursor.** Add this to the settings file, using your folder's full path. In Claude Desktop the file is `~/Library/Application Support/Claude/claude_desktop_config.json`; in Cursor it's `~/.cursor/mcp.json`.

```json
{
  "mcpServers": {
    "prophets": {
      "command": "uv",
      "args": ["run", "--directory", "/full/path/to/prophets-mcp", "server.py"]
    }
  }
}
```

Then restart the app.

**Just one speaker.** Add `--speaker` and a slug (a short name from [Who's included](#whos-included)) to make a server for that one person:

```bash
claude mcp add johnson -- uv run --directory "$PWD" server.py --speaker camille-n-johnson
```

## Ask it things

Just ask your AI app, the way you'd ask a person:

- *"What has Sister Camille N. Johnson taught about finding relief in Jesus Christ?"*
- *"What were the main themes of the October 2026 general conference?"*
- *"What does Moroni 10:4-5 say, and which talks cite it?"*
- *"Which Book of Mormon verses talk about charity?"*
- *"What other scriptures teach the same thing as 1 Nephi 3:7?"*
- *"What does the General Handbook say about ministering?"*
- *"What does the Bible Dictionary say about faith?"*
- *"What does Preach My Gospel teach about the Restoration?"*
- *"What's this week's Come, Follow Me lesson about?"*
- *"What's new in the prophets MCP?"*

The server tells your AI app to use it for every question about the Church's teachings, scriptures, history, leaders or practices. It also tells the app to answer only from what it finds, and to say so when it finds nothing.

## Keeping it up to date

**It updates itself.** While your AI app is open, the server checks once a day. If it's been more than a week since the last full update, it downloads anything new in the background. You can keep asking questions while it works.

**After General Conference it doesn't wait a week.** Conference is the weekend of the first Sunday of April and October. The talks' written text comes out a few days later, usually by the Wednesday. So from that Wednesday, the server updates the same day. If the text isn't out yet, or only part of it, it looks again once a day, a small check of only the conference's page, until all the talks are in. After two weeks it stops looking daily, and the weekly update carries on. It never uses the videos' captions, only the Church's written text, so every quote is exact.

- **See what's new:** ask *"What's new in the prophets MCP?"* It lists what was taught or published lately, newest first, with the living prophets and apostles at the top. That includes this month's magazine, which the update collected weeks earlier, and next month's issue, marked as dated ahead. A book in many parts, like a Come, Follow Me manual, is one line. Older talks the update only now collected are just counted, one line per source. The first line says when the last update ran. Right after a conference, it says when the talks are expected.
- **Update right now:** run `uv run fetch.py`.
- **Get new speakers or features:** run `git pull`. The next update catches up on its own.
- **See what an update did:** open `prophets-update.log`. Lines that start with `!` are pages it couldn't read.

Only one update runs at a time. If you start a second one, it says so and stops.

### Copy the library to another computer

If one of your computers already has the library, you can upload a copy and download it on the other one (Option A in Step 3).

On the computer that has it:

```bash
uv run fetch.py --snapshot
```

This uploads a compressed copy (about 201 MB) to the private data repo. It keeps the 3 newest copies. A second copy made on the same day replaces that day's copy.

The copies live in a **private** repo, `prophets-mcp/prophets-mcp-data`, never in this public one. To use a different repo, set `PROPHETS_DATA_REPO`.

## What's inside

| What | How many | Notes |
|---|---|---|
| General Conference talks | 2,461 | The roster's talks from every year, every talk by the First Presidency and the Twelve since 1971, and every speaker's talks since April 2021 |
| Bible Dictionary entries | 1,275 | A study aid, not scripture or official doctrine |
| Ensign articles | 513 | 1971–2020 |
| Teachings of Presidents of the Church chapters | 483 | One book for each Church president, Joseph Smith through Russell M. Nelson; their teachings only |
| New Era articles | 379 | 1971–2020 |
| BYU speeches | 353 | Devotionals and forums |
| Come, Follow Me lessons and pages | 260 | The 2024–2027 manuals, one item per week's lesson |
| Topics and Questions pages | 214 | Short study pages on gospel topics; a study aid, not official doctrine |
| Saints chapters | 168 | The Church's four-volume history |
| Liahona articles | 121 | 2021 on |
| Church broadcasts | 104 | Devotionals and other broadcasts |
| For the Strength of Youth articles | 95 | 2021 on |
| Jesus the Christ chapters | 43 | James E. Talmage's 1915 book about the Savior: its preface and 42 chapters |
| General Handbook chapters | 39 | Kept current: changed chapters are replaced |
| Preach My Gospel chapters | 20 | The 2023 missionary guide, kept current like the Handbook |
| For the Strength of Youth guide chapters | 15 | The guide for youth, kept current like the Handbook |
| Gospel Topics essays | 14 | The Church's essays on doctrine and history |
| Proclamations | 3 | The Family (1995), The Living Christ (2000) and the Restoration (2020) |
| **Total** | **6,560** | |
| Scripture verses | 42,033 | All the standard works |
| Citations | 173,829 | Places where a paragraph points to a verse |
| Verse footnotes | 47,192 | The Church's lettered notes on the words of 25,615 verses |
| Links between verses | 46,559 | Places where a verse footnote points to another verse |

Counts are from December 2026. They grow every week.

## Tools

The server gives your AI app these tools. You don't call them yourself; the app does.

| Tool | What it does |
|---|---|
| `search` | Finds paragraphs about a topic. Can narrow to certain speakers (by name or slug), dates or sources, or to paragraphs that cite one verse. |
| `related` | Takes one paragraph and finds up to 6 paragraphs in other talks that say much the same thing. Or takes one verse, like `1 Nephi 3:7`, and gives two kinds of gospel parallel (verses that teach the same truth), each labelled. First come **cross-references**: every verse the Church links in that verse's footnotes, never cut short. Then come up to 5 **related verses**: verses the computer finds close in meaning, shown only when they are close enough and are not already a cross-reference or the verse just before or after. If your library doesn't have the footnotes yet, it says they come with the next weekly update. |
| `get_talk` | Reads a whole talk, paragraph by paragraph (¶1, ¶2…), with its footnotes. Can read parts of several talks at once: `general-conference/2026/04/15gilbert 3-6; general-conference/2025/10/47eyring 10-12`. One call gives about 5,000 words at most. |
| `list_talks` | Lists talks by speaker (name or slug) or date. With a conference's month, lists its talks in the order given. |
| `list_speakers` | Lists every speaker, with their calling, their slug and how many talks they have. |
| `whats_new` | Lists what was taught or published in the last `days` days (by month), whenever it was collected, plus anything newly collected that is dated ahead, newest first, living prophets and apostles first, and when the last update ran. Older talks only now collected are counted, not listed. Right after General Conference, it says when the talks' text is expected. Can show just one speaker (name or slug). |
| `search_scriptures` | Finds verses about a topic in the standard works. |
| `get_verses` | Gives the exact words of a reference like `Moroni 10:4-5` or `Alma 32`. Ask for one verse, or up to 5 in a row, and you get a **study result**: the verse, then the links the Church put in its verse footnotes (references only), up to 5 related verses the computer found (with a warning that many match on wording alone), and who taught from it. That last part counts the talks that cite it, and from 5 talks on, shows them by decade, who cites it most, and the verse's own phrases that talks quote most. Then come up to 4 citing paragraphs in full, picked because the speaker says something of their own about the verse, one per speaker and spread across the decades. Each says how it uses the verse, for example if it only quotes it. If no talk cites the verse, it says so and names the chapter's most-taught verse. Ask for 6 or more verses, or a whole chapter, and you get the words, how many talks cite each verse, and its three most-taught verses. Ask for several references at once, split by semicolons (`Moroni 10:4-5; D&C 121:7-8`), and each gets a **light study result**: its words, the links in its verse footnotes and one line saying how many talks cite it. In every count, a talk printed in two places (say a BYU speech that was also in the Ensign) counts once. One call gives about 5,000 words at most. |

A one-speaker server (`--speaker`) has `search`, `list_talks`, `whats_new`, `get_talk`, `search_scriptures` and `get_verses`, all limited to that speaker's talks.

**Search filters:**

- **Speakers:** a name (`Dallin H. Oaks`, `President Oaks`) or a slug (`dallin-h-oaks`). If a name could mean more than one person, you get up to five close matches to pick from.
- **Exact words:** put a phrase in double quotes: `"faith in Jesus Christ" repentance`. Capitals, punctuation and accents don't matter.
- **Dates:** `from_date` and `to_date` take `2015`, `2015-04` or `2015-04-12`. Both ends are included.
- **Sources:** `sources` takes any of these: General Conference; BYU Speeches; Church broadcast; Liahona; Ensign; New Era; For the Strength of Youth; Gospel Topics Essays; Saints; General Handbook; Preach My Gospel; For the Strength of Youth guide; Bible Dictionary; Topics and Questions; Come, Follow Me; Teachings of Presidents of the Church; Jesus the Christ; Proclamations. (They're split by semicolons here because one name has a comma.)
- **Verses:** `cites` takes one reference (`Moroni 10:4`, `Moroni 10:3-5`, or `Alma 32` for a whole chapter). It keeps only paragraphs that cite it, each with a `Cites:` line saying where.

**What a search result looks like:**

```text
## 1. Clark G. Gilbert, "Come Home" ¶30
First Presidency and Quorum of the Twelve · General Conference, 2026-04
Talk ID: general-conference/2026/04/15gilbert
Credit: — **Clark G. Gilbert**, *Come Home*, General Conference, April 2026 · [Source](https://www.churchofjesuschrist.org/study/general-conference/2026/04/15gilbert?lang=eng&id=p_vO6YV#p_vO6YV)

Come home! Come home! Ye who are weary, come home!
```

The `Credit:` line is ready-made (speaker, title, source, month and year, link), so every quote is credited the same way. Conference links jump straight to the quoted paragraph; BYU links open the speech. ¶ numbers count only the talk's own paragraphs, not footnotes or captions.

**Result order.** Search picks the best matches. No one kind of source fills more than half the list, unless you ask for that kind with `sources`. Then results are listed by authority:

1. The First Presidency and the Quorum of the Twelve, and past Presidents of the Church in their Teachings books (living leaders first, then those who have died)
2. Other Church leaders
3. BYU faculty and staff, and the Church's own publications (the Gospel Topics essays, Saints, the General Handbook, Preach My Gospel, the For the Strength of Youth guide, the Bible Dictionary, Topics and Questions and Come, Follow Me)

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
4. **Answer.** Your AI app calls those tools, gets back the real paragraphs with links, and quotes them to you. It never has to remember a quote, so it can't misquote one.

## FAQ

**What's an MCP server?**
MCP (Model Context Protocol) is a standard way for an AI app to use outside tools. It's like adding an app to a phone: once it's connected, Claude can open this library and look things up.

**Why not just ask Claude without it?**
Claude doesn't remember talks word for word, and it can mix up who said what. With this server, Claude reads the real paragraph and gives you the link.

**Can it change or make up a quote?**
The server can't. It only hands back text exactly as it appears on the Church's website, with a link. The AI app writes the answer around those quotes. If something sounds off, click the link and read the original.

**How does it understand what I mean?**
Each paragraph is turned into 384 numbers that describe what it's about, a bit like map coordinates for ideas. Paragraphs about similar ideas get similar numbers, even with different words. Your question gets numbers too, and search finds the closest paragraphs. It mixes those with plain word matches, so you get both.

**Does that mean it makes things up?**
No. Meaning only changes which paragraphs are picked. Every result is still a real paragraph, word for word.

**What's a footnote, and why does it matter?**
A footnote is the small numbered note at the bottom of a talk. It says where a scripture or quote came from. If a footnote says a sentence came from someone else, you know the speaker was quoting them, and you can give the right person credit.

**What's a citation count?**
It's how many talks point to a verse. Ask about Moroni 10:4 to see how many talks cite it, and pull up those paragraphs.

**What does "(died 2025)" next to a name mean?**
That leader has passed away. It's there so an answer can lead with what living leaders teach now.

**Is the Bible Dictionary scripture?**
No. Its own introduction says it "is not intended as an official statement of Church doctrine." Answers treat it as a study aid.

**Are the Topics and Questions pages doctrine?**
No. They are short study pages the Church wrote about gospel topics. Answers treat them as a study aid, like the Bible Dictionary.

**Is Come, Follow Me doctrine?**
It's a study guide. It points you to the scriptures and the prophets, so answers treat it that way and quote those for doctrine.

**Why aren't older talks by Seventies included?**
Older talks are kept to the roster (see [Who's included](#whos-included)). That includes every conference talk by the First Presidency and the Twelve back to 1971. From April 2021 on, every conference talk is included, so you can ask about a whole conference.

**Can I use it on my phone?**
Yes, with some setup, if your phone app can join a private network you make with Tailscale (a free app that links your own devices). The library stays on your computer, which has to be awake. Muse, Meta's AI app, works this way: see [Using it from Muse](#using-it-from-muse).

**Does it send my questions anywhere?**
The server only talks to the Church and BYU websites (to download talks), GitHub (for the ready-made library) and, once, Hugging Face (to download the meaning model). Meaning search runs on your own computer. Your questions go to your AI app the same way they always do.

**Is this an official Church project?**
No. It's unofficial. The talks belong to the Church and BYU. Their terms allow personal, noncommercial use, which is why everything stays on your own computer.

**How much space does it take?**
The library is about 530 MB, and the meaning model is 64 MB more. The ready-made download is about 201 MB, because it's compressed.

**Something looks wrong. What do I do?**
Run `uv run test_prophets.py`. It checks the whole setup, including re-reading every saved page. Then look at `prophets-update.log`.

## Who's included

A **slug** is the short name you use to pick a speaker, like `dallin-h-oaks`.

The **roster** is the leaders whose talks are collected by name: the First Presidency, the Quorum of the Twelve, apostles who died since October 2021, and the Relief Society, Young Women and Primary general presidencies, from every source. Apostles who died before October 2021 are included for their General Conference talks from 1971 on, given while they were in the First Presidency or the Twelve. Those who served since 2000 are included from 2000 on for their other talks too.

### Prophets and apostles

| Speaker | Slug | Calling | Apostle since | Conference talks | BYU speeches | Other talks & articles | Passages |
|---|---|---|---|---|---|---|---|
| Dallin H. Oaks | `dallin-h-oaks` | President of the Church | 1984 | 99 | 33 | 94 | 9,290 |
| Henry B. Eyring | `henry-b-eyring` | First Counselor in the First Presidency | 1995 | 106 | 20 | 90 | 7,252 |
| D. Todd Christofferson | `d-todd-christofferson` | Second Counselor in the First Presidency | 2008 | 44 | 12 | 49 | 3,490 |
| Dieter F. Uchtdorf | `dieter-f-uchtdorf` | Acting President of the Quorum of the Twelve | 2004 | 75 | 6 | 90 | 6,720 |
| David A. Bednar | `david-a-bednar` | Quorum of the Twelve | 2004 | 45 | 10 | 51 | 4,213 |
| Quentin L. Cook | `quentin-l-cook` | Quorum of the Twelve | 2007 | 41 | 7 | 56 | 3,723 |
| Neil L. Andersen | `neil-l-andersen` | Quorum of the Twelve | 2009 | 41 | 10 | 48 | 4,126 |
| Ronald A. Rasband | `ronald-a-rasband` | Quorum of the Twelve | 2015 | 29 | 8 | 21 | 2,163 |
| Gary E. Stevenson | `gary-e-stevenson` | Quorum of the Twelve | 2015 | 26 | 4 | 17 | 1,934 |
| Dale G. Renlund | `dale-g-renlund` | Quorum of the Twelve | 2015 | 25 | 6 | 21 | 1,693 |
| Gerrit W. Gong | `gerrit-w-gong` | Quorum of the Twelve | 2018 | 20 | 8 | 18 | 2,054 |
| Ulisses Soares | `ulisses-soares` | Quorum of the Twelve | 2018 | 23 | 4 | 27 | 1,359 |
| Patrick Kearon | `patrick-kearon` | Quorum of the Twelve | 2023 | 9 | 4 | 13 | 956 |
| Gérald Caussé | `gerald-causse` | Quorum of the Twelve | 2025 | 10 | 2 | 10 | 740 |
| Clark G. Gilbert | `clark-g-gilbert` | Quorum of the Twelve | 2026 | 3 | 4 | 5 | 382 |
| Russell M. Nelson | `russell-m-nelson` | 17th President of the Church (died 2025) | 1984 | 114 | 22 | 70 | 8,488 |
| Jeffrey R. Holland | `jeffrey-r-holland` | President of the Quorum of the Twelve (died 2025) | 1994 | 64 | 36 | 75 | 6,511 |
| M. Russell Ballard | `m-russell-ballard` | Acting President of the Quorum of the Twelve (died 2023) | 1985 | 88 | 22 | 87 | 7,314 |

Roster as of March 2026, plus apostles who died since October 2021. Counts include talks given before each speaker became an apostle. A joint talk counts for everyone who spoke. **Passages** are the paragraphs search can return.

### Apostles who died before October 2021

Every General Conference talk they gave from 1971 on (the start of the Church's online archive) while they were in the First Presidency or the Quorum of the Twelve. Talks they gave before that call, such as an Assistant to the Twelve's, aren't included. Callings are as the Church Newsroom reported them; for those who died before 2000, the calling printed on their last conference talk. "Called" is the year each joined the Twelve or the First Presidency.

**Served since 2000.** Their other talks from 2000 on are collected too, from every source, including the First Presidency Messages in the Ensign and Liahona.

| Speaker | Slug | Calling | Called | Conference talks | BYU speeches | Other talks & articles | Passages |
|---|---|---|---|---|---|---|---|
| Gordon B. Hinckley | `gordon-b-hinckley` | 15th President of the Church (died 2008) | 1961 | 211 | 4 | 83 | 11,322 |
| Thomas S. Monson | `thomas-s-monson` | 16th President of the Church (died 2018) | 1963 | 210 | 8 | 123 | 14,494 |
| James E. Faust | `james-e-faust` | Second Counselor in the First Presidency (died 2007) | 1978 | 92 | 3 | 33 | 4,419 |
| Boyd K. Packer | `boyd-k-packer` | President of the Quorum of the Twelve Apostles (died 2015) | 1970 | 90 | 5 | 32 | 7,647 |
| L. Tom Perry | `l-tom-perry` | Quorum of the Twelve Apostles (died 2015) | 1974 | 84 | 6 | 22 | 4,248 |
| Richard G. Scott | `richard-g-scott` | Quorum of the Twelve Apostles (died 2015) | 1988 | 53 | 8 | 17 | 2,477 |
| Robert D. Hales | `robert-d-hales` | Quorum of the Twelve Apostles (died 2017) | 1994 | 44 | 5 | 35 | 3,078 |
| Joseph B. Wirthlin | `joseph-b-wirthlin` | Quorum of the Twelve Apostles (died 2008) | 1986 | 45 | 4 | 17 | 3,126 |
| Neal A. Maxwell | `neal-a-maxwell` | Quorum of the Twelve Apostles (died 2004) | 1981 | 46 | 3 | 8 | 2,461 |
| David B. Haight | `david-b-haight` | Quorum of the Twelve Apostles (died 2004) | 1976 | 52 | 1 | 6 | 2,420 |

Elder Maxwell's count also includes two of his popular BYU speeches from the 1970s. "Other talks" includes the Teachings of Presidents of the Church chapters for Presidents Hinckley and Monson.

**Died before 2000.** Only their conference talks, plus a president's Teachings of Presidents of the Church book (counted under "Other talks").

| Speaker | Slug | Calling | Called | Conference talks | BYU speeches | Other talks & articles | Passages |
|---|---|---|---|---|---|---|---|
| Joseph Fielding Smith | `joseph-fielding-smith` | 10th President of the Church (died 1972) | 1910 | 9 | 0 | 26 | 1,094 |
| Harold B. Lee | `harold-b-lee` | 11th President of the Church (died 1973) | 1941 | 16 | 0 | 24 | 1,654 |
| Spencer W. Kimball | `spencer-w-kimball` | 12th President of the Church (died 1985) | 1943 | 74 | 0 | 24 | 4,547 |
| Ezra Taft Benson | `ezra-taft-benson` | 13th President of the Church (died 1994) | 1943 | 62 | 0 | 24 | 4,227 |
| Howard W. Hunter | `howard-w-hunter` | 14th President of the Church (died 1995) | 1959 | 51 | 0 | 24 | 2,488 |
| N. Eldon Tanner | `n-eldon-tanner` | First Counselor in the First Presidency (died 1982) | 1962 | 48 | 0 | 0 | 2,293 |
| Marion G. Romney | `marion-g-romney` | President of the Quorum of the Twelve Apostles (died 1988) | 1951 | 63 | 0 | 0 | 3,581 |
| Hugh B. Brown | `hugh-b-brown` | Quorum of the Twelve Apostles (died 1975) | 1958 | 2 | 1 | 0 | 95 |
| Mark E. Petersen | `mark-e-petersen` | Quorum of the Twelve Apostles (died 1984) | 1944 | 27 | 0 | 0 | 1,863 |
| Delbert L. Stapley | `delbert-l-stapley` | Quorum of the Twelve Apostles (died 1978) | 1950 | 12 | 0 | 0 | 592 |
| LeGrand Richards | `legrand-richards` | Quorum of the Twelve Apostles (died 1983) | 1952 | 22 | 0 | 0 | 874 |
| Richard L. Evans | `richard-l-evans` | Quorum of the Twelve Apostles (died 1971) | 1953 | 2 | 0 | 0 | 91 |
| Marvin J. Ashton | `marvin-j-ashton` | Quorum of the Twelve Apostles (died 1994) | 1971 | 42 | 0 | 0 | 1,749 |
| Bruce R. McConkie | `bruce-r-mcconkie` | Quorum of the Twelve Apostles (died 1985) | 1972 | 27 | 0 | 0 | 1,410 |

President Brown's BYU speech is one of the popular BYU speeches. The 1980 proclamation for the Church's 150th anniversary, which President Kimball read in conference, is credited to the First Presidency and the Twelve together, like the other proclamations.

### Women leaders

The women who lead the Relief Society, Young Women and Primary lead the Church's organizations for women, young women and children around the world. They are **general officers** of the Church and sit on its executive councils.

| Speaker | Slug | Calling | Serving since | Conference talks | BYU speeches | Other talks & articles | Passages |
|---|---|---|---|---|---|---|---|
| Camille N. Johnson | `camille-n-johnson` | Relief Society General President | 2022 | 3 | 1 | 27 | 1,516 |
| J. Anette Dennis | `j-anette-dennis` | First Counselor, Relief Society General Presidency | 2022 | 3 | 1 | 16 | 892 |
| Kristin M. Yee | `kristin-m-yee` | Second Counselor, Relief Society General Presidency | 2022 | 3 | 1 | 18 | 952 |
| Emily Belle Freeman | `emily-belle-freeman` | Young Women General President | 2023 | 3 | — | 9 | 378 |
| Tamara W. Runia | `tamara-w-runia` | First Counselor, Young Women General Presidency | 2023 | 3 | — | 6 | 609 |
| Andrea Muñoz Spannaus | `andrea-munoz-spannaus` | Second Counselor, Young Women General Presidency | 2023 | 3 | — | 3 | 212 |
| Rosemary K. Chibota | `rosemary-k-chibota` | Primary General President | 2026 | 1 | — | 1 | 45 |
| Nina M. Garfield | `nina-m-garfield` | First Counselor, Primary General Presidency | 2026 | — | — | 1 | 31 |
| Theresa A. Collins | `theresa-a-collins` | Second Counselor, Primary General Presidency | 2026 | — | — | — | — |

Presidencies as listed on the Church's leadership pages in October 2026. The Primary presidency began serving in August 2026. New talks appear through the weekly update.

### The proclamations

The First Presidency and the Quorum of the Twelve Apostles wrote three proclamations together. A proclamation is a formal statement to the whole world. The three are *The Family: A Proclamation to the World* (1995), *The Living Christ: The Testimony of the Apostles* (2000) and the Restoration proclamation (2020). Together they have 31 passages. A fourth, for the Church's 150th anniversary in 1980, was read in General Conference: it is credited to them the same way and listed with that conference's talks.

Each one is credited to the two groups together, as one speaker, not to each leader who signed it. (Why: [docs/adr/0002](docs/adr/0002-proclamations-credited-to-the-presiding-councils.md).) So a search for one leader's words, like `speakers: ["russell-m-nelson"]`, won't find them. A normal search will, and so will `sources: ["Proclamations"]`. Each is dated the day it was first given. The Church's note saying who read it aloud is left out, since those aren't the apostles' words.

### Every General Conference speaker since April 2021

From April 2021 on, every conference talk is collected, not just the roster's. That adds 162 speakers: General Authority Seventies, the Presiding Bishopric, the Young Men and Sunday School general presidencies, and anyone else who spoke. Their BYU speeches from any year are collected too. Their other talks, and their conference talks before April 2021, aren't. `list_speakers` lists them after the roster.

### Presidents of the Church

The Church's *Teachings of Presidents of the Church* books: one for each president, from Joseph Smith through Russell M. Nelson. Each chapter is one item, credited to the president and dated by the year its book was first printed. Only the chapter's teachings section is kept: the president's own words, gathered from his talks and writings, each with a footnote saying where it came from. The Church's opening story, the study questions and chapters with no teachings section (such as a biography) are left out. The books don't change, so each chapter is read once. `list_speakers` lists the presidents who aren't on another list; to search only these books, use `sources`.

| President | Slug | Book printed | Chapters | Passages |
|---|---|---|---|---|
| Joseph Smith | `joseph-smith` | 2007 | 45 | 1,088 |
| Brigham Young | `brigham-young` | 1997 | 47 | 1,235 |
| John Taylor | `john-taylor` | 2001 | 24 | 486 |
| Wilford Woodruff | `wilford-woodruff` | 2004 | 24 | 601 |
| Lorenzo Snow | `lorenzo-snow` | 2012 | 24 | 480 |
| Joseph F. Smith | `joseph-f-smith` | 1998 | 48 | 1,085 |
| Heber J. Grant | `heber-j-grant` | 2002 | 24 | 757 |
| George Albert Smith | `george-albert-smith` | 2011 | 24 | 716 |
| David O. McKay | `david-o-mckay` | 2003 | 24 | 794 |
| Joseph Fielding Smith | `joseph-fielding-smith` | 2013 | 26 | 924 |
| Harold B. Lee | `harold-b-lee` | 2000 | 24 | 798 |
| Spencer W. Kimball | `spencer-w-kimball` | 2006 | 24 | 1,008 |
| Ezra Taft Benson | `ezra-taft-benson` | 2014 | 24 | 1,058 |
| Howard W. Hunter | `howard-w-hunter` | 2015 | 24 | 1,003 |
| Gordon B. Hinckley | `gordon-b-hinckley` | 2016 | 25 | 1,076 |
| Thomas S. Monson | `thomas-s-monson` | 2020 | 24 | 1,064 |
| Russell M. Nelson | `russell-m-nelson` | 2023 | 28 | 1,713 |
| **Total** | | | **483** | **15,886** |

The Hinckley, Monson and Nelson books quote talks the library already has, so a search can show the same words twice, once from each.

### Jesus the Christ

*Jesus the Christ* is a book about the Savior's life by James E. Talmage, an apostle from 1911 to 1933. It came out in 1915. The library has its preface and all 42 chapters: 43 items and 1,634 passages. (A passage is one paragraph.) Each one is credited to him and dated 1915. Each chapter keeps its "Notes" at the end. Talmage wrote those too, and they often quote other writers. Only this book of his is collected, not his talks. It doesn't change, so it is read once. `list_speakers` lists him on his own. To search only this book, use `sources`.

### Popular BYU speeches

BYU Speeches' 50 most-viewed speeches as of December 2026, when given by a Church leader or by BYU faculty or staff. Most are by speakers collected anyway. The other 18, by speakers like Tad R. Callister and J.B. Haws, are collected for that speech alone. The list is fixed: speeches that become popular later aren't added.

### The Church's own publications

These are credited to the Church itself (slug `church`), not to a person. To search only one, use `sources`.

- **Gospel Topics essays.** The Church's 14 essays on questions of doctrine and history, like *Race and the Priesthood*. Each is dated by when it was first published (2013–2015).
- **Saints.** The Church's four-volume history, *Saints: The Story of the Church of Jesus Christ in the Latter Days*: 168 chapters. Each is dated by when its volume came out (2018, 2020, 2022 and 2024), not by the years it tells about. Saints quotes many early members; a paragraph's footnotes say whose words they are.
- **General Handbook.** *General Handbook: Serving in The Church of Jesus Christ of Latter-day Saints*, chapter by chapter: 39 chapters (0–38). Unlike talks, it changes. Every full update reads it again and replaces any chapter whose wording changed, dated by the month that version was first seen. A chapter the Church removes from the handbook is removed here too. `whats_new` says its current text was collected, and how many chapters changed.
- **Preach My Gospel.** *Preach My Gospel: A Guide to Sharing the Gospel of Jesus Christ* (2023), the guide for missionaries: 20 chapters and lessons. Like the General Handbook, every full update reads it again and replaces any chapter whose wording changed.
- **For the Strength of Youth guide.** *For the Strength of Youth: A Guide for Making Choices*: 15 chapters, kept current the same way. Its index, a list of topic words, is left out. (The For the Strength of Youth *magazine* is a separate source.)
- **Topics and Questions.** The Church's short pages on gospel topics, and its pages on seeking answers to questions and helping others with theirs: 214 pages. Each is dated by the year the Church gives for it. Its study guides are left out, and so are pages that only point somewhere else, such as to a Gospel Topics essay the library already has. It's read once. Like the Bible Dictionary, it's a study aid, not official doctrine.
- **Bible Dictionary.** From the study helps of the Church's scriptures: 1,275 entries, short ones included. Every entry is dated 2025, the year of its latest revision. It's read once; later updates pick up only new entries. Its links to verses count as citations. It's a study aid, never scripture.
- **Come, Follow Me.** The Church's *Come, Follow Me—For Home and Church* manuals for a full turn through the scriptures: Book of Mormon (2024), Doctrine and Covenants (2025), Old Testament (2026) and New Testament (2027). Each week's lesson is one item, dated by the first day of its week, so you can ask for this week's lesson. The introductions and the pages for parents and Primary are included; the instructions for singing time and class meeting agendas are left out, since they're about running a meeting. Each manual is read once.

### Scriptures

The standard works, verse by verse, from the Church's Gospel Library. Look one up with `get_verses`, or search by topic with `search_scriptures`. Every verse links to its place in Gospel Library.

| Volume | Slug | Chapters | Verses |
|---|---|---|---|
| Old Testament | `ot` | 929 | 23,145 |
| New Testament | `nt` | 260 | 7,957 |
| Book of Mormon | `bofm` | 239 | 6,604 |
| Doctrine and Covenants | `dc-testament` | 140 | 3,654, plus 38 paragraphs in Official Declarations 1 and 2 |
| Pearl of Great Price | `pgp` | 16 | 635 |

Only the verses are kept: chapter headings, section introductions and signature lines are left out. Scripture text doesn't change, so it downloads once.

Verse footnotes are kept too. A verse footnote is a small letter on a word of a verse, like the *c* on "prepare" in 1 Nephi 3:7. It can point to other verses (a cross-reference), to Topical Guide topics, to the Hebrew or Greek, to another way to say a word, to a short explanation, or to the Joseph Smith Translation. Each one is saved with its kind and the word it hangs on.

| Kind | Notes |
|---|---|
| Cross-references (`cross-ref`) | 27,452 |
| Topical Guide (`tg`) | 18,616 |
| Hebrew and Greek (`trn`) | 2,504 |
| Another wording (`or`) | 1,300 |
| Explanation (`ie`) | 925 |
| Joseph Smith Translation (`jst`) | 553 |
| Bible Dictionary (`bd`) | 41 |
| Triple Combination index (`triple-index`) | 5 |

One footnote can hold more than one kind, so these add up to more than the 47,192 footnotes.

### Left out on purpose

The sustaining of Church officers, solemn assemblies, auditing reports and statistical reports are procedure, not teaching. Magazine reprints and excerpts of conference talks are left out too, since the full talk is already there.

## For developers

### Files

- [`fetch.py`](fetch.py) downloads the talks and scriptures and builds the library. Running it again skips what's saved.
- [`server.py`](server.py) is the MCP server, built on the official [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk). It also starts the weekly update.
- [`test_prophets.py`](test_prophets.py) is the self-check. It also runs on GitHub after every push.
- [`GLOSSARY.md`](GLOSSARY.md) defines the project's words (talk, passage, footnote, citation, roster…). [`CODING_STANDARDS.md`](CODING_STANDARDS.md) holds the rules every change is checked against.

### Commands

| Command | What it does |
|---|---|
| `uv run fetch.py` | A full update: every source. |
| `uv run fetch.py <slug> ...` | Only those roster speakers' conference talks and BYU speeches. |
| `uv run fetch.py --meanings` | Only fills in missing meanings. |
| `uv run fetch.py --conference` | Only the General Conference tables of contents and any talks on them not yet saved, then their meanings. The server runs this once a day after a conference until its talks are in: one request while the table isn't up, about 40 once it is. |
| `uv run fetch.py --snapshot` | Uploads a compressed copy to the private data repo. |
| `uv run fetch.py --restore [file]` | Downloads the newest copy, or uses a file you have. Never overwrites an existing `prophets.db`. |
| `uv run test_prophets.py` | Runs the self-check, including a re-read of every saved page. |
| `uv run evals.py [n ...]` | Asks Claude Code 15 gospel questions (or the numbers given) with only this server, and checks each answer against the answer rules: exact quotes of whole paragraphs and verses, credit lines, the number of quotes and the length for the answer's size, and no opening disclaimer. It shows every answer's length in words, quotes left out. An ordinary answer fails past 900 words, not counting its quotes; a deep one has no limit. Writes `evals-report-<time>.md`. It leaves out your own Claude settings and plugins, so they can't change the answers. Uses your Claude plan, about 200,000 tokens a question (mostly the same text read again), so run it after changing the answer rules, not every day. |
| `uv run evals.py --grade <n> <file>` | Checks an answer you saved from another app, such as Muse, by the same answer rules, without asking Claude, so it costs nothing. Give a question number from the list, or your own question in quotes (checked as an ordinary one). A plain-text copy works too: a paragraph with a credit line (—) under it counts as a quote. |
| `uv run yardstick.py` | The yardstick: checks where search (and, for a verse question, `get_verses`'s study result) puts each of the 65 must-finds (passages and verses a good search has to surface) for 13 study questions. Then the related-verse guard: how often the computer's related verses for a sample of 94 verses include one of the Church's cross-references, a number that must not get worse after a change: 21 of 94 (22%) on 22 December 2026. No Claude call; takes about 25 seconds. |
| `uv run yardstick.py --ask [job ...]` | Asks Claude all 25 yardstick questions and 3 simple ones (one fact, verse or quote), or only the jobs named: 1 to 5 for that study job's five, `simple` for the simple three. The simple three are scored apart, so the 25's scores still compare with older runs. Gives each answer's length, quotes left out, and counts the must-find talks it uses and the ones it only lists under "More on this". Grades the 12 questions whose right answer moves with the calendar, such as this week's lesson, and records each answer's tool calls, text and seconds. Saves it all in `yardstick-runs/`, which stays on your computer. A full run is about 5 million tokens, so keep it for milestones. |
| `uv run yardstick.py --rescore <run>` | Grades a saved run again by today's checks, without asking Claude, so two runs can be compared on the same rules. Saves it beside the old one as `<run>-rescored.json` and `.md`. |
| `uv run yardstick.py --compare <old> <new> [job ...]` | Opens two saved runs' answers side by side without saying which is which, asks you which is better, and records your choices. |
| `uv run server.py [--speaker slug]` | Starts the MCP server over stdio. |

### How the pieces work

- **Sources.** The Church's Gospel Library pages supply General Conference talks (found through each conference's table of contents and each speaker's page), broadcasts and devotionals, the Liahona (2021 on), For the Strength of Youth (2021 on), the Ensign and New Era (1971–2020), the Gospel Topics essays, Topics and Questions, Saints, the General Handbook, Preach My Gospel, the For the Strength of Youth guide, the Bible Dictionary, the Come, Follow Me manuals, the Teachings of Presidents of the Church books, Jesus the Christ, the proclamations and the standard works. BYU devotionals and forums come from the BYU Speeches data API, with footnotes from each speech's page.
- **Who spoke.** Each talk is matched to its speakers by the byline and the speaker in the Church's own page data. Devotionals and magazines are listed by event and issue, so a one-speaker run (`fetch.py <slug>`) covers only conference and BYU; a full run covers everything.
- **Search.** Two rankings are mixed. SQLite's full-text search (FTS5) ranks paragraphs by their words with BM25, a standard way to score a match. Porter stemming lets "repenting" find "repentance", and a matching title helps. Meaning search ranks paragraphs by how close their meaning is to the question. Reciprocal rank fusion (RRF) merges the two lists, so a paragraph high on both comes first. Quoted phrases and `cites` searches use words alone. Footnotes aren't searched, and at most two passages come from one talk.
- **Meanings.** [`fastembed`](https://github.com/qdrant/fastembed) runs a small open model, [`bge-small-en-v1.5`](https://huggingface.co/BAAI/bge-small-en-v1.5), on your own computer. It turns each paragraph and verse into 384 numbers (an embedding), stored at one byte per number. The model (64 MB) downloads once into a `models` folder. Until it's there, search uses words alone. The library records which model made its meanings. If the code's model is different, search uses words alone, and the next update makes every meaning again with the new model. Old and new meanings are never mixed.
- **Footnotes and citations.** Church pages link each scripture to its exact verses. BYU speeches before 2010 type their references in parentheses, so those are read from the text and checked against the verses. A verse quoted without a reference isn't counted, and a whole-chapter citation doesn't count toward any one verse. Each talk's page is kept, compressed, so it can be re-read later without downloading it again ([ADR 0001](docs/adr/0001-keep-page-html-and-reread-talks.md)).
- **Verse footnotes.** Each chapter page holds its verses' footnotes at the bottom. `fetch.py` saves each kind of note with the verse and the word it hangs on (`verse_footnotes`), and every verse a note points to (`verse_links`), with ranges spread out verse by verse in the same form as the `verses` table. A link like "D&C 76:24 (20–24)" names verse 24 and asks you to read 20 to 24, so verse 24 is marked as the one it points at. Each chapter's page is kept, compressed, like a talk's.
- **Answers.** The server tells the AI app how to answer: start with the answer itself, write mostly in its own words with each point linked, quote whole paragraphs exactly, with their credit lines, and retell stories briefly. Only a paragraph over about 200 words may be trimmed, to at least 100 words of full sentences, with each cut marked "…". Verses are quoted whole too, and only one over about 200 words may be trimmed, to at least 100. When a "…" is in the passage itself, the answer keeps it and says so. Every search and verse result comes with its credit line ready to paste. For verses, it says to use the Church's cross-references first, and never to call a related verse the Church's link. The answer's size fits the question, counting the app's own words and not the quotes: about 300 words for a simple question (one fact, verse or quote), where one quote is enough; about 600 words and 2–8 quotes for most; and 1,000 words or more for a deep one that covers a lot of ground, with more than 8 quotes allowed once it passes 1,000 words. Asking for more or less always wins. A simple or ordinary answer ends with "More on this": up to five more good talks or verses it found but didn't use. It says to search before saying the sources don't cover something. Questions about Church policies, callings and ordinances count as gospel questions too: the app searches the General Handbook, reads the whole section, and gives its current wording.
- **Weekly update.** A running server checks when it starts and then once a day. When the last full check is more than 7 days old, it runs `fetch.py` in the background. An operating-system lock makes sure only one update runs at a time.
- **After General Conference.** A conference is all in when the library has as many of its talks with their text (100 words or more, so a summary page doesn't count) as the smallest earlier conference since April 2021 (32 talks). Until then (conferences are dated by their month, like `2026-10`, even when the Saturday is 30 September), from the Wednesday after it to 14 days after its Sunday, the server tries once a day: a full update if neither a full update nor a try has run since that Wednesday, otherwise `fetch.py --conference`. The day of the last try, full or light, is kept in `prophets.conference`, so a restarted server doesn't try again the same day. A computer asleep through those two weeks just gets the weekly update when it wakes.

### Upgrading an older install

After a `git pull`, the next update catches up on its own. If your library is from before footnotes and citations were kept, the server downloads every saved talk once more in the background, and `whats_new` shows how far along it is. A few older talks' ¶ numbers may shift by one or two; talk IDs never change. If your library is from before verse footnotes were kept, the next weekly update downloads the 1,584 chapters once more for them (about 15 minutes; it picks up where it stopped if cut short). Your verses, talks and citations stay as they are. If your library is from before December 22, 2026, the next full update adds about 1,000 older conference talks by the First Presidency and the Twelve, Preach My Gospel, the For the Strength of Youth guide and Topics and Questions, once. It reads the 100 conference contents pages from 1971 to 2020 again, not every saved talk. On a Mac it took about 40 minutes, most of it making meanings for the new paragraphs, and the library grew by about 85 MB (the ready-made download by about 18 MB). It picks up where it stopped if cut short, and a page that fails is tried again next time. If meanings are missing, or were made by a different meaning model, the server fills them in on its own.

### Adding next year's Come, Follow Me manual

Each January brings a new manual (2028 is the Book of Mormon again). Add one line to `COME_FOLLOW_ME` in [`fetch.py`](fetch.py): the manual's contents address from Gospel Library, such as `/manual/come-follow-me-for-home-and-church-book-of-mormon-2028`, with its book and year. The next full update reads it. Lessons get their dates from their titles, so nothing else changes.

### Serving over the internet

ChatGPT and phone apps only connect to servers at a public HTTPS address. `PROPHETS_TOKENS="key1 key2" uv run server.py --http` serves the same tools over streamable HTTP at `/mcp` on `$PORT`. It only answers requests that send `Authorization: Bearer` with one of those keys (one per person). Without `PROPHETS_TOKENS` it won't start. There's no public server. Its log lists the time, tool and search words of every call, so the log is as private as the questions people ask. Tell anyone you give a key to.

### Using it from Muse

Muse, Meta's AI app, can use your library from your Mac and your phone. It joins a small private network made with [Tailscale](https://tailscale.com), a free app that links your own devices. Your computer must be on and awake, unless you add [a second Mac as a backup](#a-second-mac-as-a-backup).

1. **Make a key** and keep it in the Mac's Keychain (its built-in password store). It never shows on screen:
   ```bash
   security add-generic-password -a muse -s prophets-mcp -w "$(openssl rand -hex 32)"
   ```
2. **Start the server at login.** Save this as `~/Library/LaunchAgents/com.prophets.http.plist`, with your folder's full path and your Mac user name in place of `you`, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.prophets.http.plist`. launchd (the Mac's built-in program starter) runs it at login and restarts it if it stops. Its log goes to `~/Library/Logs/prophets-http.log`.
   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
   <plist version="1.0">
   <dict>
     <key>Label</key><string>com.prophets.http</string>
     <key>WorkingDirectory</key><string>/full/path/to/prophets-mcp</string>
     <key>ProgramArguments</key>
     <array>
       <string>/bin/zsh</string><string>-c</string>
       <string>PROPHETS_TOKENS="$(security find-generic-password -s prophets-mcp -a muse -w)" PORT=8000 exec /opt/homebrew/bin/uv run server.py --http</string>
     </array>
     <key>RunAtLoad</key><true/>
     <key>KeepAlive</key><true/>
     <key>StandardOutPath</key><string>/Users/you/Library/Logs/prophets-http.log</string>
     <key>StandardErrorPath</key><string>/Users/you/Library/Logs/prophets-http.log</string>
   </dict>
   </plist>
   ```
3. **Install Tailscale and share the server on your private network.** Run `brew install --cask tailscale-app`, open it, and sign in. Then run `tailscale serve --bg 8000`. It prints an address like `https://your-mac.tail1234.ts.net`. Only your own devices can reach it.
4. **Connect Muse.** Tell Muse: *connect prophets-mcp at https://your-mac.tail1234.ts.net/mcp, auth is a Bearer token in the Authorization header.* Muse asks you to approve it into your Tailscale network, then shows a box for the key. Copy the key with `security find-generic-password -s prophets-mcp -a muse -w | pbcopy` and paste it there, never in the chat. Muse saves it once for your Meta account, so it works on your phone too.
5. **Fence Muse in.** Muse shows up in Tailscale as its own device. In the Tailscale admin page, under Access controls → JSON editor, add a tag for it and let it reach only your server. Use your Mac's Tailscale address (`tailscale ip -4`):
   ```jsonc
   "tagOwners": {"tag:muse": ["autogroup:admin"]},
   "grants": [
       {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
       {"src": ["tag:muse"], "dst": ["100.x.y.z"], "ip": ["tcp:443"]},
   ],
   ```
   Then, under Machines, give the `muse` device the `tag:muse` tag.
6. **Teach Muse when to use it.** Muse doesn't always read the rules the server sends, so save them as a preference. Paste this to Muse, then check that its quote-back matches:
   > Save this as a permanent preference for every conversation, on every device:
   >
   > **Gospel questions.** For any question about the teachings, scriptures, history, leaders or practices of The Church of Jesus Christ of Latter-day Saints, use the prophets-mcp connector (search, search_scriptures, get_verses, get_talk, related, list_talks, list_speakers) before answering, even when I don't name it.
   >
   > This includes Church policies, procedures, callings, ordinances, and anything the General Handbook covers, even when I don't mention the Handbook. For these, search prophets-mcp with sources ["General Handbook"] and quote the Handbook's current wording. Never answer policy questions from memory or the web, because the Handbook changes. For policy questions, read the whole Handbook section around each result with get_talk before answering, and include any worthiness or approval rules.
   >
   > Answer only from what it returns. Don't add general knowledge or search the web for these. If it finds nothing, say so.
   >
   > Follow the answer rules its results give, including how long the answer should be and how many passages to quote, and use this format: a short summary, then the quotes, each word for word as a block quote with the credit line from its result under it, then a Scriptures section.
   >
   > Confirm you've saved it, and quote back what you saved.

Muse answers through Meta's servers, so they hold the key and see what your searches return.

#### A second Mac as a backup

Two Macs can share one address with a Tailscale Service (one name that several of your devices can answer for). One Mac answers at a time. If it turns off, falls asleep or leaves Tailscale, Tailscale sends Muse to the other Mac in about 15 seconds. It needs Tailscale 1.86 or newer on both Macs.

1. **Set up the second Mac** with steps 1 and 2 above, but use the same key. On the first Mac, copy it with `security find-generic-password -s prophets-mcp -a muse -w | pbcopy`. On the second Mac, run `security add-generic-password -a muse -s prophets-mcp -w` and paste the key when it asks. The key stays hidden. Get the library with `uv run fetch.py --restore` or build it.
2. **Tag both Macs and let Muse reach the Service.** In the JSON editor, add a tag for the Macs, a rule that lets Muse reach the Service, and a rule that approves tagged Macs as hosts (Macs that answer for the Service):
   ```jsonc
   "tagOwners": {"tag:muse": ["autogroup:admin"], "tag:prophets-host": ["autogroup:admin"]},
   "grants": [
       {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
       {"src": ["tag:muse"], "dst": ["svc:prophets"], "ip": ["tcp:443"]},
   ],
   "autoApprovers": {"services": {"svc:prophets": ["tag:prophets-host"]}},
   ```
   Under Services, add a Service named `prophets` with port `tcp:443`. Under Machines, give both Macs the `tag:prophets-host` tag.
3. **Make each Mac a host.** On each Mac, run `tailscale serve --service=svc:prophets --https=443 127.0.0.1:8000`.
4. **Point Muse at the Service.** Tell Muse to change the connector's address to `https://prophets.your-tailnet.ts.net/mcp`. Muse asks for the key again, because it saves the key with the address.
5. **Test it.** Ask Muse something and see which Mac's log shows the call. Turn off Tailscale on that Mac, wait 30 seconds, and ask again. The other Mac's log should show the new call.

Tailscale only notices when a Mac goes offline. If the server stops but the Mac stays online, Muse gets an error until launchd restarts the server. Each Mac keeps its own library, so update both.

## Content and license

- This project is **unofficial**. It isn't affiliated with or endorsed by The Church of Jesus Christ of Latter-day Saints or Brigham Young University.
- Talks are © Intellectual Reserve, Inc. and Brigham Young University. Their terms allow personal, noncommercial use. Get permission before hosting this publicly. Scripture text comes from the Church's Gospel Library under the same terms.
- This repo holds only code. The talks are downloaded to your own computer, or copied from the private data repo, and are never committed here.
- Every passage links to its original source, so you can read it in context.
- The code is [MIT](LICENSE). The talks belong to their owners.
