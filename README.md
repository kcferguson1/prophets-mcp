<div align="center">

**Prophets MCP**

# Ask about the gospel. Get the real words.

Prophets MCP gives your AI app a library of prophets, apostles and scripture,<br>
with a link so you can check every quote.

**[Get started](#get-started)** · [What you can ask](#what-you-can-ask) · [What's in the library](#whats-in-the-library) · [Good to know](#good-to-know)

[![Talks](https://img.shields.io/badge/talks%20%26%20articles-6%2C560-3d6e58.svg)](docs/whats-inside.md)
[![Speakers](https://img.shields.io/badge/speakers-237-47587d.svg)](docs/whats-inside.md#whos-included)
[![Self-check](https://github.com/kcferguson1/prophets-mcp/actions/workflows/test.yml/badge.svg)](https://github.com/kcferguson1/prophets-mcp/actions/workflows/test.yml)

*An unofficial, free study tool. Not made or endorsed by The Church of Jesus Christ of Latter-day Saints or BYU.*

</div>

## See it work

<img src="docs/images/demo.gif" width="100%" alt="Someone asks: Are our ancestors aware of us, and do they help us? The app searches the library, then answers with a full quote from James E. Faust and a link to his talk.">

That's part of a real answer, replayed. Here it is as text, with a working link:

Yes. Latter-day Saint leaders have taught that the righteous dead are near and aware of us, and that God can send them to help us. How often this happens, and how much any particular ancestor sees, hasn't been spelled out. …

President Faust also offered this hope to parents of children who have strayed, framing it as his belief:

> Perhaps in this life we are not given to fully understand how enduring the sealing cords of righteous parents are to their children. It may very well be that there are more helpful sources at work than we know. I believe there is a strong familial pull as the influence of beloved ancestors continues with us from the other side of the veil.
>
> — **James E. Faust (died 2007)**, *Dear Are the Sheep That Have Wandered*, General Conference, April 2003 · [Source](https://www.churchofjesuschrist.org/study/general-conference/2003/04/dear-are-the-sheep-that-have-wandered?lang=eng&id=p15#p15)

## Why use it

AI apps often answer gospel questions from memory. Memory can mix up the words, or who said them. This gives your app a library to check first.

- **Real words.** Quotes come from the talks and scriptures themselves, not from the AI's memory.
- **A link for every quote.** One click takes you to the talk or verse, so you can read what comes before and after.
- **It finds ideas, not just words.** Ask about *prayers that seem unanswered*, and it finds talks that say it another way.
- **It stays current.** New talks and articles arrive on their own every week.

## What you can ask

Ask the way you'd ask a friend.

**To study**
- *"What does Moroni 10:4-5 say, and which talks cite it?"*
- *"How have prophets explained grace over the years?"*

**To teach**
- *"What's this week's Come, Follow Me lesson about?"*
- *"Give me a story I can use to teach youth about prayer."*

**To prepare a talk**
- *"Find three talks on hope, with quotes I can use."*
- *"What has Sister Camille N. Johnson taught about finding relief in Jesus Christ?"*

**For life's questions**
- *"Are our ancestors aware of us, and do they help us?"*
- *"What have Church leaders said to someone whose prayers seem unanswered?"*

## Get started

You need a Mac and an AI app: Claude, Cursor or Codex. You'll paste a few lines into **Terminal**, an app that's already on your Mac.

**1. Install uv**, a free tool that runs this project:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then close Terminal and open it again.

**2. Get Prophets MCP:**

```bash
git clone https://github.com/kcferguson1/prophets-mcp.git
cd prophets-mcp
uv sync
```

If your Mac offers to install developer tools, say yes, then run these lines again.

**3. Start your library** with President Oaks's talks. This takes about 3 minutes, or a little longer the first time:

```bash
uv run fetch.py dallin-h-oaks
```

**4. Connect your app.** Pick yours:

<details>
<summary><b>Claude Desktop</b> or <b>Cursor</b></summary>

<br>

Run this. It prints the settings with your own folders already filled in:

```bash
printf '{\n  "mcpServers": {\n    "prophets": {\n      "command": "%s",\n      "args": ["run", "--directory", "%s", "server.py"]\n    }\n  }\n}\n' "$(command -v uv)" "$PWD"
```

Paste what it prints into your app's settings file:

- **Claude Desktop:** open Settings → Developer → Edit Config. That shows you the file `claude_desktop_config.json`. Open it with TextEdit.
- **Cursor:** open the file `~/.cursor/mcp.json`.

If the file already lists other servers, add only the `"prophets"` part beside them. Then quit the app and open it again.

</details>

<details>
<summary><b>Claude Code</b></summary>

<br>

```bash
claude mcp add --scope user prophets -- uv run --directory "$PWD" server.py
```

</details>

<details>
<summary><b>Codex</b></summary>

<br>

```bash
codex mcp add prophets -- uv run --directory "$PWD" server.py
```

</details>

**5. Open your app and ask your first question:**

> *What has President Oaks taught about the love of God?*

The rest of the library now builds itself from the Church's website and BYU Speeches, scriptures first. That takes a few hours, and you can keep asking while it fills. If your Mac shuts down partway, open your AI app again and it picks up where it stopped.

<a id="setting-up-on-another-computer"></a>

<details>
<summary><b>Were you given access to the ready-made copy?</b> Skip the wait.</summary>

<br>

Do this after step 2, **instead of** step 3. It never replaces a library that's already there. Then go on to step 4.

1. Accept the invitation GitHub emailed you. It lasts 7 days. (No invitation yet? [Ask for access](https://github.com/kcferguson1/prophets-mcp/issues/new?template=access-request.yml). The copy is for your own personal, noncommercial study.)
2. Install the [GitHub CLI](https://cli.github.com), then sign in with `gh auth login`.
3. Run `uv run fetch.py --restore`. It downloads about 201 MB and checks the copy before using it.

</details>

## What's in the library

| | |
|---|---|
| **General Conference** | 2,461 talks, 1971 to today |
| **Scriptures** | All 42,033 verses of the standard works, with the Church's footnotes |
| **Church magazines** | 1,108 articles |
| **Teachings of Presidents of the Church** | Joseph Smith through Russell M. Nelson |
| **BYU speeches and Church broadcasts** | 457 devotionals, forums and more |
| **Study helps** | Come, Follow Me, *Saints*, the General Handbook, *Preach My Gospel*, Gospel Topics essays, the Bible Dictionary and more |

Before April 2021, conference talks are mostly from the First Presidency and the Twelve. From then on, every speaker is included. [See all the counts and every speaker →](docs/whats-inside.md)

## Good to know

**What's an MCP server?**
MCP is a standard way to give an AI app a new tool, a bit like adding an app to a phone.

**Is this from the Church?**
No. The words belong to the Church and BYU, whose terms allow personal, noncommercial use.

**Can it get a quote wrong?**
The library hands over the exact words. Your AI app then writes the answer, and it can still shorten a quote or miss the point. That's why every quote should come with a link. Read the source before you teach from it.

**Is it private?**
The library stays on your computer. Your questions, and the passages it finds, go only to the AI app you already use.

**Does it cost anything?**
No. Your AI app may have its own plan or limits.

**How much space does it take?**
About 600 MB once it's all there.

## Learn more

- [What's inside](docs/whats-inside.md): every source, speaker and count
- [Using the library](docs/using-it.md): search tips, updates and more questions answered
- [Use it on your phone with Muse](docs/muse.md)
- [For developers](docs/developers.md): how it works, commands and tests

If it helps your study, share it with someone who's preparing a lesson or a talk. A ⭐ helps others find it too.

<sub>The code is [MIT licensed](LICENSE). Talks are © Intellectual Reserve, Inc. and Brigham Young University, for personal, noncommercial use, and are never stored in this repo. Get permission before hosting them publicly.</sub>
