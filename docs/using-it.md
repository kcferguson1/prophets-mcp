# Using the library

[← Back to the README](../README.md)

The tools your AI app gets, how to search well, how the library stays current, and more answers to common questions.

## More to ask

- *"What were the main themes of the October 2026 general conference?"*
- *"Which Book of Mormon verses talk about charity?"*
- *"What other scriptures teach the same thing as 1 Nephi 3:7?"*
- *"What does the General Handbook say about ministering?"*
- *"What does the Bible Dictionary say about faith?"*
- *"What does Preach My Gospel teach about the Restoration?"*
- *"What's new in the prophets MCP?"*

The server tells your AI app to use it for every question about the Church's teachings, scriptures, history, leaders or practices. It also tells the app to answer only from what it finds, and to say so when it finds nothing.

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

## Just one speaker

Add `--speaker` and a slug (a short name from [Who's included](whats-inside.md#whos-included)) to make a server for that one person:

```bash
claude mcp add johnson -- uv run --directory "$PWD" server.py --speaker camille-n-johnson
```

## Keeping it up to date

**It updates itself.** While your AI app is open, the server checks once a day. If it's been more than a week since the last full update, it downloads anything new in the background. You can keep asking questions while it works.

**After General Conference it doesn't wait a week.** Conference is the weekend of the first Sunday of April and October. The talks' written text comes out a few days later, usually by the Wednesday. So from that Wednesday, the server updates the same day. If the text isn't out yet, or only part of it, it looks again once a day, a small check of only the conference's page, until all the talks are in. After two weeks it stops looking daily, and the weekly update carries on. It never uses the videos' captions, only the Church's written text, so every quote is exact.

- **See what's new:** ask *"What's new in the prophets MCP?"* It lists what was taught or published lately, newest first, with the living prophets and apostles at the top. That includes this month's magazine, which the update collected weeks earlier, and next month's issue, marked as dated ahead. A book in many parts, like a Come, Follow Me manual, is one line. Older talks the update only now collected are just counted, one line per source. The first line says when the last update ran. Right after a conference, it says when the talks are expected.
- **Update right now:** run `uv run fetch.py`.
- **Get new speakers or features:** run `git pull`. The next update catches up on its own.
- **See what an update did:** open `prophets-update.log`. Lines that start with `!` are pages it couldn't read.

Only one update runs at a time. If you start a second one, it says so and stops.

### Copy the library to another computer

If one of your computers already has the library, you can upload a copy and download it on the other one ([the ready-made copy](../README.md#setting-up-on-another-computer)).

Did someone give you a copy as a file? Use it instead: `uv run fetch.py --restore prophets.db.gz` (a `.db` file works too). Either way, do it before you connect your app.

On the computer that has it:

```bash
uv run fetch.py --snapshot
```

This uploads a compressed copy (about 201 MB) to the private data repo. It keeps the 3 newest copies. A second copy made on the same day replaces that day's copy.

The copies live in a **private** repo, `prophets-mcp/prophets-mcp-data`, never in this public one. To use a different repo, set `PROPHETS_DATA_REPO`.

## More questions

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
Older talks are kept to the roster (see [Who's included](whats-inside.md#whos-included)). That includes every conference talk by the First Presidency and the Twelve back to 1971. From April 2021 on, every conference talk is included, so you can ask about a whole conference.

**Can I use it on my phone?**
Yes, with some setup, if your phone app can join a private network you make with Tailscale (a free app that links your own devices). The library stays on your computer, which has to be awake. Muse, Meta's AI app, works this way: see [Using it from Muse](muse.md).

**Does it send my questions anywhere?**
The server only talks to the Church and BYU websites (to download talks), GitHub (for the ready-made library) and, once, Hugging Face (to download the meaning model). Meaning search runs on your own computer. Your questions go to your AI app the same way they always do.

**How much space does it take?**
The library is about 530 MB, and the meaning model is 64 MB more. The ready-made download is about 201 MB, because it's compressed.

**Something looks wrong. What do I do?**
Run `uv run test_prophets.py`. It checks the whole setup, including re-reading every saved page. Then look at `prophets-update.log`.
