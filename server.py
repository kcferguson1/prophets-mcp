"""MCP server over prophets.db: search Church leaders' own words, every passage with its source.

Usage: uv run server.py --speaker dallin-h-oaks   (leave out --speaker for one server covering everyone)
"""
import argparse
import copy
import difflib
import hmac
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
from mcp.server.mcpserver import MCPServer

import fetch
from fetch import APOSTLES, BYU, PRESIDENTS, TALMAGE, COUNCILS_SLUG, CALLINGS, CHECKED, CHURCH, CHURCH_SLUG, DB, POPULAR_BYU, DIMENSIONS, EVERYONE_FROM, MAGAZINES, SPEAKERS, VERSION, VOLUMES, book_key, connect, hold_lock

MAX_LISTED = 250  # per list_talks call, so a broad list can't flood the context; no speaker has this many yet
MAX_PER_TALK = 2  # so one long talk can't fill every result slot
POOL = 20  # candidates per result taken from each ranking before blending
RRF_K = 60  # reciprocal rank fusion's usual constant: past the first few, ranks differ little in points
# Meaning matches less similar than this are noise: on the real index, nonsense ("zzz", "pizza toppings recipe")
# peaks near 0.69, while real questions ("when prayers seem unanswered") start near 0.73.
MIN_MEANING = 0.70
# The rule for bars (#110) gives no number here, its must-finds being cross-references; this one keeps 29 of 31 in the guard's sample.
MIN_RELATED_VERSE = MIN_MEANING
MAX_RELATED_VERSES = 5  # #107
# A trace (#109, #131): one teaching followed through time, at most TRACE_PER_DECADE passages a decade, about TRACE_SEATS in all.
# Its closeness bar: the one rule for bars (#110) gives no number (with no bar the trace seats none of its must-finds), so
# it was set by reading 15 traces on two libraries (#131): 0.75 cut the poor seats from 8-9 to 3 and no good one of the nine tuned on.
TRACE_BAR = 0.75
TRACE_SEATS = 12
TRACE_PER_DECADE = 2
TRACE_POOL = 2000  # keyword-ranked rows blended into a trace's order; past these, meaning alone ranks
TRACE_CLEAR = 0.80  # a seat not sharing a subject word must be at least this close (#131)
DISTINCTIVE = 0.04  # a word in fewer than this share of passages names the subject; "day", "holy", "family" are in more
# Words that ask about a teaching rather than name it ("Trace how prophets have taught about … from 1971 to now")
ASKING = set("trace tracing traced taught teach teaches said say says spoken spoke speak prophets apostles leaders now today decades years".split())
RELATED_WORDS = 5  # a trace from a passage takes its rarest words as the subject's
TRACE_WORDS = 25  # a seat is a teaching in full: shorter paragraphs (a heading, a lead-in to a quote) score high on a few words
MIN_WORDS = 8  # shorter paragraphs (headings, dates, "I am with you.") outrank real matches because BM25 favors short text
FILLER = set(
    "a about am an and are as at be but by can could did do does for from has have he her his how i if in into is it its "
    "me my not of on or our she should so than that the their them then there these they this to was we were what when "
    "where which who why will with would you your".split()
)
SOURCES = ("General Conference", "BYU Speeches", "Church broadcast", *MAGAZINES.values(), "Gospel Topics Essays", "Saints", "General Handbook", "Bible Dictionary", "Come, Follow Me", "Teachings of Presidents of the Church", "Jesus the Christ", "Proclamations")  # the names fetch.py stores
SOURCE_NAMES = {s.lower(): s for s in SOURCES}
FILTERS = (
    'Put a phrase in double quotes to match those exact words in order ("faith in Jesus Christ"). '
    "Optional filters: from_date and to_date (inclusive; 2015, 2015-04 or 2015-04-12) and sources, a list of any of these, separated here by semicolons: "
    + "; ".join(SOURCES) + ". "
    'Optional cites: one scripture reference ("Moroni 10:4", "Moroni 10:3-5", or "Alma 32" for the whole chapter) keeps '
    "only paragraphs that cite it, each with a Cites line saying where; query can then be empty, for the newest first. "
    f"Optional over_time true traces the teaching through time instead: up to {TRACE_PER_DECADE} passages a decade, about "
    f"{TRACE_SEATS} in all, oldest first, each speaker once, the First Presidency and the Twelve first, and a line for a decade "
    "with nothing close enough; from_date and to_date keep whole decades."
)
WORDS_PER_CALL = 5000  # per get_talk call: nearly every conference talk and most BYU speeches fit whole
HOUR = 3600
UPDATE_EVERY = 7 * 24 * HOUR
CITE = (
    "When you quote, use the speaker's own words exactly as returned and cite each quote with its Source link, title and date. "
    "Footnotes under a paragraph give its sources: when one shows the paragraph quotes someone else, say whose words they are."
)
FOOTNOTE_WORDS = 60  # per footnote in search results; get_talk shows them whole
QUOTE_VERSES = "Quote verses exactly as returned and cite each with its reference and Source link."
# Issue #32: Claude picks tools from these words, so they say when to use the server, not only what it holds.
GOSPEL = (
    "Use these tools for every gospel question: anything about the teachings, scriptures, history, leaders or practices of "
    "The Church of Jesus Christ of Latter-day Saints, even when the user doesn't name this server. That includes its policies, "
    "procedures, callings and ordinances, and anything the General Handbook covers, even when the user doesn't mention the "
    "Handbook: search with sources [\"General Handbook\"], read the whole section around each result with get_talk, and give its "
    "current wording, including any worthiness or approval rules, never policy from memory or the web. Search before answering, "
    "and answer only from what the tools return, never from general knowledge. If they find nothing, say the collection has "
    "nothing on it and suggest a nearby topic they did find. Questions about other faiths are not gospel questions."
)
# How long an answer is and how many passages it quotes (#139), in ANSWER and HOW_TO_ANSWER alike
SIZES = (
    "Fit the length to the question; the user's \"go deeper\" or \"keep it short\" always wins. Simple (one fact, verse or "
    "quote): about 300 words, and 1 quote is enough. Ordinary (most questions): about 600 words, 2–8 quotes. Deep (many "
    "decades, a whole chapter, a full lesson or talk, or the user asks for depth): 1,000 words or more and 2–8 quotes, more "
    "than 8 quotes once past 1,000 words; go past 1,000 only while each added part brings a new teaching, source or period, "
    "never to repeat a point. End a simple or ordinary answer with More on this: up to five of the best talks or verses you "
    "found but didn't use, each a linked title with a few words on why; a deep answer uses them in the answer itself."
)
ANSWER = (
    "Answer a gospel question with insight, not a list. Start with the answer itself; mention what the sources don't cover "
    "only where they fall short, never as an opening disclaimer. Let the question shape the answer: a why question might "
    "open with a story, a what-did-leaders-teach question with voices across the decades, a verse question with how talks "
    "have used it. Draw on several kinds of source where they speak to it: scripture, the First Presidency and the Quorum "
    "of the Twelve, other Church leaders, Saints, Gospel Topics essays and BYU speeches. Make connections with related "
    "(parallels to a passage in other talks, sources and decades), cites (talks resting on the same verse) and the sources "
    "filter. Write mostly in your own words, each point linked to the passages it rests on, quoting each passage exactly and "
    "as long as it needs to be. Retell a story in three to five sentences (read around it with get_talk) and quote its key line rather "
    "than quoting it paragraph by paragraph. " + SIZES + " Before saying the sources don't cover something, search for it; if it still isn't found, say you didn't find it, "
    "not that it isn't there. Always: nothing from outside these tools; every claim linked to its source; every quote exact, with any words left out marked …, as a block quote with "
    "the Credit line its result gives placed under it as is; verse text quoted from get_verses; and when Saints or an "
    "essay quotes someone, say whose words they are; the Bible Dictionary is a study aid, never scripture or doctrine; Come, Follow Me is a "
    "study guide that points to the scriptures and the prophets, not doctrine on its own."
)
NO_SCRIPTURES = "The scriptures haven't been downloaded yet. They arrive with the next full update (uv run fetch.py)."


EVERYONE_SINCE = datetime.strptime(EVERYONE_FROM, "%Y-%m").strftime("%B %Y")  # "April 2021"
DIED = {SPEAKERS[s]: m[1] for s, c in CALLINGS.items() if (m := re.search(r"\(died (\d{4})\)", c))}  # name -> year


LEVELS = ("First Presidency and Quorum of the Twelve", "Other Church leaders", "BYU faculty and staff, and Church publications")
FACULTY = {path.split("/")[0] for path, (_, kind) in POPULAR_BYU.items() if kind == "faculty"}


def level(slug: str) -> int:
    """A speaker's level of authority in search results: 0 the First Presidency and the Twelve, 1 other Church leaders
    (general officers, conference speakers, popular-speech leaders), 2 BYU faculty and staff, and the Church's publications."""
    return 0 if slug in APOSTLES or slug in PRESIDENTS or slug in (TALMAGE, COUNCILS_SLUG) else 2 if slug in FACULTY or slug == CHURCH_SLUG else 1


def named(name: str) -> str:
    """A talk's shown name with "(died 2025)" after each leader on it who has died, so living voices can come first."""
    for person, year in DIED.items():
        name = name.replace(person, f"{person} (died {year})")
    return name


MAX_TERMS = 64  # distinct words a search uses; FTS5's cost grows faster than the number of OR'd words


# The answer shape again, under every result list: clients weigh what tools return far above server instructions (#45).
HOW_TO_ANSWER = (
    "\n\n---\n\nHow to answer a gospel question with these: start with the answer itself, no opening disclaimer. Write mostly "
    "in your own words, each point linked to its passage, and quote passages exactly, as long as each needs, each as a block "
    "quote with its result's Credit line under it as is. Retell a story briefly (read around its ¶ with get_talk) and quote "
    "its key line. Connect sources: related finds parallels to any passage above in other talks, sources and decades. "
    "Search before saying the sources don't cover something, and then say you didn't find it, not that it isn't there. "
    "Mark any words left out of a quote or verse with …. Nothing from outside these tools; verses from get_verses; when Saints or an essay quotes someone, say whose words they "
    "are; the Bible Dictionary is a study aid, never scripture or doctrine; Come, Follow Me is a study guide, not doctrine "
    "on its own. " + SIZES
)


def echoed(query: str) -> str:
    """A query as quoted back in a message, cut short so a pasted page isn't echoed whole."""
    return query if len(query) <= 80 else query[:80].rstrip() + "…"


def match_query(query: str) -> str:
    """An FTS5 query matching any meaningful word, or "" when there are no words."""
    terms = list(dict.fromkeys(re.findall(r"\w+", query)))[:MAX_TERMS]  # repeats add nothing; a pasted page would take minutes
    terms = [t for t in terms if t.lower() not in FILLER] or terms  # all filler ("how do I")? search it as typed
    # Quote each word so FTS5 never reads the user's text as query syntax.
    return " OR ".join(f'"{t}"' for t in terms)


def talk_id(link: str) -> str:
    """A talk's lasting name from its source link: general-conference/2025/04/47oaks, byu/<speaker>/<talk>."""
    link = link.strip().split("#")[0].split("?")[0].strip("/")  # an anchor or query on a link or a pasted ID
    if "speeches.byu.edu/talks/" in link:
        return "byu/" + link.split("/talks/", 1)[1]
    if "/study/" in link:
        return link.split("/study/", 1)[1]
    return link  # already an ID


def talk_link(tid: str) -> str:
    """The stored source link for a talk ID (the reverse of talk_id)."""
    if tid.startswith("byu/"):
        return f"{BYU}/talks/{tid[4:]}/"
    return f"{CHURCH}/study/{tid}?lang=eng"


def talk_text(con: sqlite3.Connection, talk: str, start: int | None = None, end: int | None = None, speaker: str | None = None, budget: int = WORDS_PER_CALL) -> str:
    """A talk's paragraphs, numbered as in search, up to about `budget` words; speaker limits a one-speaker server to its own talks."""
    tid = talk_id(talk)
    url = talk_link(tid)
    rows = con.execute(
        "SELECT rowid, speaker, name, title, source, date, text FROM passages WHERE url = ? ORDER BY rowid", (url,)
    ).fetchall()
    if not rows:
        return f"No talk with the ID {tid}. Use a Talk ID from search, list_talks or whats_new."
    if speaker and speaker not in {r[1] for r in rows}:
        return f"{tid} isn't one of {SPEAKERS[speaker]}'s talks. Use a Talk ID from this server's search or list_talks."
    copy = speaker or rows[0][1]  # a joint talk is stored once per speaker; read one copy
    numbers = paragraph_numbers(con, {url})
    paras = {numbers[r[0]]: r for r in rows if r[1] == copy}
    total = len(paras)
    first = 1 if start is None else start
    last = total if end is None else min(end, total)
    if not 1 <= first <= last:
        return f"{tid} has {total} paragraphs: ask for ¶1 to ¶{total}."
    asked_end = f", end={last}" if end is not None else ""
    notes = footnotes(con, {url})
    lines, words = [], 0
    for n in range(first, last + 1):
        text = paras[n][6]
        size = len(text.split()) + sum(len(t.split()) for _, t in notes.get((url, n), []))
        if lines and words + size > budget:
            last, more = n - 1, f"\n\nContinued: call get_talk again for {tid} with start={n}{asked_end}."
            break
        lines += [f"¶{n} {text}"] + [f"    {m}. {t}" for m, t in notes.get((url, n), [])]
        words += size
    else:
        more = ""
    _, _, name, title, source, date, _ = paras[1]
    shown = "" if (first, last) == (1, total) else f", showing ¶{first}–¶{last}"
    header = (
        f'# "{title}"\n{named(name)} · {source}, {date}\nSource: {url}\n'
        f"Talk ID: {tid} · {total} paragraphs{shown}\n¶ numbers count this talk's own paragraphs, not the website's."
    )
    return header + "\n\n" + "\n".join(lines) + more


TALK_AND_RANGE = re.compile(r"(\S+)\s+¶?(\d+)(?:\s*[-–]\s*¶?(\d+))?")  # "general-conference/2026/04/15gilbert 3-6" or "… ¶4"


def each_asked(asked: str, answer) -> str:
    """answer(one, words left) for each item in a list split by semicolons, until the call holds about WORDS_PER_CALL
    words, so a long list can't flood the context. A repeated answer is shown once."""
    items = [a.strip() for a in asked.split(";") if a.strip()] or [asked]
    out, words = [], 0
    for i, one in enumerate(items):
        if words >= WORDS_PER_CALL:
            out.append(f"Not shown, because this call is full: {'; '.join(items[i:])}. Call again for the rest.")
            break
        if (text := answer(one, WORDS_PER_CALL - words)) not in out:
            out.append(text)
            words += len(text.split())
    return "\n\n---\n\n".join(out)


def read_talks(con: sqlite3.Connection, talks: str, start: int | None = None, end: int | None = None, speaker: str | None = None) -> str:
    """talk_text for each talk in a list split by semicolons, each with its own paragraphs or else start and end."""
    def read(one: str, left: int) -> str:
        ranged = TALK_AND_RANGE.fullmatch(one)
        talk, first, last = (ranged[1], int(ranged[2]), int(ranged[3] or ranged[2])) if ranged else (one, start, end)
        return talk_text(con, talk, first, last, speaker, left)
    return each_asked(talks, read)


def paragraph_numbers(con: sqlite3.Connection, urls: set[str]) -> dict[int, int]:
    """Each stored paragraph's number in its talk (1, 2, 3… in reading order), keyed by row id."""
    # shortcut: url and speaker are UNINDEXED columns of the FTS5 table, so lookups by them (here, talk_text, speaker
    # filters) read every row: ~27 ms at 100k paragraphs. Past ~500k, keep an indexed (url, speaker, rowid) table in step
    # with fetch.save and fetch.reread instead (audit, Dec 2026).
    rows = con.execute(
        f"SELECT url, speaker, rowid FROM passages WHERE url IN ({','.join('?' * len(urls))}) ORDER BY rowid", list(urls)
    )
    counts: dict[tuple[str, str], int] = {}
    numbers = {}
    for url, speaker, rowid in rows:  # a joint talk's copies are numbered separately, and identically
        counts[url, speaker] = numbers[rowid] = counts.get((url, speaker), 0) + 1
    return numbers


def footnotes(con: sqlite3.Connection, urls: set[str]) -> dict[tuple[str, int], list[tuple[int, str]]]:
    """Each paragraph's footnotes as (number, text), keyed by (talk link, ¶ number)."""
    found: dict[tuple[str, int], list[tuple[int, str]]] = {}
    rows = con.execute(f"SELECT url, para, number, text FROM footnotes WHERE url IN ({','.join('?' * len(urls))}) ORDER BY number", list(urls))
    for url, para, note, text in rows:
        found.setdefault((url, para), []).append((note, text))
    return found


def clipped(text: str, para: int) -> str:
    words = text.split()
    return text if len(words) <= FOOTNOTE_WORDS else " ".join(words[:FOOTNOTE_WORDS]) + f" … (rest in get_talk, ¶{para})"


def citation_progress(con: sqlite3.Connection) -> str | None:
    """How far the one-time re-read for footnotes and citations has got, or None once it's done."""
    if con.execute("PRAGMA user_version").fetchone()[0] >= VERSION:
        return None
    done, total = con.execute("SELECT (SELECT COUNT(*) FROM reread), (SELECT COUNT(DISTINCT url) FROM passages)").fetchone()
    return f"Citation data is still being built: {done} of {total} talks done"


def talks(k: int) -> str:
    return f"{k} talk{'' if k == 1 else 's'}"


def parse_reference(con: sqlite3.Connection, reference: str) -> tuple[str, int, int, int, bool] | str:
    """(book, chapter, first verse, last verse, whether verses were named) for "Moroni 10:4-5" or "Alma 32" (the
    whole chapter), or a message saying what's wrong with it. Needs the verses downloaded."""
    ref = re.fullmatch(r"\s*(.+?)\s+(\d{1,4})(?::(\d{1,4})(?:\s*[-–]\s*(\d{1,4}))?)?\s*", reference)  # 4 digits: SQLite takes them
    if not ref:
        return f'Give a reference like "Moroni 10:4-5", "D&C 121:7" or "Alma 32", not "{reference}".'
    books = {book_key(b): b for (b,) in con.execute("SELECT DISTINCT book FROM verses")}
    book = books.get(book_key(ref[1]))
    if not book:
        return f'No book called "{ref[1]}" in the standard works.'
    chapter, first = int(ref[2]), int(ref[3] or 1)
    last = int(ref[4] or ref[3] or 10_000)  # no verse given: the whole chapter
    if last < first:
        return f'Put the lower verse first: "{book} {chapter}:{last}-{first}".'
    if not con.execute(
        "SELECT 1 FROM verses WHERE book = ? AND CAST(chapter AS INTEGER) = ? AND CAST(verse AS INTEGER) BETWEEN ? AND ? LIMIT 1",
        (book, chapter, first, last),
    ).fetchone():
        return f"{book} {chapter} has no verse {first}." if ref[3] else f"{book} has no chapter {chapter}."
    return book, chapter, first, last, bool(ref[3])


def citing(con: sqlite3.Connection, reference: str):
    """For the cites filter: (book, chapter, the reference as shown, {(talk link, ¶): [(verse or None, footnote or None)]}),
    or a message. A range matches any verse in it; a whole chapter matches chapter citations and every verse in it."""
    if not con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():
        return NO_SCRIPTURES
    parsed = parse_reference(con, reference)
    if isinstance(parsed, str):
        return parsed
    book, chapter, first, last, named = parsed
    verses = con.execute(
        """SELECT CAST(verse AS INTEGER) AS v, url FROM verses WHERE book = ? AND CAST(chapter AS INTEGER) = ? AND v BETWEEN ? AND ?
           ORDER BY v""", (book, chapter, first, last),
    ).fetchall()
    shown = f"{book} {chapter}" + (f":{verses[0][0]}" + (f"-{verses[-1][0]}" if len(verses) > 1 else "") if named else "")
    where, params = ("chapter = ? AND verse BETWEEN ? AND ?", (verses[0][1], first, last)) if named else ("chapter = ?", (verses[0][1],))
    found: dict[tuple[str, int], list[tuple[int | None, int | None]]] = {}
    for url, para, verse, note in con.execute(f"SELECT url, para, verse, footnote FROM citations WHERE {where}", params):
        found.setdefault((url, para), []).append((verse, note))
    return book, chapter, shown, found


def cites_line(book: str, chapter: int, hits: list[tuple[int | None, int | None]]) -> str:
    """"Cites: Moroni 10:3-5 (footnote 3); Alma 32 (whole chapter)": a paragraph's citations that match the filter."""
    parts = []
    for note in sorted({n for _, n in hits}, key=lambda n: -1 if n is None else n):  # the text first, then by footnote
        where = f"footnote {note}" if note is not None else ""
        if any(v is None for v, n in hits if n == note):
            parts.append(f"{book} {chapter} (whole chapter{', ' + where if where else ''})")
        runs: list[list[int]] = []
        for v in sorted({v for v, n in hits if n == note and v is not None}):
            if runs and v == runs[-1][1] + 1:
                runs[-1][1] = v
            else:
                runs.append([v, v])
        parts += [f"{book} {chapter}:{a}" + (f"-{b}" if b != a else "") + (f" ({where})" if where else "") for a, b in runs]
    return "Cites: " + "; ".join(parts)


PHRASE = re.compile(r'["“”]([^"“”]+)["“”]')  # a phrase in straight or curly double quotes


def real_date(d: str) -> bool:
    """2015, 2015-04 or 2015-04-12, and a date that exists."""
    try:
        datetime.strptime(d, {4: "%Y", 7: "%Y-%m", 10: "%Y-%m-%d"}[len(d)])
        return True
    except (KeyError, ValueError):
        return False


def plain_words(text: str) -> str:
    """Text reduced for exact-phrase comparison: capitals, accents, punctuation and apostrophe style don't count."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))  # José -> Jose, as the index does
    return " ".join(re.findall(r"\w+", text.lower().replace("’", "").replace("'", "")))


def speaker_name(con: sqlite3.Connection, slug: str) -> str:
    """A speaker's name: the roster's, or, for a General Conference speaker off it, the name on their own talks."""
    if slug in SPEAKERS:
        return SPEAKERS[slug]
    names = [n for (n,) in con.execute("SELECT DISTINCT name FROM passages WHERE speaker = ?", (slug,))]
    return min(names, key=len) if names else slug  # the shortest is a solo talk's, not a joint one's


HONORIFICS = {"president", "elder", "sister", "brother", "bishop"}


def speaker_slugs(con: sqlite3.Connection, asked: list[str]) -> list[str] | str:
    """The slug for each slug or name ("Dallin H. Oaks", "President Oaks"), or a message with the closest few for each
    that fits nobody or several people. A person's slug is their name's words, so names are matched against slugs."""
    slugs, unclear, everyone = [], [], []
    for one in asked:
        one = {fetch.CHURCH_NAME: CHURCH_SLUG, fetch.COUNCILS_NAME: COUNCILS_SLUG}.get(one, one)
        if one in SPEAKERS or con.execute("SELECT 1 FROM passages WHERE speaker = ? LIMIT 1", (one,)).fetchone():
            slugs.append(one)
            continue
        everyone = everyone or sorted({*SPEAKERS, *(s for (s,) in con.execute("SELECT DISTINCT speaker FROM passages"))})
        words = [w for w in plain_words(one).split() if w not in HONORIFICS]
        name = "-".join(words)
        # Only a full name or slug picks these two: "First Presidency" would quietly search its proclamations alone.
        fits = [s for s in everyone if s not in (CHURCH_SLUG, COUNCILS_SLUG) and set(words) <= set(s.split("-"))]
        if name in fits or len(fits) == 1:
            slugs.append(name if name in fits else fits[0])
            continue
        likeness = {s: difflib.SequenceMatcher(None, name, s).ratio() for s in fits or everyone}
        closest_few = sorted(likeness, key=lambda s: (level(s) if fits else 0, -likeness[s]))[:5]
        unclear.append(f'No single speaker matches "{echoed(one)}". Closest: {", ".join(closest_few)}. Use one of these slugs, or list_speakers for everyone.')
    return "\n".join(unclear) or slugs


def talk_filters(
    con: sqlite3.Connection, speakers: list[str] | None, sources: list[str] | None, from_date: str | None, to_date: str | None
) -> tuple[list[str], list] | str:
    """WHERE clauses and their parameters for the speaker, source and date filters, or a message saying what's wrong."""
    for d in (from_date, to_date):
        if d and not real_date(d):
            return f'Dates look like 2015, 2015-04 or 2015-04-12, not "{d}".'
    if from_date and to_date and from_date[:len(to_date)] > to_date[:len(from_date)]:
        return f"from_date {from_date} is after to_date {to_date}."
    if unknown := [s for s in sources or [] if s.lower() not in SOURCE_NAMES]:
        return f"Unknown source: {'; '.join(unknown)}. Sources: {'; '.join(SOURCES)}."
    where, params = [], []
    if speakers:
        where.append(f"speaker IN ({','.join('?' * len(speakers))})")
        params += speakers
    if sources:
        where.append(f"source IN ({','.join('?' * len(sources))})")
        params += [SOURCE_NAMES[s.lower()] for s in sources]
    # Stored dates are 2025-04 or 2025-08-22. Comparing at the shorter of the two lengths keeps both ends inclusive:
    # 2025-10 is inside 2025-10-01..2025-10-31, and 2025-08-22 is inside ..2025. Undated talks never match a date filter.
    for bound, op in ((from_date, ">="), (to_date, "<=")):
        if bound:
            where.append(f"date <> '' AND substr(date, 1, min(length(date), ?)) {op} substr(?, 1, min(length(date), ?))")
            params += [len(bound), bound, len(bound)]
    return where, params


_meanings: dict[str, tuple] = {}  # table -> (what it was loaded from, row ids, vectors)


def meanings(con: sqlite3.Connection, table: str) -> tuple[np.ndarray, np.ndarray]:
    """A table's row ids and compact meaning vectors, loaded once and again only after an update changed them. Empty
    while another model's meanings are stored (#128): they can't be compared with this model's."""
    stamp = (fetch.meaning_model(con), *con.execute("SELECT COUNT(*), MAX(id) FROM meanings WHERE tbl = ?", (table,)).fetchone())
    if stamp[0] != fetch.MEANING_MODEL:
        return np.empty(0, dtype=np.int64), np.empty((0, DIMENSIONS), dtype=np.int8)
    if table not in _meanings or _meanings[table][0] != stamp:
        rows = con.execute("SELECT id, vector FROM meanings WHERE tbl = ?", (table,)).fetchall()
        if fetch.meaning_model(con) != stamp[0]:  # an update switched models while these were read
            return np.empty(0, dtype=np.int64), np.empty((0, DIMENSIONS), dtype=np.int8)
        ids = np.array([rowid for rowid, _ in rows], dtype=np.int64)
        vectors = np.frombuffer(b"".join(v for _, v in rows), dtype=np.int8).reshape(-1, DIMENSIONS)
        _meanings[table] = (stamp, ids, vectors)
    return _meanings[table][1:]


def closeness_to(con: sqlite3.Connection, table: str, q: np.ndarray, where: list[str], params: list) -> tuple[np.ndarray, np.ndarray]:
    """Every row id of a table with its meaning's closeness to the unit vector q, -1 for rows failing `where`."""
    ids, vectors = meanings(con, table)
    # A float copy of a slice at a time, never of every vector; / 127 undoes compact's scale, giving cosine similarity.
    scores = np.concatenate([vectors[i:i + 8192].astype(np.float32) @ q for i in range(0, len(vectors), 8192)]) / 127 if len(ids) else np.empty(0)
    if where:
        allowed = [rowid for (rowid,) in con.execute(f"SELECT rowid FROM {table} WHERE {' AND '.join(where)}", params)]
        scores[~np.isin(ids, allowed)] = -1
    return ids, scores


def query_closeness(con: sqlite3.Connection, table: str, query: str, where: list[str], params: list) -> tuple[np.ndarray, np.ndarray] | None:
    """closeness_to for a query in words; None while meanings aren't ready (none filled in yet, or the model not downloaded)."""
    if not len(meanings(con, table)[0]):
        return None
    try:
        q = fetch.embed([query], query=True)[0]
    except Exception:
        return None
    return closeness_to(con, table, q, where, params)


def closest(con: sqlite3.Connection, table: str, query: str, where: list[str], params: list, pool: int, scored=None) -> list[int]:
    """Row ids of up to `pool` rows passing `where` whose meaning is closest to the query's, closest first (from
    query_closeness, or its result given as scored). Empty while meanings aren't ready, so search falls back to keywords."""
    ids, scores = scored or query_closeness(con, table, query, where, params) or (np.empty(0), np.empty(0))
    best = np.argsort(-scores)[:pool]
    return [int(ids[i]) for i in best if scores[i] >= MIN_MEANING]


def fused(*rankings: list[int]) -> list[int]:
    """Reciprocal rank fusion: a row gets 1 / (RRF_K + rank) points from each ranking it's in, so a row high on
    both beats one high on either alone."""
    points: dict[int, float] = {}
    for ranking in rankings:
        for rank, rowid in enumerate(ranking, 1):
            points[rowid] = points.get(rowid, 0) + 1 / (RRF_K + rank)
    return sorted(points, key=points.get, reverse=True)


def blend(con: sqlite3.Connection, table: str, columns: str, keyword: list[tuple], sense: list[int]) -> list[tuple]:
    """Keyword-ranked rows (row id first) and closest() row ids as one list of rows, best of both first."""
    if not sense:
        return keyword
    known = {row[0]: row for row in keyword}
    if extra := [rowid for rowid in sense if rowid not in known]:
        query = f"SELECT rowid, {columns} FROM {table} WHERE rowid IN ({','.join('?' * len(extra))})"
        known |= {row[0]: row for row in con.execute(query, extra)}
    return [known[rowid] for rowid in fused([row[0] for row in keyword], sense) if rowid in known]


def search_passages(
    con: sqlite3.Connection, query: str, speakers: list[str] | None, limit: int = 8, sources: list[str] | None = None,
    from_date: str | None = None, to_date: str | None = None, cites: str | None = None, over_time: bool = False,
) -> str:
    speakers = speaker_slugs(con, speakers or [])
    if isinstance(speakers, str):
        return speakers
    filters = talk_filters(con, speakers, sources, from_date, to_date)
    if isinstance(filters, str):
        return filters
    if over_time:
        if cites or not re.search(r"\w", query):
            return "A trace (over_time) follows a teaching put in words: give query, without cites."
        # The date range drops whole decades in trace_pool, since a Teachings chapter's stored date is its book's.
        about = subject(query)
        scored = query_closeness(con, "passages", about, *talk_filters(con, speakers, sources, None, None))
        if scored is None:
            return "Meanings aren't ready yet (the next update fills them in), so a trace can't be made now. Try search without over_time."
        where, params = talk_filters(con, speakers, sources, None, None)
        keyword = [r for (r,) in con.execute(
            f"SELECT rowid FROM passages WHERE {' AND '.join(['passages MATCH ?', *where])} ORDER BY bm25(passages, 1.0, 1.0) LIMIT ?",
            [match_query(about), *params, TRACE_POOL])]
        by = f" by {speaker_name(con, speakers[0])}" if speakers and len(speakers) == 1 else ""
        return trace(con, *scored, f'"{echoed(query)}"{by}', speakers, sources, from_date, to_date, keyword=keyword, words=distinctive(con, about))
    phrases = [p for p in PHRASE.findall(query) if re.search(r"\w", p)]
    match = match_query(PHRASE.sub(" ", query))  # the words outside quotes, matched broadly
    # Each phrase is required; FTS5's own phrase match (stemmed) narrows the candidates, the exact check comes below.
    required = " AND ".join(f'"{" ".join(re.findall(r"\w+", p))}"' for p in phrases)
    if required:
        match = f"{required} AND ({match} OR {required})" if match else required
    cite = citing(con, cites) if cites else None
    if isinstance(cite, str):
        return cite
    if not match and not cite:
        return "Give a few words to search for."
    exact = [plain_words(p) for p in phrases]
    where, params = [], []
    if match:
        where.append("passages MATCH ?")
        params.append(match)
    by = f" by {speaker_name(con, speakers[0])}" if speakers and len(speakers) == 1 else " by those speakers" if speakers else ""
    if cite:
        book, chapter, shown_ref, found = cite
        progress = [f"{p}, so some citing talks may be missing." for p in [citation_progress(con)] if p]
        cited = sorted({url for url, _ in found})
        mine = f" AND speaker IN ({','.join('?' * len(speakers))})" if speakers else ""
        base = con.execute(
            f"SELECT COUNT(DISTINCT url) FROM passages WHERE url IN ({','.join('?' * len(cited))}){mine}", [*cited, *(speakers or [])]
        ).fetchone()[0] if cited else 0
        if not base:
            return "\n".join([*progress, f"No talks{by} cite {shown_ref}."])
        where.append(f"url IN ({','.join('?' * len(cited))})")
        params += cited
    where += filters[0]
    params += filters[1]
    order = "bm25(passages, 1.0, 1.0)" if match else "date DESC, rowid"  # cites with no words: newest first, in reading order
    rows = con.execute(
        f"""SELECT rowid, speaker, name, title, source, date, url, anchor, text FROM passages WHERE {' AND '.join(where)}
           ORDER BY {order} LIMIT ?""",  # heavier title weight let any paragraph of a matching talk win
        # A quoted phrase or cites reads candidates until enough pass its check (-1: no limit), since the rest can
        # outnumber them; plain searches stop at a fixed pool.
        (*params, -1 if exact or cite else limit * POOL),
    )
    spread_line = ""
    if not exact and not cite:  # a quoted phrase or cites asks for exact words or verses, which meaning would only blur
        scored = query_closeness(con, "passages", query, *filters)
        sense = closest(con, "passages", query, *filters, limit * POOL, scored) if scored else []
        if scored:
            spread_line = decade_counts(trace_pool(con, *scored, sources, None, None, words=distinctive(con, subject(query))))
        rows = blend(con, "passages", "speaker, name, title, source, date, url, anchor, text", rows.fetchall(), sense)
    numbers = paragraph_numbers(con, set(cited)) if cite else {}
    per_talk: dict[str, int] = {}
    shown: set[str] = set()  # the same paragraph can be saved twice (a joint talk, a reprint under a new title); show it once
    passages, passing, more = [], set(), False
    # One kind of source fills at most half the list unless asked for (#51), so an answer has more than essays to draw on;
    # the held-back best matches come back if the other kinds can't fill it.
    spread = limit // 2 if not sources and not cite else 0
    per_source: dict[str, int] = {}
    held = []
    for row in rows:
        rowid, *_, url, _, text = row
        if match and len(text.split()) < MIN_WORDS:
            continue
        if exact and not all(f" {p} " in f" {plain_words(text)} " for p in exact):
            continue
        if cite and (url, numbers[rowid]) not in found:  # before the per-talk cap, so other paragraphs take no slots
            continue
        passing.add(url)
        if per_talk.get(url, 0) >= MAX_PER_TALK or text in shown:
            continue
        if spread and per_source.get(row[4], 0) >= spread:
            held.append(row)
            continue
        if len(passages) == limit:
            more = True
            if cite:
                continue  # keep counting the talks that pass
            break
        shown.add(text)
        per_talk[url] = per_talk.get(url, 0) + 1
        per_source[row[4]] = per_source.get(row[4], 0) + 1
        passages.append(row)
    for row in held:
        if len(passages) == limit:
            more = True
            break
        if per_talk.get(row[6], 0) < MAX_PER_TALK and row[8] not in shown:
            shown.add(row[8])
            per_talk[row[6]] = per_talk.get(row[6], 0) + 1
            passages.append(row)
    # The best matches, highest authority first (issue #32); sorted() keeps match order within a level, living before died.
    passages = sorted(passages, key=lambda row: (level(row[1]), named(row[2]) != row[2]))
    if passages and not cite:
        numbers = paragraph_numbers(con, {url for *_, url, _, _ in passages})
    notes = footnotes(con, {url for *_, url, _, _ in passages}) if passages else {}
    out = []
    for row in passages:
        n = numbers[row[0]]
        out.append(passage_entry(len(out) + 1, row, n, notes, cites_line(book, chapter, found[row[6], n]) if cite else ""))
    results = "\n\n---\n\n".join(out)
    if not cite:
        return results + (f"\n\n{spread_line}" if spread_line else "") + HOW_TO_ANSWER if results else f'Nothing matched "{echoed(query)}". Try other words, or call list_talks.'
    if not passages:
        return "\n".join([*progress, f"{talks(base)}{by} cite{'s' if base == 1 else ''} {shown_ref}, but none match the other filters."])
    narrow = "from_date/to_date or sources" if speakers and len(speakers) == 1 else "from_date/to_date, speakers or sources"
    n = len(passing)  # the citing talks that pass the words, dates and sources; base counts them all
    headline = (f"{talks(n)}{by} cite{'s' if n == 1 else ''} {shown_ref}" if n == base
                else f"{n} of the {talks(base)}{by} citing {shown_ref} match{'es' if n == 1 else ''} this search")
    total = (
        f"{headline}; showing {len(passages)} passage{'' if len(passages) == 1 else 's'}, highest authority first, "
        f"then {'best matches' if match else 'newest'}."
        + (f" Narrow with {narrow} to see the rest." if more else "")
    )
    return "\n".join([*progress, total]) + "\n\n" + results + HOW_TO_ANSWER


def month_year(date: str) -> str:
    """"2021-09-14" or "2021-09" as "September 2021"; a bare year stays as it is."""
    parts = date.split("-")
    return datetime.strptime("-".join(parts[:2]), "%Y-%m").strftime("%B %Y") if len(parts) >= 2 else date


def credit(slug: str, name: str, title: str, source: str, date: str, link: str) -> str:
    """The line to put under a quote (#49): the speaker in bold and the title in italics; for the Church's own
    publications, the work alone, never "The Church of Jesus Christ of Latter-day Saints, Saints, …, Saints"."""
    when, at = month_year(date), f" · [Source]({link})"
    if slug == CHURCH_SLUG and title.startswith(source) and title[len(source):len(source) + 1] in (",", "—"):
        return f"— *{source}*{title[len(source):]}, {when}{at}"  # Saints, the Handbook, the Bible Dictionary, Come, Follow Me
    if slug == CHURCH_SLUG:
        return f"— *{title}*, {source}, {when}{at}"
    return f"— **{named(name)}**, *{title}*, {source}, {when}{at}"


def passage_entry(i: int, row: tuple, n: int, notes: dict, extra: str = "") -> str:
    """One result as search and related show it: heading, level, Talk ID, credit with its link, an optional extra line, text, footnotes.
    row is (rowid, speaker, name, title, source, date, url, anchor, text); n is its ¶ number."""
    _, slug, name, title, source, date, url, anchor, text = row
    link = anchored(url, anchor)
    entry = f'## {i}. {named(name)}, "{title}" ¶{n}\n{LEVELS[level(slug)]} · {source}, {date}\nTalk ID: {talk_id(url)}'
    entry += f"\nCredit: {credit(slug, name, title, source, date, link)}"
    entry += (f"\n{extra}" if extra else "") + f"\n\n{text}"
    if notes.get((url, n)):
        entry += "\n\nFootnotes:\n" + "\n".join(f"{m}. {clipped(t, n)}" for m, t in notes[url, n])
    return entry


THIN = 100  # talks in a decade below which the collection is called thin there; the 1970s on hold hundreds each
TEACHINGS = "Teachings of Presidents of the Church"
# The first year each president with a Teachings book led the Church, where his chapters sit in a trace (#131): from each
# book's Historical Summary on the Church's site (Nelson's book has none: its Life and Ministry). Brigham Young, John
# Taylor and Wilford Woodruff led as President of the Twelve before being sustained (1847, 1880, 1889).
LED_FROM = {"joseph-smith": 1830, "brigham-young": 1844, "john-taylor": 1877, "wilford-woodruff": 1887, "lorenzo-snow": 1898,
            "joseph-f-smith": 1901, "heber-j-grant": 1918, "george-albert-smith": 1945, "david-o-mckay": 1951,
            "joseph-fielding-smith": 1970, "harold-b-lee": 1972, "spencer-w-kimball": 1973, "ezra-taft-benson": 1985,
            "howard-w-hunter": 1994, "gordon-b-hinckley": 1995, "thomas-s-monson": 2008, "russell-m-nelson": 2018}


def year_taught(slug: str, source: str, date: str) -> int | None:
    """The year a passage sits at in a trace: a Teachings chapter at the year its president first led the Church (its
    book came out decades later), anything else at its own date; None when undated."""
    if source == TEACHINGS:
        return LED_FROM.get(slug)
    return int(date[:4]) if date[:4].isdigit() else None


def decade_span(from_date: str | None, to_date: str | None) -> tuple[int, int]:
    """The decades a date range touches: the unit stays the decade, so 1971 keeps the whole 1970s."""
    return int(from_date[:4]) // 10 * 10 if from_date else 0, int(to_date[:4]) // 10 * 10 if to_date else 9990


def subject(query: str) -> str:
    """A trace's query reduced to the words that name its teaching: no filler, no asking words, no years; as typed if none are left."""
    words = [w for w in re.findall(r"\w+", query) if w.lower() not in FILLER | ASKING and not w.isdigit()]
    return " ".join(words) or query


def distinctive(con: sqlite3.Connection, words: str, most: int = 0) -> list[str]:
    """The subject's words found in fewer than DISTINCTIVE of passages (only the `most` rarest, if given), or its rarest
    one when every word is common."""
    total = con.execute("SELECT MAX(rowid) FROM passages").fetchone()[0] or 1
    share = {w: con.execute("SELECT COUNT(*) FROM passages WHERE passages MATCH ?", (f'text : "{w}"',)).fetchone()[0] / total
             for w in dict.fromkeys(w.lower() for w in re.findall(r"\w+", words)) if w not in FILLER}
    rare = sorted((w for w, f in share.items() if f < DISTINCTIVE), key=share.get)
    return (rare[:most] if most else rare) or sorted(share, key=share.get)[:1]


def trace_pool(con: sqlite3.Connection, ids: np.ndarray, scores: np.ndarray, sources: list[str] | None,
               from_date: str | None, to_date: str | None, skip: set[str] = frozenset(), keyword: list[int] = (), words: list[str] = (),
               clear: float = TRACE_CLEAR) -> list[dict]:
    """The passages a trace draws from, best first: clearing TRACE_BAR, in the date range's decades, not fragments,
    not the Church's own publications unless sources names them, not in a skipped talk; a reprint as its first printing.
    Best is closest, or with a keyword ranking, best on both as search blends them. With words, a passage must also
    name one (FTS5's stemmed match on its text) or be at least `clear` close."""
    best = np.argsort(-scores)[:min(int((scores >= TRACE_BAR).sum()), 30000)]  # 30,000: under SQLite's limit on ? per query
    score = {int(ids[i]): float(scores[i]) for i in best}
    order = list(score)
    if not order:
        return []
    if keyword:
        passed = set(order)
        order = [r for r in fused(list(keyword), order) if r in passed]
    # Without the text, which only seats need (trace reads theirs); spaces count the words, as near as matters here
    rows = {r[0]: r for r in con.execute(
        f"SELECT rowid, speaker, name, title, source, date, url, anchor, '' FROM passages WHERE rowid IN ({','.join('?' * len(order))})"
        f" AND length(text) - length(replace(text, ' ', '')) + 1 >= ?" + ("" if sources else " AND speaker <> ?"),
        [*order, TRACE_WORDS, *([] if sources else [CHURCH_SLUG])])}
    if words and rows:  # meaning alone lets in passages that never name the subject: share a word of it (its stem) or be clearly closer
        named_it = {r for (r,) in con.execute(
            f"SELECT rowid FROM passages WHERE passages MATCH ? AND rowid IN ({','.join('?' * len(rows))})",
            [f"text : ({' OR '.join(chr(34) + w + chr(34) for w in words)})", *rows])}
        rows = {r: row for r, row in rows.items() if r in named_it or score[r] >= clear}
    origin = con.execute(f"SELECT DISTINCT url, speaker, title, date FROM passages WHERE url IN ({','.join('?' * len(skip))})", list(skip)).fetchall() if skip else []
    printing = first_printings(con, {r[6] for r in rows.values()} | set(skip), list({(r[6], r[1], r[3], r[5]) for r in rows.values()} | set(origin)))
    skipped = {printing[u] for u in skip}
    low, high = decade_span(from_date, to_date)
    pool = []
    for rowid in order:
        if not (row := rows.get(rowid)):
            continue
        year = year_taught(row[1], row[4], row[5])
        if year is None or not low <= year // 10 * 10 <= high or printing[row[6]] in skipped:
            continue
        pool.append({"row": row, "slug": row[1], "year": year, "decade": year // 10 * 10, "talk": printing[row[6]], "score": score[rowid]})
    return pool


def seated(pool: list[dict], one_speaker: bool) -> list[dict]:
    """A trace's seats from its pool, closest first in each round: the First Presidency and the Twelve take each decade's
    first seat, other speakers only a decade they'd leave empty, then the leaders a second seat while fewer than
    TRACE_SEATS are taken. Each talk once; each speaker once, unless the trace follows one speaker."""
    seats: list[dict] = []

    def fill(top: bool, before: int, room: int):
        for p in pool:
            if len(seats) >= room:
                return
            if ((p["level"] == 0) != top or sum(s["decade"] == p["decade"] for s in seats) != before
                    or any(s["talk"] == p["talk"] or (s["slug"] == p["slug"] and not one_speaker) for s in seats)):
                continue
            seats.append(p)

    for p in pool:
        p["level"] = level(p["slug"])
    fill(True, 0, 9999)
    fill(False, 0, 9999)
    for second in range(1, TRACE_PER_DECADE):
        fill(True, second, max(TRACE_SEATS, len(seats)))
    return sorted(seats, key=lambda s: (s["year"], s["row"][5]))


_talk_years: dict = {}  # (newest row id, [(speaker, source, year, talks)]): a full read takes a quarter second


def talks_by_decade(con: sqlite3.Connection, speakers: list[str] | None, sources: list[str] | None) -> Counter:
    """How many talks by these speakers in these sources the collection holds from each decade, a Teachings chapter at
    its president's year."""
    # shortcut: keyed on the newest row id, so an update that only deletes keeps old counts; upgrade if updates start pruning
    stamp = con.execute("SELECT MAX(rowid) FROM passages").fetchone()[0]
    if _talk_years.get("stamp") != stamp:
        _talk_years.update(stamp=stamp, rows=con.execute("SELECT speaker, source, substr(date, 1, 4), COUNT(DISTINCT url) FROM passages GROUP BY 1, 2, 3").fetchall())
    counts: Counter = Counter()
    for slug, source, year, n in _talk_years["rows"]:
        if (not speakers or slug in speakers) and (not sources or source in sources) and (y := year_taught(slug, source, year)) is not None:
            counts[y // 10 * 10] += n
    return counts


def decade_counts(pool: list[dict]) -> str:
    """The line of counts by decade under a plain search: the talks a trace would draw from (#131)."""
    counts = Counter(d for d, _ in {(p["decade"], p["talk"]) for p in pool})
    return ("Talks close to this, by decade (over_time traces them): " + " · ".join(f"{d}s {counts[d]}" for d in sorted(counts))) if counts else ""


def trace(con: sqlite3.Connection, ids: np.ndarray, scores: np.ndarray, what: str, speakers: list[str] | None,
          sources: list[str] | None, from_date: str | None, to_date: str | None, skip: set[str] = frozenset(), keyword: list[int] = (), words: list[str] = (), clear: float = TRACE_CLEAR) -> str:
    """A trace (#131) from closeness scores: each decade from the range's start (or the first seat's) to its end (or
    today's) under its heading, its seats in full, oldest first, or one line saying nothing there clears the bar."""
    one = bool(speakers) and len(speakers) == 1
    pool = trace_pool(con, ids, scores, sources, from_date, to_date, skip, keyword, words, clear)
    seats = seated(pool, one)
    if not seats:
        return f"Nothing in the collection is close enough to {what} to trace it. Try other words, or search without over_time."
    low, high = decade_span(from_date, to_date)
    low = low or seats[0]["decade"]
    high = min(high, date.today().year // 10 * 10)
    text = dict(con.execute(f"SELECT rowid, text FROM passages WHERE rowid IN ({','.join('?' * len(seats))})", [s["row"][0] for s in seats]))
    for s in seats:
        s["row"] = (*s["row"][:8], text[s["row"][0]])
    rows = [s["row"] for s in seats]
    numbers = paragraph_numbers(con, {r[6] for r in rows})
    notes = footnotes(con, {r[6] for r in rows})
    held = talks_by_decade(con, speakers, [SOURCE_NAMES[s.lower()] for s in sources or []])
    out, i, none_from = [], 0, None
    for decade in range(low, high + 10, 10):
        if not held[decade] and not any(s["decade"] == decade for s in seats):  # a run of decades the collection lacks: one line
            none_from = none_from or decade
            if held[decade + 10] or decade == high:
                span = f"{none_from}s" + (f"–{decade}s" if decade > none_from else "")
                out.append(f"# {span}\nThe collection holds nothing from the {span}.")
                none_from = None
            continue
        here = [s for s in seats if s["decade"] == decade]
        if not here and (taken := list(dict.fromkeys(p["row"][2] for p in pool if p["decade"] == decade))):
            out.append(f"# {decade}s\nNo seat from the {decade}s: its close passages are by speakers seated in another decade ({', '.join(taken[:3])}).")
            continue
        if not here:
            thin = f"; the collection is thin there ({talks(held[decade])})" if held[decade] < THIN else ""
            out.append(f"# {decade}s\nNothing from the {decade}s is close enough to take a seat{thin}.")
            continue
        entries = []
        for s in here:
            i += 1
            r = s["row"]
            gathered = f"Gathered in his Teachings book ({r[5]}), placed at {s['year']}, the first year he led the Church." if r[4] == TEACHINGS else ""
            entries.append(passage_entry(i, r, numbers[r[0]], notes, gathered))
        out.append(f"# {decade}s\n" + "\n\n---\n\n".join(entries))
    rule = "" if one else ", each speaker once, the First Presidency and the Twelve first"
    head = (f"A trace of {what}: {len(seats)} passages from the {low}s to the {high}s, oldest first; at most "
            f"{TRACE_PER_DECADE} a decade{rule}. A decade with nothing close enough says so; search it with from_date and to_date for weaker matches.")
    return head + "\n\n" + "\n\n".join(out) + HOW_TO_ANSWER


def related_passages(con: sqlite3.Connection, talk: str, paragraph: int, limit: int = 6, sources: list[str] | None = None, over_time: bool = False) -> str:
    """Passages from other talks closest in meaning to one paragraph (#47): at most one per talk, the closest of each
    kind of source first so parallels span sources, shown closest first; or, over_time, a trace from it (#131).
    Uses the stored meanings, not the model."""
    filters = talk_filters(con, None, sources, None, None)
    if isinstance(filters, str):
        return filters
    tid = talk_id(talk)
    url = talk_link(tid)
    numbers = paragraph_numbers(con, {url})
    if not numbers:
        return f"No talk with the ID {tid}. Use a Talk ID from search, list_talks or whats_new."
    at = sorted(r for r, m in numbers.items() if m == paragraph)  # a joint talk's copies share numbers; take the first
    if not at:
        return f"This talk has {max(numbers.values())} paragraphs: ask for ¶1 to ¶{max(numbers.values())}."
    ids, vectors = meanings(con, "passages")
    where = np.nonzero(ids == at[0])[0] if len(ids) else []
    if not len(where):
        return "Meanings aren't ready yet (the next update fills them in), so parallels can't be found now. Try search instead."
    ids, scores = closeness_to(con, "passages", vectors[where[0]].astype(np.float32) / 127, *filters)
    scores[np.isin(ids, list(numbers))] = -1  # never the same talk
    origin = con.execute("SELECT title, name FROM passages WHERE rowid = ?", (at[0],)).fetchone()
    if over_time:  # no subject in words: the start paragraph's own rarest words stand in for them
        start = con.execute("SELECT text FROM passages WHERE rowid = ?", (at[0],)).fetchone()[0]
        return trace(con, ids, scores, f'¶{paragraph} of "{origin[0]}" ({named(origin[1])})', None, sources, None, None, {url},
                     words=distinctive(con, plain_words(start), RELATED_WORDS), clear=2)  # 2: passages score high against a passage, so no way around the words
    order = [i for i in np.argsort(-scores)[:400] if scores[i] >= MIN_MEANING]
    score = {int(ids[i]): float(scores[i]) for i in order}
    best = list(score)
    rows = {r[0]: r for r in con.execute(
        f"SELECT rowid, speaker, name, title, source, date, url, anchor, text FROM passages WHERE rowid IN ({','.join('?' * len(best))})", best
    )} if best else {}
    candidates, talks_seen, texts = [], set(), set()
    for r in best:  # closest first; one per talk, no repeats, no fragments
        row = rows[r]
        if row[6] in talks_seen or row[8] in texts or len(row[8].split()) < MIN_WORDS:
            continue
        talks_seen.add(row[6])
        texts.add(row[8])
        candidates.append(row)
    chosen, kinds = [], set()
    for row in candidates:  # the closest of each kind of source first, so parallels span sources
        if row[4] not in kinds and len(chosen) < limit:
            chosen.append(row)
            kinds.add(row[4])
    chosen += [row for row in candidates if row not in chosen][:limit - len(chosen)]
    chosen.sort(key=lambda row: -score[row[0]])
    if not chosen:
        return f'No passage in another talk is close in meaning to ¶{paragraph} of "{origin[0]}". Try search with its key words.'
    numbers = paragraph_numbers(con, {row[6] for row in chosen})
    notes = footnotes(con, {row[6] for row in chosen})
    head = (f'{len(chosen)} passage{"" if len(chosen) == 1 else "s"} from other talks closest in meaning to ¶{paragraph} of '
            f'"{origin[0]}" ({named(origin[1])}), closest first.')
    return head + "\n\n" + "\n\n---\n\n".join(passage_entry(i, row, numbers[row[0]], notes) for i, row in enumerate(chosen, 1)) + HOW_TO_ANSWER


def anchored(url: str, anchor: str | None) -> str:
    """A Church link that jumps to the paragraph or verse with this id, or the page itself without one."""
    return f"{url}&id={anchor}#{anchor}" if anchor else url


def verse_runs(verses: list[int]) -> str:
    """Verse numbers as the Church writes them: [3, 50] is "3, 50", [11, 12, 13] is "11–13"."""
    runs: list[list[int]] = []
    for v in sorted(set(verses)):
        if runs and v == runs[-1][-1] + 1:
            runs[-1].append(v)
        else:
            runs.append([v])
    return ", ".join(f"{r[0]}–{r[-1]}" if len(r) > 1 else f"{r[0]}" for r in runs)


def cross_references(con: sqlite3.Connection, url: str, verse: int) -> list[tuple[str, str | None, list[tuple[str, str]]]] | None:
    """A verse's cross-references, every one, as (marker like "7c", the word it hangs on, [(reference, link)]) per
    footnote, one reference per chapter it links, in the footnote's order. None while the chapter's footnotes
    haven't been read (an older library gets them with its next update). Only the cross-ref kind counts (#107):
    other kinds' links point at context ("IE … see v. 4"), not at a verse teaching the same thing."""
    if not con.execute("SELECT 1 FROM pages WHERE url = ?", (url,)).fetchone():
        return None
    links = con.execute(
        "SELECT marker, to_url, to_verse, named FROM verse_links WHERE url = ? AND verse = ? AND kind = 'cross-ref' ORDER BY rowid", (url, verse)
    ).fetchall()
    words = dict(con.execute("SELECT marker, word FROM verse_footnotes WHERE url = ? AND verse = ? AND kind = 'cross-ref'", (url, verse)))
    targets = {u for _, u, _, _ in links}
    names = {u: f"{b} {c}" for u, b, c in con.execute(
        f"SELECT DISTINCT url, book, chapter FROM verses WHERE url IN ({','.join('?' * len(targets))})", list(targets))} if targets else {}
    grouped: dict[str, dict[tuple[str, bool], list[tuple[int, int]]]] = {}  # marker -> (chapter, whole chapter) -> (verse, named)
    for marker, to_url, to_verse, named_verse in links:
        grouped.setdefault(marker, {}).setdefault((to_url, to_verse is None), []).extend([] if to_verse is None else [(to_verse, named_verse)])
    notes = []
    for marker, chapters in grouped.items():
        refs = []
        for (to_url, whole), pairs in chapters.items():
            name = names.get(to_url, talk_id(to_url))  # every target's chapter is stored; its link is the fallback
            if whole:
                refs.append((name, to_url))
                continue
            verses = sorted(v for v, _ in pairs)
            focus = next((v for v, n in pairs if n), verses[0])  # the verse the Church names, else the first
            span = verse_runs(verses)
            # A range is written as the Church writes it, "17:15 (11–15)"; a list ("17:3, 50") or one verse as is.
            shown = f"{focus} ({span})" if "–" in span and "," not in span else span
            refs.append((f"{name}:{shown}", anchored(to_url, f"p{focus}")))
        notes.append((f"{verse}{marker}", words.get(marker), refs))
    return notes


def cross_referenced(con: sqlite3.Connection, url: str, verse: int) -> set[tuple[str, int | None]]:
    """Every verse a verse's cross-references link, as (chapter link, verse), verse None for a whole chapter."""
    return set(con.execute("SELECT to_url, to_verse FROM verse_links WHERE url = ? AND verse = ? AND kind = 'cross-ref'", (url, verse)))


def related_verses(con: sqlite3.Connection, url: str, verse: int, skip: set = frozenset(), limit: int = MAX_RELATED_VERSES,
                   bar: float = MIN_RELATED_VERSE) -> list[tuple[str, str, str, float]] | None:
    """Up to `limit` verses closest in meaning to one verse, as (reference, text, link, closeness), closest first: never
    the verse itself or a next-door verse in its chapter, nor one in skip ((chapter link, verse), or verse None for a whole
    chapter), nor one under the bar. None while meanings aren't ready. Uses the stored meanings, not the model."""
    ids, vectors = meanings(con, "verses")
    rowid = con.execute("SELECT rowid FROM verses WHERE url = ? AND CAST(verse AS INTEGER) = ?", (url, verse)).fetchone()
    where = np.nonzero(ids == rowid[0])[0] if rowid and len(ids) else []
    if not len(where):
        return None
    q = vectors[where[0]].astype(np.float32) / 127
    # A float copy of a slice at a time, as closest() does; / 127 again undoes the stored vectors' scale.
    scores = np.concatenate([vectors[i:i + 8192].astype(np.float32) @ q for i in range(0, len(vectors), 8192)]) / 127
    # Ruled out before the cut, so a whole-chapter cross-reference (up to 176 verses) can't crowd out the rest
    chapters = {u for u, _ in skip} | {url}
    excluded = [r for r, u, v in con.execute(
        f"SELECT rowid, url, CAST(verse AS INTEGER) FROM verses WHERE url IN ({','.join('?' * len(chapters))})", list(chapters))
        if (u == url and abs(v - verse) <= 1) or (u, v) in skip or (u, None) in skip]
    scores[np.isin(ids, excluded)] = -1
    top = np.argpartition(-scores, min(limit, len(scores) - 1))[:limit]
    order = [int(i) for i in top[np.argsort(-scores[top])] if scores[i] >= bar]
    rows = {r[0]: r[1:] for r in con.execute(
        f"SELECT rowid, ref, text, url, anchor FROM verses WHERE rowid IN ({','.join('?' * len(order))})", [int(ids[i]) for i in order])}
    return [(*rows[int(ids[i])][:2], anchored(*rows[int(ids[i])][2:]), float(scores[i])) for i in order]


def verse_parallels(con: sqlite3.Connection, reference: str) -> str:
    """related for a verse (#107): its cross-references, then its related verses, each kind labelled."""
    if not con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():
        return NO_SCRIPTURES
    parsed = parse_reference(con, reference)
    if isinstance(parsed, str):
        return parsed
    book, chapter, first, last, named_verse = parsed
    if not named_verse or first != last:
        return f'Give one verse, like "{book} {chapter}:{first}": gospel parallels are found verse by verse.'
    url, anchor = con.execute(
        "SELECT url, anchor FROM verses WHERE book = ? AND CAST(chapter AS INTEGER) = ? AND CAST(verse AS INTEGER) = ?", (book, chapter, first)
    ).fetchone()
    notes = cross_references(con, url, first)
    out = [f"# Gospel parallels to {book} {chapter}:{first}\nSource: {anchored(url, anchor)}",
           "## Cross-references (the Church's, from this verse's footnotes)"]
    if notes is None:
        out[-1] += ("\nThis library doesn't have the scripture footnotes yet: they arrive with the next weekly update. "
                    "That is not the same as having no cross-references.")
    elif not notes:
        out[-1] += "\nThis verse's footnotes link no other verse."
    else:
        out[-1] += "".join(f"\n- {marker}" + (f", on “{word}”" if word else "") + ": " + " · ".join(f"[{r}]({link})" for r, link in refs)
                           for marker, word, refs in notes)
    found = related_verses(con, url, first, cross_referenced(con, url, first))
    out.append("## Related verses (machine-found by meaning, not the Church's)")
    if found is None:
        out[-1] += "\nMeanings aren't ready yet (the next update fills them in), so related verses can't be found now."
    elif not found:
        out[-1] += "\nNone is close enough in meaning to show."
    else:
        out[-1] += ("\nClosest first. Many match on wording alone: use only one that teaches the same truth, "
                    "and never call it the Church's link.") + "".join(f"\n\n### [{ref}]({link})\n{text}" for ref, text, link, _ in found)
    return "\n\n".join(out) + f"\n\nGet any of these verses' exact text with get_verses. {QUOTE_VERSES}"


def search_verses(con: sqlite3.Connection, query: str, volume: str | None, limit: int = 8) -> str:
    if not con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():
        return NO_SCRIPTURES
    match = match_query(query)
    if not match:
        return "Give a few words to search for."
    if volume:  # "bofm" or "Book of Mormon", any capitals
        volumes = {k: v for key, v in VOLUMES.items() for k in (key, v.lower())}
        if not (volume := volumes.get(volume.strip().lower())):
            return f"Unknown volume. Volumes: {', '.join(f'{v} ({k})' for k, v in VOLUMES.items())}."
    where, params = (["volume = ?"], [volume]) if volume else ([], [])
    keyword = con.execute(
        f"SELECT rowid, ref, text, url, anchor FROM verses WHERE {' AND '.join(['verses MATCH ?', *where])} ORDER BY bm25(verses) LIMIT ?",
        (match, *params, limit * POOL),
    ).fetchall()
    rows = blend(con, "verses", "ref, text, url, anchor", keyword, closest(con, "verses", query, where, params, limit * POOL))[:limit]
    out = [f"## {ref}\nSource: {anchored(url, anchor)}\n\n{text}" for _, ref, text, url, anchor in rows]
    return "\n\n---\n\n".join(out) or f'No verse matched "{echoed(query)}". Try other words.'


STUDY_MAX = 5  # verses one study result covers (#116); more get a count per verse, as a whole chapter does
STUDY_PASSAGES = 4  # passages in full (#108: three or four)
COUNTS_FROM = 5  # citing talks before counts by decade and most-quoted phrases appear (#116)
QUOTED_RUN = 4  # words in a row taken from a verse that count as quoting it; fewer are often chance ("the Lord hath")
ECHO_WORDS = 3  # distinctive words of a verse a passage must share to quote it; fewer ("the beginning and the end") echo a phrase
REPRINT_YEARS = 3  # a talk printed again (a BYU speech in the Ensign, a conference talk in the New Era) comes out within this
COMMON_WORDS = FILLER | {"ye", "thee", "thou", "thy", "thine", "unto", "hath", "doth", "yea"}  # with scripture's own filler
OWN_WORDS = 25  # words besides the verse's that make a passage the speaker's own teaching, not the verse quoted back (#108)


def church_links(con: sqlite3.Connection, url: str, verse: int, linked: bool) -> list[str] | None:
    """A verse's footnotes, one line per note: its marker and the word it hangs on, then cross-references by name (linked
    or not) and the other kinds (TG, HEB, OR, IE, JST…) as the Church writes them. None while they haven't been read."""
    notes = cross_references(con, url, verse)
    if notes is None:
        return None
    cross = {marker: " · ".join(f"[{r}]({link})" if linked else r for r, link in refs) for marker, _, refs in notes}
    found: dict[str, tuple[str, list[str]]] = {}
    for marker, kind, word, text in con.execute(
            "SELECT marker, kind, word, text FROM verse_footnotes WHERE url = ? AND verse = ? ORDER BY rowid", (url, verse)):
        found.setdefault(marker, (word, []))[1].append(cross.get(f"{verse}{marker}", text) if kind == "cross-ref" else text)
    return [f"- {verse}{marker}" + (f" “{word}”" if word else "") + ": " + "; ".join(parts) for marker, (word, parts) in found.items()]


def clauses(text: str) -> list[tuple[int, int, str]]:
    """A verse cut at its punctuation into phrases, a part shorter than QUOTED_RUN words joined to the one before it, as
    (first plain word, end, the verse's own words)."""
    cut, at = [], 0
    for part in re.split(r"(?<=[,;:.?!])\s+", text):
        n = len(plain_words(part).split())
        if cut and (n < QUOTED_RUN or cut[-1][1] - cut[-1][0] < QUOTED_RUN):
            cut[-1] = (cut[-1][0], at + n, cut[-1][2] + " " + part)
        elif n:
            cut.append((at, at + n, part))
        at += n
    return [(a, b, p.strip(" ,;:.?!¶")) for a, b, p in cut]  # ¶: the Bible's paragraph mark, not a word


def verse_phrase(text: str, at: range) -> str:
    """A verse's own words at plain-word positions, as the verse writes them."""
    tokens = [(i, tok) for i, tok in enumerate(text.split()) for _ in plain_words(tok).split()]  # one per plain word
    return " ".join(dict(tokens[at.start:at.stop]).values()).strip(" ,;:.?!¶")  # a token split in two ("well-being") once


QUOTATION = re.compile(r'[“"][^“”"]*[”"]')


def quoted(verses: list[list[str]], words: list[str]) -> list[tuple[int, range, range]]:
    """Each run of at least QUOTED_RUN words a paragraph takes from a verse: (which verse, its word positions, the paragraph's)."""
    runs = []
    for i, verse in enumerate(verses):
        spans: list[list] = []  # [verse start, end, paragraph start, end, has a run of QUOTED_RUN]
        for b in difflib.SequenceMatcher(None, verse, words, autojunk=False).get_matching_blocks():
            # Matches a word or two apart in both is one quote with swapped words: "his image in [our] countenances"; an
            # added word ("in the name of [Jesus] Christ") ends it, being other words than this verse's
            if spans and b.a - spans[-1][1] == b.b - spans[-1][3] <= 2:
                spans[-1][1:4:2] = b.a + b.size, b.b + b.size
                spans[-1][4] |= b.size >= QUOTED_RUN
            elif b.size:
                spans.append([b.a, b.a + b.size, b.b, b.b + b.size, b.size >= QUOTED_RUN])
        runs += [(i, range(a, e), range(pa, pe)) for a, e, pa, pe, long in spans if long]
    # Words two verses of a range share ("by the power of the Holy Ghost") belong to the verse quoted at more length
    return [r for r in runs if not any(s[0] != r[0] and r[2][0] >= s[2][0] and r[2][-1] <= s[2][-1] and (len(s[2]), -s[0]) > (len(r[2]), -r[0])
                                       for s in runs)]


def closeness(con: sqlite3.Connection, passages: list[int], verses: list[int]) -> dict[int, float]:
    """How close in meaning each passage (row id) is to the closest of the verses (row ids); empty while meanings aren't ready."""
    pids, pvectors = meanings(con, "passages")
    vids, vvectors = meanings(con, "verses")
    p, v = np.flatnonzero(np.isin(pids, passages)), np.flatnonzero(np.isin(vids, verses))
    if not len(p) or not len(v):
        return {}
    scores = (pvectors[p].astype(np.float32) @ vvectors[v].astype(np.float32).T).max(axis=1) / 127 / 127
    return {int(pids[i]): float(s) for i, s in zip(p, scores)}


def first_printings(con: sqlite3.Connection, urls: set[str], rows: list[tuple] | None = None) -> dict[str, str]:
    """Each talk link mapped to its first printing's: one speaker's talk under the same title within REPRINT_YEARS years
    is the same talk printed again. Search drops a repeated paragraph by its text, but reprints are lightly edited, so
    few of their paragraphs match word for word. rows, (url, speaker, title, date) already read, saves the query."""
    rows = rows if rows is not None else con.execute(f"SELECT DISTINCT url, speaker, title, date FROM passages WHERE url IN ({','.join('?' * len(urls))})", list(urls)).fetchall()
    out: dict[str, str] = {}
    first: dict[tuple[str, str], tuple[str, str]] = {}
    for url, speaker, title, date in sorted(rows, key=lambda r: (r[3], r[0])):
        if url in out:
            continue  # a joint talk's other speaker
        was = first.get((speaker, plain_words(title)))
        if was and was[1][:4].isdigit() and date[:4].isdigit() and int(date[:4]) - int(was[1][:4]) <= REPRINT_YEARS:
            out[url] = was[0]
        else:
            first[speaker, plain_words(title)] = (url, date)
            out[url] = url
    return out | {u: u for u in urls if u not in out}  # a link with no stored talk counts as itself


def citing_talks(con: sqlite3.Connection, url: str, first: int | None, last: int | None, speaker: str | None) -> dict[int | None, set[str]]:
    """The talks citing each verse of a chapter (None: the whole chapter), verses first to last or all of them, a talk
    printed twice once; a one-speaker server's own talks only."""
    mine, extra = (" AND url IN (SELECT url FROM passages WHERE speaker = ?)", [speaker]) if speaker else ("", [])
    span, params = (" AND verse BETWEEN ? AND ?", [first, last]) if first is not None else ("", [])
    rows = con.execute(f"SELECT DISTINCT verse, url FROM citations WHERE chapter = ?{span}{mine}", [url, *params, *extra]).fetchall()
    printing = first_printings(con, {u for _, u in rows}) if rows else {}
    found: dict[int | None, set[str]] = {}
    for verse, u in rows:
        found.setdefault(verse, set()).add(printing[u])
    return found


def chosen_passages(taught: list[dict], thin: bool) -> list[dict]:
    """Up to STUDY_PASSAGES citing passages, in taught's order: those with the speaker's own words first, one per speaker
    and decade, then one per speaker, and only then one that just quotes the verse, echoes a phrase of it or cites it in
    a footnote; a thinly cited verse may then repeat a speaker. One per talk always, a reprint being the same talk."""
    picked: list[dict] = []
    for worst, new_decade, new_speaker in ((1, True, True), (1, False, True), (4, False, True), *([(4, False, False)] if thin else [])):
        for t in taught:
            if len(picked) == STUDY_PASSAGES:
                return picked
            if (t["kind"] > worst or any(p["talk"] == t["talk"] for p in picked)
                    or (new_speaker and any(p["slug"] == t["slug"] for p in picked))
                    or (new_decade and any(p["decade"] == t["decade"] for p in picked))):
                continue
            picked.append(t)
    return picked


USES = (
    "quotes {what}, with the speaker's own words around it.",
    "names {what} in its text without quoting {it}.",
    "only quotes {what}, with few words of its own; any comment would follow in ¶{next} (get_talk).",
    "echoes a phrase of {it} (“{phrase}”) without quoting {it} at length.",
    "cites {what} only in a footnote, without quoting {it}.",
)


def decades_and_speakers(by_talk: dict[str, dict], speaker: str | None) -> list[str]:
    """Citing talks by decade, and the speakers citing it most (not the Church itself, nor on a one-speaker server)."""
    decades: dict[str, int] = {}
    who: dict[str, int] = {}
    for t in by_talk.values():
        if t["decade"]:
            decades[t["decade"] + "0s"] = decades.get(t["decade"] + "0s", 0) + 1
        if t["slug"] != CHURCH_SLUG:  # the Church's lessons and essays count in the totals, but it isn't a speaker
            who[named(t["name"])] = who.get(named(t["name"]), 0) + 1
    lines = ["Talks by decade: " + " · ".join(f"{d} — {decades[d]}" for d in sorted(decades))]
    if who and not speaker:
        lines.append("Cite it most (talks): " + " · ".join(f"{s} — {n}" for s, n in sorted(who.items(), key=lambda kv: -kv[1])[:5]))
    return lines


def quoted_phrases(asked: list, texts: list[list[str]], taught: list[dict]) -> list[str]:
    """The verses' phrases (clauses) quoted by the most talks, at least two each, with the talk count."""
    covered: dict[str, set[tuple[int, int]]] = {}  # talk -> (verse, word) it quotes in any citing paragraph
    for t in taught:
        covered.setdefault(t["talk"], set()).update((k, j) for k, va, _ in t["runs"] for j in va)
    phrases = []
    for i, (v, text, _, _) in enumerate(asked):
        for a, b, phrase in clauses(text):
            words = {(i, j) for j in range(a, b)}
            distinctive = {(i, j) for j in range(a, b) if texts[i][j] not in COMMON_WORDS}
            # A talk counts when it quotes every distinctive word of the phrase and 60% of all its words: "the natural man
            # is an enemy to God" is "For the natural man…", but "in the name of" alone isn't "in the name of Christ"
            n = sum(len(got & words) >= 0.6 * len(words) and distinctive <= got for got in covered.values())
            if n >= 2:
                phrases.append((n, phrase, v))
    phrases.sort(key=lambda p: -p[0])
    if not phrases:
        return []
    where = (lambda v: "") if len(asked) == 1 else (lambda v: f" (v. {v})")
    return ["Phrases of the verse quoted most (talks quoting each, counted from their text): "
            + " · ".join(f"“{p}”{where(v)} — {n}" for n, p, v in phrases[:6])]


def taught_from(con: sqlite3.Connection, book: str, chapter: int, asked: list, speaker: str | None) -> str:
    """The study result's "who taught from it" (#108, #116): passages and talks citing the verses (a reprint once), a
    range's count per verse, and from COUNTS_FROM talks on, counts by decade, who cites it most and the most-quoted
    phrases; then up to STUDY_PASSAGES passages in full, each saying how it uses the verses, and a pointer to search.
    With no citing talk, how many cite the chapter and its most-taught verse instead."""
    one = len(asked) == 1
    shown = f"{book} {chapter}:{asked[0][0]}" + ("" if one else f"-{asked[-1][0]}")
    this = "this verse" if one else "these verses"
    by = f" by {SPEAKERS[speaker]}" if speaker else ""
    out = ["### Who taught from it"]
    if progress := citation_progress(con):
        out.append(f"{progress}, so some citing talks may be missing.")
    _, _, _, found = citing(con, shown)
    urls = {u for u, _ in found}
    # Numbered as paragraph_numbers numbers them, keeping only the citing (talk, ¶) pairs, so the list stays short
    numbers: dict[int, int] = {}
    counts: dict[tuple[str, str], int] = {}
    for url, who, rowid in con.execute(
            f"SELECT url, speaker, rowid FROM passages WHERE url IN ({','.join('?' * len(urls))}) ORDER BY rowid", list(urls)) if urls else []:
        counts[url, who] = n = counts.get((url, who), 0) + 1
        if (url, n) in found:
            numbers[rowid] = n
    rows = con.execute(
        f"SELECT rowid, speaker, name, title, source, date, url, anchor, text FROM passages WHERE rowid IN ({','.join('?' * len(numbers))})"
        + (" AND speaker = ?" if speaker else "") + " ORDER BY rowid", [*numbers, *([speaker] if speaker else [])]).fetchall() if numbers else []
    rows = list({(r[6], numbers[r[0]]): r for r in reversed(rows)}.values())[::-1]  # a joint talk once
    if not rows:
        cited = citing_talks(con, asked[0][2], None, None, speaker)
        total = len(set().union(*cited.values()))
        top = max(((v, len(t)) for v, t in cited.items() if v is not None), key=lambda c: (c[1], -c[0]), default=None)
        line = f"No talk{by} in the collection cites {this}"
        if not total:
            out.append(f"{line}, and none cites {book} {chapter}.")
        else:
            out.append(f"{line}. {talks(total)}{by} cite {book} {chapter} (a verse in it or the whole chapter)"
                       + (f"; its most-taught verse is {book} {chapter}:{top[0]}, cited by {talks(top[1])}." if top else ".")
                       + f' Read them with search, cites="{book} {chapter}".')
        return "\n".join(out)
    texts = [plain_words(t).split() for _, t, _, _ in asked]
    near = closeness(con, [r[0] for r in rows], [r for (r,) in con.execute(
        "SELECT rowid FROM verses WHERE url = ? AND CAST(verse AS INTEGER) BETWEEN ? AND ?", (asked[0][2], asked[0][0], asked[-1][0]))])
    printing = first_printings(con, {r[6] for r in rows})
    taught = []
    for row in rows:
        rowid, slug, name, _, _, date, url, _, text = row
        n = numbers[rowid]
        words = plain_words(text).split()
        runs = quoted(texts, words)
        # The speaker's own words: neither this verse nor anything else in quotation marks (other verses, other speakers)
        own = min(len(words) - len({i for *_, b in runs for i in b}), len(plain_words(QUOTATION.sub(" ", text)).split()))
        in_text = any(note is None for _, note in found[url, n])
        shared = len({(k, j) for k, va, _ in runs for j in va if texts[k][j] not in COMMON_WORDS})
        kind = (0 if own >= OWN_WORDS else 2) if shared >= ECHO_WORDS else 1 if in_text and own >= OWN_WORDS else 3 if runs else 4
        taught.append({"row": row, "slug": slug, "name": name, "date": date, "url": url, "n": n, "runs": runs, "kind": kind,
                       "label": 1 if kind == 4 and in_text else kind, "talk": printing[url], "level": level(slug), "near": near.get(rowid, 0), "own": own})
    by_talk: dict[str, dict] = {}
    for t in sorted(taught, key=lambda t: t["date"]):
        by_talk.setdefault(t["talk"], t)  # each talk once, at its first printing's date
    per_printing: dict[str, int] = {}
    for t in taught:
        per_printing[t["url"]] = per_printing.get(t["url"], 0) + 1
        t["decade"] = by_talk[t["talk"]]["date"][:3]
    passages = sum(max(n for u, n in per_printing.items() if printing[u] == talk) for talk in by_talk)  # a reprint's passages once
    out.append(f"{passages} passage{'' if passages == 1 else 's'} in {talks(len(by_talk))}{by} cite{'s' if len(by_talk) == 1 and passages == 1 else ''} {shown}.")
    if not one:  # a range's count per verse, each talk once
        each = {v: len({t["talk"] for t in taught if any(c == v for c, _ in found[t["url"], t["n"]])}) for v, *_ in asked}
        out.append(f"Talks{by} citing each verse: " + " · ".join(f"{v} — {n}" for v, n in each.items() if n))
    if len(by_talk) >= COUNTS_FROM:
        out += decades_and_speakers(by_talk, speaker) + quoted_phrases(asked, texts, taught)
    # More of the speaker's own words first (in steps, up to 80), then closest in meaning to the verse
    taught.sort(key=lambda t: (t["kind"], t["level"], -min(t["own"], 80) // 20, -t["near"]))
    picked = sorted(chosen_passages(taught, len(by_talk) < COUNTS_FROM or bool(speaker)), key=lambda t: t["date"])  # one speaker's server: theirs only
    notes = footnotes(con, {t["url"] for t in picked})
    entries = []
    for i, t in enumerate(picked, 1):
        verses = sorted({asked[k][0] for k, *_ in t["runs"]} or {v for v, _ in found[t["url"], t["n"]] if v is not None})
        what = "the verse" if one else f"v. {verse_runs(verses)}" if verses else "these verses"
        echo = max(t["runs"], key=lambda r: len(r[1]), default=None)
        while echo and len(echo[1]) > 1 and texts[echo[0]][echo[1][-1]] in COMMON_WORDS:  # "the beginning and the end, the": a chance "the"
            echo = (echo[0], echo[1][:-1])
        use = "How it uses " + ("the verse: " if one else "them: ") + USES[t["label"]].format(
            what=what, it="it" if one else "them", next=t["n"] + 1, phrase=echo and verse_phrase(asked[echo[0]][1], echo[1]))
        entries.append(passage_entry(i, t["row"], t["n"], notes, cites_line(book, chapter, found[t["url"], t["n"]]) + "\n" + use))
    spread = "" if speaker else ", one per speaker" + (" and decade where the talks allow" if len(by_talk) >= COUNTS_FROM else "")
    out.append(f"\n### {len(picked)} of the passages in full\nChosen for the speaker's own words about {this}{spread}; oldest first.\n\n" + "\n\n---\n\n".join(entries))
    if len(taught) > len(picked):
        out.append(f'\nFor every citing passage, call search with cites="{shown}" (query can be empty; add words to narrow).')
    return "\n".join(out) + "\n\nQuote passages exactly, as long as each needs, each with its Credit line under it as is."


def study(con: sqlite3.Connection, book: str, chapter: int, asked: list, speaker: str | None) -> str:
    """The study result after a reference's text (#108): its footnotes, related verses, then who taught from it."""
    url = asked[0][2]
    one = len(asked) == 1
    lines = [church_links(con, url, v, linked=True) for v, *_ in asked]
    out = ["### Church-made links (verse footnotes)"]
    if None in lines:
        out.append("This library doesn't have the verse footnotes yet: they arrive with the next weekly update. That is not the same as having none.")
    else:
        out += [line for some in lines for line in some] or [f"{'This verse has' if one else 'These verses have'} no verse footnotes."]
    skip = set().union(*(cross_referenced(con, url, v) for v, *_ in asked)) | {(url, v) for v in range(asked[0][0] - 1, asked[-1][0] + 2)}
    close: dict[str, tuple[str, float]] = {}
    for v, *_ in asked:
        found = related_verses(con, url, v, skip)
        if found is None:
            close = None
            break
        for ref, _, link, score in found:
            close[ref] = max(close.get(ref, (link, score)), (link, score), key=lambda c: c[1])
    out.append("\n### Related verses (machine-found by meaning, not the Church's)")
    if close is None:
        out.append("Meanings aren't ready yet (the next update fills them in), so related verses can't be found now.")
    elif not close:
        out.append("None is close enough in meaning to show.")
    else:
        out.append("Closest first. Many match on wording alone: use only one that teaches the same truth, and never call it the Church's link. Get their text with get_verses.")
        out += [f"- [{ref}]({link})" for ref, (link, _) in sorted(close.items(), key=lambda kv: -kv[1][1])[:MAX_RELATED_VERSES]]
    return "\n".join(out) + "\n\n" + taught_from(con, book, chapter, asked, speaker)


def light_study(con: sqlite3.Connection, book: str, chapter: int, asked: list, has_verses: bool, speaker: str | None) -> str:
    """A light study result (#116), for each reference of several: Church-made links by name, one line of citation count."""
    shown = f"{book} {chapter}" + (f":{asked[0][0]}" + (f"-{asked[-1][0]}" if len(asked) > 1 else "") if has_verses else "")
    out = []
    if has_verses and len(asked) <= STUDY_MAX:
        lines = [church_links(con, asked[0][2], v, linked=False) for v, *_ in asked]
        out += ["Verse footnotes: not in this library yet."] if None in lines else ["Church-made links:", *(l for some in lines for l in some)] if any(lines) else []
    by = f" by {SPEAKERS[speaker]}" if speaker else ""
    if progress := citation_progress(con):
        out.append(progress + ".")
    else:
        cited = citing_talks(con, asked[0][2], *((asked[0][0], asked[-1][0]) if has_verses else (None, None)), speaker)
        n = len(set().union(*cited.values()))
        out.append(f"Cited by {talks(n)}{by}." if n else f"No talk{by} cites it.")
    out[-1] += f" Ask for {shown} alone for its " + ("full study: who taught from it, with passages." if has_verses and len(asked) <= STUDY_MAX else "citation count per verse.")
    return "\n".join(out)


def lookup_verses(con: sqlite3.Connection, reference: str, context: int = 0, speaker: str | None = None, light: bool = False) -> str:
    """A reference's text, then a study result for up to STUDY_MAX named verses, a light one when light, or else (a
    longer range or whole chapter) citation counts per verse."""
    if not con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():
        return NO_SCRIPTURES
    parsed = parse_reference(con, reference)
    if isinstance(parsed, str):
        return parsed
    book, chapter, first, last, named = parsed
    around = max(context, 0) if named else 0  # a whole chapter has nothing around it
    rows = con.execute(
        """SELECT CAST(verse AS INTEGER) AS v, text, url, anchor FROM verses
           WHERE book = ? AND CAST(chapter AS INTEGER) = ? AND v BETWEEN ? AND ? ORDER BY v""",
        (book, chapter, first - around, last + around),
    ).fetchall()
    asked = [r for r in rows if first <= r[0] <= last]
    span = f"{asked[0][0]}-{asked[-1][0]}" if len(asked) > 1 else f"{asked[0][0]}"
    note = f" (with {around} verse{'s' if around > 1 else ''} of context)" if around else ""
    # With context, the asked-for verse numbers are bold so they stand out from the verses around them.
    lines = "\n".join(f"**{v}** {text}" if around and first <= v <= last else f"{v} {text}" for v, text, _, _ in rows)
    if light:
        more = light_study(con, book, chapter, asked, named, speaker)
    elif named and len(asked) <= STUDY_MAX:
        more = study(con, book, chapter, asked, speaker)
    else:
        more = citation_counts(con, book, chapter, asked, f"{book} {chapter}:{span}" if named else None, speaker)
    return f"## {book} {chapter}:{span}{note}\nSource: {anchored(asked[0][2], asked[0][3])}\n\n{lines}\n\n{more}"


def lookup_references(con: sqlite3.Connection, references: str, context: int = 0, speaker: str | None = None) -> str:
    """Each reference in a list split by semicolons, what's wrong with one said in its place: one distinct reference gets
    lookup_verses' full answer, several a light study result each (#116)."""
    several = len({r.strip().lower() for r in references.split(";") if r.strip()}) > 1
    return each_asked(references, lambda one, _: lookup_verses(con, one, context, speaker, light=several))


def citation_counts(con: sqlite3.Connection, book: str, chapter: int, asked: list, reference: str | None, speaker: str | None) -> str:
    """How many talks cite each asked-for verse (zeros left out, a reprint once), its three most-taught verses when more
    than three are cited, and for a whole chapter (reference None) how many cite it as a chapter; a one-speaker server
    counts only that speaker's talks."""
    if progress := citation_progress(con):
        return progress + "."
    cited = citing_talks(con, asked[0][2], None, None, speaker)
    counts = {v: len(t) for v, t in cited.items() if v is not None and asked[0][0] <= v <= asked[-1][0]}
    by = f" by {SPEAKERS[speaker]}" if speaker else ""
    lines = [f"Talks{by} citing each verse: " + " · ".join(f"{v} — {counts[v]}" for v, *_ in asked if v in counts)] if counts else []
    if len(counts) > 3:
        lines.append("Most taught: " + " · ".join(f"{book} {chapter}:{v} ({talks(n)})" for v, n in sorted(counts.items(), key=lambda kv: -kv[1])[:3]))
    if reference is None:
        whole = len(cited.get(None, ()))
        if whole:
            lines.append(f"{book} {chapter} is {'also ' if counts else ''}cited as a whole chapter by {talks(whole)}{by}.")
    if not lines:
        return f"No talks{by} cite these verses."
    lines.append(f'To read the citing passages, call search with cites="{reference or f"{book} {chapter}"}" (query can be empty).')
    return "\n".join(lines)


def given_order(url: str) -> tuple[int, int]:
    """(session, talk) from a conference link: ".../2026/10/210rasband" is session 2, talk 10. Text order would put it
    before "27kearon". Links without the numbers (older talks, other sources) come after, in link order."""
    m = re.search(r"/\d{4}/\d{2}/(\d)(\d+)[^\d/?]", url)
    return (int(m[1]), int(m[2])) if m else (99, 0)


def list_sources(
    con: sqlite3.Connection, speaker: str | None, sources: list[str] | None = None, from_date: str | None = None, to_date: str | None = None
) -> str:
    """Talks newest first; a conference's talks in the order given."""
    speakers = speaker_slugs(con, [speaker] if speaker else [])
    if isinstance(speakers, str):
        return speakers
    filters = talk_filters(con, speakers, sources, from_date, to_date)
    if isinstance(filters, str):
        return filters
    where, params = filters
    rows = con.execute(f"SELECT DISTINCT name, date, source, title, url FROM passages WHERE {' AND '.join(where) or '1'}", params).fetchall()
    rows.sort(key=lambda r: (given_order(r[4]), r[4]))
    rows.sort(key=lambda r: r[1], reverse=True)  # newest first; the sort is stable, so each date keeps the order given
    lines = [f"- {named(name)}, {date}, {source}: {title} · Talk ID: {talk_id(url)} · {url}" for name, date, source, title, url in rows[:MAX_LISTED]]
    if len(rows) > MAX_LISTED:
        lines.append(f"Showing the newest {MAX_LISTED} of {len(rows)} talks. Narrow with from_date/to_date or sources to see the rest.")
    return "\n".join(lines) or "No talks match those filters."


def speaker_list(con: sqlite3.Connection) -> str:
    """The roster with callings and counts, then everyone else who spoke in General Conference since EVERYONE_FROM."""
    # One pass for everyone, not a full read of the table per speaker; MIN() picks the shortest name, as speaker_name does.
    rows = con.execute("SELECT speaker, COUNT(DISTINCT url), name, MIN(LENGTH(name)) FROM passages GROUP BY speaker").fetchall()
    counts = {slug: n for slug, n, _, _ in rows}
    names = {slug: name for slug, _, name, _ in rows}
    roster = [
        f"- {name}, {CALLINGS[slug]} (slug: {slug}): " + (f"{counts[slug]} talks and articles" if counts.get(slug) else "no talks yet")
        for slug, name in SPEAKERS.items()
    ]
    conference = fetch.conference_speakers(con)
    off = sorted((names[slug], slug, n) for slug, n in counts.items() if slug not in SPEAKERS and slug not in (CHURCH_SLUG, COUNCILS_SLUG))
    others = [o for o in off if o[1] in conference]
    presidents = [o for o in off if o[1] in PRESIDENTS]  # there for their Teachings of Presidents of the Church book
    talmage = [o for o in off if o[1] == TALMAGE]  # there for his book Jesus the Christ
    popular = [o for o in off if o[1] not in conference and o[1] not in PRESIDENTS and o[1] != TALMAGE]  # there only for a popular BYU speech
    kinds = {"Gospel Topics Essays": "Gospel Topics essay", "Saints": "Saints chapter", "General Handbook": "General Handbook chapter", "Bible Dictionary": "Bible Dictionary entry", "Come, Follow Me": "Come, Follow Me lesson"}  # the Church's own publications
    published = con.execute("SELECT source, COUNT(DISTINCT url) FROM passages WHERE speaker = ? GROUP BY source ORDER BY source", (CHURCH_SLUG,))
    works = " and ".join(f"{n} {re.sub(r'(?<=[^aeiou])y$', 'ie', k) + 's' if n != 1 else k}" for src, n in published if (k := kinds.get(src, src)))
    church = [f"- {names.get(CHURCH_SLUG)} (slug: {CHURCH_SLUG}): {works}"] if counts.get(CHURCH_SLUG) else []
    if not off and not church and not counts.get(COUNCILS_SLUG):
        return "\n".join(roster)
    lines = ["Leaders whose talks are all collected:", *roster]
    if n := counts.get(COUNCILS_SLUG):  # one speaker for the two councils together (docs/adr/0002)
        lines += ["", "The First Presidency and the Quorum of the Twelve Apostles together (their proclamations):",
                  f"- {names[COUNCILS_SLUG]} (slug: {COUNCILS_SLUG}): {n} proclamation{'' if n == 1 else 's'}"]
    if others:
        lines += ["", f"Other General Conference speakers since {EVERYONE_SINCE} (their conference talks and BYU speeches):"]
        lines += [f"- {name} (slug: {slug}): {n} talk{'' if n == 1 else 's'}" for name, slug, n in others]
    if presidents:
        lines += ["", "Presidents of the Church (their Teachings of Presidents of the Church book):"]
        lines += [f"- {name} (slug: {slug}): {n} chapter{'' if n == 1 else 's'}" for name, slug, n in presidents]
    if talmage:
        lines += ["", "Apostle James E. Talmage (his book Jesus the Christ):"]
        lines += [f"- {name} (slug: {slug}): {n} chapter{'' if n == 1 else 's'}" for name, slug, n in talmage]
    if popular:
        lines += ["", "Speakers of popular BYU speeches (that speech only):"]
        lines += [f"- {name} (slug: {slug}): {n} speech{'' if n == 1 else 'es'}" for name, slug, n in popular]
    if church:
        lines += ["", "The Church itself (its unsigned publications: Gospel Topics essays, Saints, the General Handbook, the Bible Dictionary and Come, Follow Me):", *church]
    return "\n".join(lines)


WHATS_NEW_EACH = 10  # items listed per source by whats_new; the rest are counted (#64)


LIVING = APOSTLES - {s for s, c in CALLINGS.items() if "(died" in c} | {COUNCILS_SLUG}  # living prophets and apostles
BOOKS = {"Saints", "General Handbook", "Bible Dictionary", "Come, Follow Me", "Teachings of Presidents of the Church", "Jesus the Christ"}  # sources in many parts


def marker_day(marker: Path) -> date | None:
    """The day a marker file was last touched, or None if there's none."""
    return date.fromtimestamp(marker.stat().st_mtime) if marker.exists() else None


def taught_since(today: date, days: int) -> str:
    """The first month whose talks count as new in the last `days` days (#105): by the date taught or published, by
    month, since many talks and issues carry no day. whats_new and the yardstick's "added" rule both use it."""
    return (today - timedelta(days=days)).strftime("%Y-%m")


def conference_note(con: sqlite3.Connection, today: date) -> str | None:
    """While the latest General Conference isn't all in the library: that it was held, and when its text is expected."""
    if not (pending := conference_pending(con, today)):
        return None
    _, sunday, have = pending
    saturday, wednesday = sunday - timedelta(days=1), sunday + timedelta(days=3)
    held = f"{saturday:%B} {saturday.day}–{'' if saturday.month == sunday.month else f'{sunday:%B} '}{sunday.day}, {sunday.year}"
    note = f"General Conference {'is being' if today <= sunday else 'was'} held {held}."
    end = sunday + timedelta(days=CONFERENCE_RETRY_DAYS)
    if have:  # maybe all of a short conference: say only what is known
        return f"{note} {have} of its talks {'is' if have == 1 else 'are'} in this library so far; it checks each day until {end:%B} {end.day} for any still to come."
    if today < wednesday:
        return (f"{note} Its talks aren't in this library yet: the Church publishes their text a few days later, usually by "
                f"Wednesday, {wednesday:%B} {wednesday.day}; this library checks for it from that day.")
    return f"{note} Its talks aren't in this library yet; it checks for their text each day until {end:%B} {end.day}."


def last_update(running: bool) -> str:
    """When the last full update finished, and a later check for a conference's talks, which is known only to have started."""
    full, tried = marker_day(CHECKED), marker_day(CONFERENCE_TRIED)
    last = f"{full} (full)" if full else "none finished yet"
    if tried and (not full or tried > full):
        last += f"; a check for General Conference talks started {tried}"
    return (f"Last update: {last}{'; one is running now' if running else ''}. "
            "Updates run weekly, and daily after General Conference until its talks are in.")


class Item(NamedTuple):
    rank: int  # 0 living prophets and apostles, 1 other Church leaders, 2 BYU faculty and the Church's publications
    name: str
    when: str
    source: str
    title: str
    url: str


def recent_additions(con: sqlite3.Connection, speaker: str | None, days: int = 30, today: date | None = None) -> str:
    """What's new (#105, #127): everything taught or published since the window's first month, whenever it was collected,
    and what updates collected in the window dated ahead; newest first, living prophets and apostles first and the
    Church's own publications last, a book in many parts as one line. Older talks only now collected: a count per source."""
    if speaker:
        slugs = speaker_slugs(con, [speaker])
        if isinstance(slugs, str):
            return slugs  # a mistyped slug isn't "nothing added"
        speaker = slugs[0]
    today = today or date.today()
    lock = hold_lock()
    if lock:
        lock.close()
    out = [last_update(lock is None)]
    if note := conference_note(con, today):
        out.append(note)
    if progress := citation_progress(con):
        out.append(f"{progress}.")
    start, since, now = today - timedelta(days=days), taught_since(today, days), str(today)
    rows: dict[str, list] = {}  # by link, so a joint talk shows once, ranked by its highest speaker
    for slug, name, when, src, title, url in con.execute(
        # What updates collected in the window, then what the library holds dated since its first month up to today
        # (a magazine issue is collected about two months early); a date of a year alone only counts if collected.
        """SELECT speaker, name, date, source, title, url FROM added WHERE date(at) >= :start AND (:speaker IS NULL OR speaker = :speaker)
           UNION ALL SELECT DISTINCT speaker, name, date, source, title, url FROM passages WHERE length(date) >= 7
           AND substr(date, 1, 7) >= :since AND date <= :now AND source <> 'General Handbook' AND (:speaker IS NULL OR speaker = :speaker)""",
        {"start": str(start), "speaker": speaker, "since": since, "now": now},
    ):
        rows.setdefault(url, []).append((0 if slug in LIVING else 1 if level(slug) < 2 else 2, name, when, src, title))
    items = [Item(min(r[0] for r in rs), *rs[0][1:4], rs[-1][4], url) for url, rs in rows.items()]  # the latest title: a Handbook chapter read again shows as updated
    if not items:
        return "\n".join(out + [f"Nothing added in the last {days} days."])
    # The Handbook is dated by the month a chapter's wording was first seen, so a reread looks new: it's only "collected".
    handbook = [i for i in items if i.source == "General Handbook"]
    new = sorted((i for i in items if i.source != "General Handbook" and i.when[:7] >= since), key=lambda i: i.when, reverse=True)
    older = Counter(i.source for i in items if i.source != "General Handbook" and i.when[:7] < since)
    groups: dict[str, list[list[Item]]] = {}  # each entry one talk, or the parts of one book
    books: dict[str, list[Item]] = {}
    rank: dict[str, int] = {"General Handbook": 2}
    for i in new:
        name = "Living prophets and apostles" if i.rank == 0 else i.source
        rank[name] = min(rank.get(name, 3), i.rank)
        book = "/".join(talk_id(i.url).split("/")[:2]) if i.source in BOOKS else i.url  # manual/come-follow-me-…-2027
        if book not in books:
            groups.setdefault(name, []).append(books.setdefault(book, []))
        books[book].append(i)
    each = {g: 3 * WHATS_NEW_EACH if g == "Living prophets and apostles" else WHATS_NEW_EACH for g in groups}  # a conference's apostles together
    if new:
        ahead = sum(i.when > now for i in new)
        counts = ", ".join(f"{n:,} {src}" for src, n in Counter(i.source for i in new).most_common())
        out.append(f"{len(new):,} taught or published since {start:%B %Y}{f' ({ahead:,} of them dated ahead)' if ahead else ''}: {counts}.")
        if any(len(g) > each[k] for k, g in groups.items()):  # a big update (#64): a sample of each, not all of them
            out.append(f"Up to {WHATS_NEW_EACH} of each group are listed ({3 * WHATS_NEW_EACH} for living prophets and apostles), newest first. For more, ask about one speaker or fewer days, "
                       "or use list_talks for a speaker's or a source's full list.")
    if handbook:
        changed = sum(i.title.endswith("(updated)") for i in handbook)
        groups["General Handbook"], each["General Handbook"] = [], 0
        handbook_line = (f"- General Handbook: its current text was collected, {len(handbook)} chapter{'' if len(handbook) == 1 else 's'}"
                         f"{f', {changed} of them changed' if changed else ''} · {CHURCH}/study/manual/general-handbook?lang=eng")
    for group in sorted(groups, key=rank.get):
        out.append(f"\n{group}:")
        if group == "General Handbook":
            out.append(handbook_line)
        for entry in groups[group][:each[group]]:
            first, ahead = entry[0], " (dated ahead)" if min(i.when for i in entry) > now else ""
            if len(entry) == 1:
                out.append(f"- {named(first.name)}, {first.when}{ahead}, {first.source}: {first.title} · Talk ID: {talk_id(first.url)} · {first.url}")
            else:
                common = os.path.commonprefix([i.title for i in entry])
                label = common[:common.rfind(", ")] if ", " in common else f"{first.source} ({named(first.name)})"
                book = "/".join(talk_id(first.url).split("/")[:2])
                out.append(f"- {label}: {len(entry)} parts, {entry[-1].when} to {first.when}{ahead} · {CHURCH}/study/{book}?lang=eng")
    if older:
        out.append(f"\nOlder talks and articles also collected in the last {days} days, taught or published before {start:%B %Y} "
                   "(read again, or from a source newly added to the library); not listed:")
        out += [f"- {src}: {n:,}" for src, n in older.most_common()]
    return "\n".join(out)


def require_keys(app, keys: list[str]):
    """The app, answering only requests that carry "Authorization: Bearer <one of keys>" (one key per invitee, #16).
    Anything else gets 401. Non-HTTP messages (the server's own startup and shutdown) pass straight through."""
    expected = [f"Bearer {k}".encode() for k in keys]

    async def guarded(scope, receive, send):
        if scope["type"] == "http":
            sent = dict(scope["headers"]).get(b"authorization", b"")
            if not any(hmac.compare_digest(sent, e) for e in expected):  # same time for near and far misses
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"www-authenticate", b"Bearer"), (b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"Missing or wrong key."})
                return
            if scope["method"] == "POST":  # read the body once to log the call, then hand the same body on
                body, more = b"", True
                while more:
                    message = await receive()
                    body, more = body + message.get("body", b""), message.get("more_body", False)
                try:
                    line = called(body)
                except Exception:  # deeply nested JSON (RecursionError) or anything odd: the request still goes through
                    line = f"unloggable request ({len(body)} bytes)"
                logging.getLogger("uvicorn.error").info(line)
                messages = [{"type": "http.request", "body": body, "more_body": False}]
                async def replay():
                    return messages.pop() if messages else await receive()
                await app(scope, replay, send)
                return
        await app(scope, receive, send)
    return guarded


def called(body: bytes) -> str:
    """One log line for an MCP request: each tool call's name and arguments (cut short), or the method's name.
    Never the key: that travels in a header, not in the body. Non-printable characters are escaped, so a name with a
    line break in it can't write a fake line into the log."""
    try:
        sent = json.loads(body)
    except ValueError:
        return f"unreadable request ({len(body)} bytes)"
    line = "; ".join(
        f"{m['params'].get('name')} {json.dumps(m['params'].get('arguments', {}), ensure_ascii=False)[:200]}"
        if m.get("method") == "tools/call" and isinstance(m.get("params"), dict) else str(m.get("method", "reply"))
        for m in (sent if isinstance(sent, list) else [sent]) if isinstance(m, dict)) or "empty request"
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in line[:500])


CONFERENCE_TRIED = DB.with_suffix(".conference")  # touched when the server starts a light conference retry
CONFERENCE_RETRY_DAYS = 14  # its text came on the Tuesday in Oct 2026 (#102); by two weeks on, something else is wrong


def conference_weekend(today: date) -> tuple[str, date]:
    """The latest General Conference whose Saturday is today or earlier: the month the library dates its talks by
    ("2026-10", even when its Saturday is the 30th or 31st before) and its Sunday, the first Sunday of April or October."""
    for year in (today.year, today.year - 1):
        for month in (10, 4):
            first = date(year, month, 1)
            sunday = first + timedelta(days=(6 - first.weekday()) % 7)
            if sunday - timedelta(days=1) <= today:
                return f"{year}-{month:02}", sunday
    raise AssertionError("unreachable: last year's October is always before today")


def conference_pending(con: sqlite3.Connection, today: date) -> tuple[str, date, int] | None:
    """conference_weekend(today) and how many of its talks are in, while it's within CONFERENCE_RETRY_DAYS of its Sunday
    and not all in. All in: as many talks with their text as the fewest of the earlier conferences since EVERYONE_FROM
    (32 to 39 from April 2021 to October 2026). A table of contents can't tell instead: it also lists sessions and
    sustainings, which are never saved."""
    month, sunday = conference_weekend(today)
    if today > sunday + timedelta(days=CONFERENCE_RETRY_DAYS):
        return None
    # A talk's text, not a summary: fetch.conference() saves a speaker's talk whatever its length.
    counts = dict(con.execute(
        """SELECT date, COUNT(*) FROM (SELECT date FROM passages WHERE source = 'General Conference' AND date >= ? GROUP BY url
           HAVING SUM(length(text) - length(replace(text, ' ', '')) + 1) >= ?) GROUP BY date""", (EVERYONE_FROM, fetch.MIN_WORDS)))
    have = counts.pop(month, 0)
    earlier = [n for m, n in counts.items() if m < month]
    return None if have and have >= min(earlier, default=1) else (month, sunday, have)


def conference_update(today: date, sunday: date, checked: date | None, tried: date | None) -> str | None:
    """For a conference not all in yet (#105): from its Wednesday, at most one try a day (tried: the last, full or light)
    until CONFERENCE_RETRY_DAYS after its Sunday. "full" if neither a full update nor a try has run since that Wednesday,
    else "conference", a light retry."""
    wednesday = sunday + timedelta(days=3)
    if not wednesday <= today <= sunday + timedelta(days=CONFERENCE_RETRY_DAYS) or (tried and tried >= today):
        return None
    if (checked is None or checked < wednesday) and (tried is None or tried < wednesday):
        return "full"  # once: if it fails, the light retry carries on, and the weekly rule retries in full
    return "conference"


def keep_updated():
    """Check at startup and then once a day, so a client left open for weeks still gets new talks."""
    while True:
        try:
            update_if_stale()
        except Exception as e:  # a locked database or a moved Python must not stop the daily check for good
            print(f"prophets: update check failed ({e!r}); trying again tomorrow", file=sys.stderr)
        time.sleep(24 * HOUR)


def update_if_stale(today: date | None = None):
    """Fetch new talks in the background when there's no finished full check from the last week (or none at all),
    or right away when saved talks still need their one-time re-read for footnotes and citations. After General
    Conference, follow conference_update until its talks are in. Between those, fill in any missing meanings (an update
    that couldn't download the model, say), which needs no other download."""
    today = today or date.today()
    with closing(sqlite3.connect(DB)) as db:
        try:
            pending = conference_pending(db, today)
        except sqlite3.OperationalError:  # no passages table yet: a new install, which updates anyway
            pending = None
        upgraded = db.execute("PRAGMA user_version").fetchone()[0] >= VERSION
        try:
            unfilled = any(
                db.execute(f"SELECT 1 FROM {t} WHERE rowid NOT IN (SELECT id FROM meanings WHERE tbl = '{t}') LIMIT 1").fetchone()
                for t in ("passages", "verses")
            )
            unfilled = unfilled or fetch.meaning_model(db) not in (None, fetch.MEANING_MODEL)  # another model's: remake them all
        except sqlite3.OperationalError:  # no such table: a new install, or an index from before meanings or their record
            unfilled = True
    stale = not (upgraded and CHECKED.exists() and time.time() - CHECKED.stat().st_mtime < UPDATE_EVERY)
    after = pending and not stale and conference_update(today, pending[1], marker_day(CHECKED), marker_day(CONFERENCE_TRIED))
    stale = stale or after == "full"
    if not stale and not after and not unfilled:
        return
    lock = hold_lock()
    if lock is None:
        return  # an update is already running
    # fetch.py takes the lock for itself; if several starting servers each launch one, all but one exit at once.
    lock.close()
    if after or (pending and stale and today >= pending[1] + timedelta(days=3)):
        CONFERENCE_TRIED.touch()  # a conference try started today, full or light: a restarted server waits for tomorrow
    # Own session and log file: stdin/stdout belong to the MCP client, and the update should outlive this server.
    # Appended, so a later server can't wipe the log of the update that's running.
    log = open(DB.with_name("prophets-update.log"), "a")
    subprocess.Popen(
        [sys.executable, "-u", str(Path(__file__).with_name("fetch.py")), *([] if stale else ["--conference"] if after else ["--meanings"])],  # -u: unbuffered, so the log shows each talk as it's saved
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
    )
    log.close()  # the update has its own copy


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--speaker", help="e.g. dallin-h-oaks; leave out to cover everyone")
    parser.add_argument("--http", action="store_true", help="serve streamable HTTP on $PORT (default 8000) instead of stdio")
    args = parser.parse_args()
    speaker = args.speaker
    if speaker and speaker not in SPEAKERS:
        sys.exit(f"Unknown speaker '{speaker}'. Choose from: {', '.join(SPEAKERS)}")
    threading.Thread(target=keep_updated, daemon=True).start()  # daemon: never keeps the server alive after the client quits
    con = connect()  # creates an empty index on first run; the update fills it while the server answers
    scripture_note = f"It also looks up and searches the standard works (search_scriptures, get_verses). {QUOTE_VERSES}"

    if speaker:
        name = SPEAKERS[speaker]
        mcp = MCPServer(name, instructions=f"Searches the General Conference talks, devotionals, magazine articles and BYU speeches of {name}, {CALLINGS[speaker]}. {CITE} {scripture_note}")

        @mcp.tool(description=f"Search {name}'s General Conference talks, devotionals, magazine articles and BYU speeches. Returns passages in the speaker's own words, each with title, date and source link. {FILTERS} {CITE}")
        def search(query: str = "", limit: int = 8, from_date: str | None = None, to_date: str | None = None, sources: list[str] | None = None, cites: str | None = None, over_time: bool = False) -> str:
            return search_passages(con, query, [speaker], max(1, min(limit, 20)), sources, from_date, to_date, cites, over_time)

        @mcp.tool(description=f"List {name}'s talks and speeches, newest first, each with its talk ID for get_talk. Optional from_date and to_date (inclusive; 2026-10 is that month's General Conference) and sources narrow it.")
        def list_talks(from_date: str | None = None, to_date: str | None = None, sources: list[str] | None = None) -> str:
            return list_sources(con, speaker, sources, from_date, to_date)

        @mcp.tool(description=f"Show {name}'s talks and articles taught or published in the last `days` days, whenever collected, and newly collected ones dated ahead, and when the last update ran; older ones only now collected are counted.")
        def whats_new(days: int = 30) -> str:
            return recent_additions(con, speaker, max(1, min(days, 365)))

    else:
        coverage = (f"talks by the First Presidency, the Quorum of the Twelve Apostles, apostles who died since 2021 (and, from 2000 on, those who served since 2000), and the Relief Society, "
                    f"Young Women and Primary general presidencies, plus every General Conference talk since {EVERYONE_SINCE} and those "
                    f"speakers' BYU speeches, some of BYU's most-viewed speeches by other Church leaders and BYU faculty, the Church's Gospel Topics essays, the four volumes of Saints, the Church's history, the General Handbook, the Bible Dictionary, the Come, Follow Me manuals for 2024 to 2027, the Teachings of Presidents of the Church books, James E. Talmage's Jesus the Christ, and the proclamations of the First Presidency and the Twelve")
        mcp = MCPServer("The Prophets", instructions=f"{GOSPEL} {ANSWER} It searches {coverage}. {CITE} {scripture_note}")

        @mcp.tool(description=f"Use for any gospel question, before answering. Search {coverage}. Results come highest authority first. Optionally limit to speakers: a list of names (\"Dallin H. Oaks\") or slugs; no need to call list_speakers first. {FILTERS} {CITE}")
        def search(query: str = "", speakers: list[str] | None = None, limit: int = 8, from_date: str | None = None, to_date: str | None = None, sources: list[str] | None = None, cites: str | None = None, over_time: bool = False) -> str:
            return search_passages(con, query, speakers, max(1, min(limit, 20)), sources, from_date, to_date, cites, over_time)

        @mcp.tool(description="Use to draw parallels for a gospel question. Given one passage (its Talk ID and ¶ number from search or get_talk), find up to 6 passages from other talks that say much the same thing in other words, across speakers, sources and decades: at most one per talk, the closest of each kind of source included, closest first. Optional sources narrows them, e.g. [\"Saints\"] for the history behind a teaching. With over_time true, a trace from the passage instead, as search's over_time gives. "
                                 "Or, instead of a passage, give reference, one verse like \"1 Nephi 3:7\", for its gospel parallels in scripture: first every cross-reference the Church put in its footnotes, then up to 5 related verses found by meaning, each kind labelled.")
        def related(talk: str = "", paragraph: int | None = None, limit: int = 6, sources: list[str] | None = None, reference: str = "", over_time: bool = False) -> str:
            if reference:
                return verse_parallels(con, reference)
            if not talk or paragraph is None:
                return 'Give a passage (its Talk ID and ¶ number) or a verse (reference, like "1 Nephi 3:7").'
            return related_passages(con, talk, paragraph, max(1, min(limit, 12)), sources, over_time)

        @mcp.tool(description=f"List every speaker with the slug to pass to search and how many talks each has: the leaders whose talks are all collected, with their callings; the First Presidency and the Twelve together, for their proclamations; the other General Conference speakers since {EVERYONE_SINCE}; Presidents of the Church with a Teachings of Presidents of the Church book; James E. Talmage, for Jesus the Christ; speakers of popular BYU speeches; and the Church itself, for its Gospel Topics essays, Saints, the General Handbook, the Bible Dictionary and Come, Follow Me.")
        def list_speakers() -> str:
            return speaker_list(con)

        @mcp.tool(description="Use for a gospel question about one speaker's talks or one conference. List talks and speeches, newest first, each with its talk ID for get_talk: one speaker's (a name or slug), or everyone's in a date range, such as a General Conference (from_date and to_date 2026-10, sources General Conference), listed in the order given. Optional sources narrow it. At most 250 at a time. For this week's Come, Follow Me lesson, "
                                 "use sources Come, Follow Me with from_date six days before today and to_date today: a lesson is dated by its week's first day.")
        def list_talks(speaker: str | None = None, from_date: str | None = None, to_date: str | None = None, sources: list[str] | None = None) -> str:
            return list_sources(con, speaker, sources, from_date, to_date)

        @mcp.tool(description="Use for what's new from Church leaders. Show the talks and articles taught or published in the last `days` days, whenever collected, and newly collected ones dated ahead (next month's magazine), living prophets and apostles first, and when the last update ran; older ones only now collected are counted. After General Conference, it says when its talks are expected. Optionally limit to one speaker, by name or slug.")
        def whats_new(days: int = 30, speaker: str | None = None) -> str:
            return recent_additions(con, speaker, max(1, min(days, 365)))

    @mcp.tool(description=f"Use to read around a quote for a gospel question. Read a talk's full text as numbered paragraphs (¶1, ¶2…). Pass a Talk ID from search, list_talks or whats_new, or the talk's Source link. Optionally pass start and end paragraph numbers. To read around several quotes, use one call: talks separated by semicolons, each with its paragraphs, like \"general-conference/2026/04/15gilbert 3-6; general-conference/2025/10/47eyring 10-12\". A call returns about {WORDS_PER_CALL:,} words at most; follow the note at the end to read on. {CITE}")
    def get_talk(talk: str, start: int | None = None, end: int | None = None) -> str:
        return read_talks(con, talk, start, end, speaker)

    @mcp.tool(description=f"Use for any gospel question that scripture speaks to. Search the standard works (Old Testament, New Testament, Book of Mormon, Doctrine and Covenants, Pearl of Great Price) for verses about a topic. Optionally limit to one volume: ot, nt, bofm, dc-testament or pgp. {QUOTE_VERSES}")
    def search_scriptures(query: str, volume: str | None = None, limit: int = 8) -> str:
        return search_verses(con, query, volume, max(1, min(limit, 20)))

    @mcp.tool(description=f'Get the exact text of a scripture reference, like "Moroni 10:4-5", "D&C 121:7-8", "1 Nephi 3:7" or "Alma 32" (a whole chapter). To study a verse, ask for it alone (or up to 5 verses in a row): you get the links in its verse footnotes, related verses, who taught from it with counts and its most-quoted phrases, and up to 4 citing passages in full. To fetch wording, get every reference you need in one call, separated by semicolons: "Moroni 10:4-5; D&C 121:7-8; Alma 32:21"; each then gets its text, the links in its verse footnotes and a citation count only. 6 or more verses, or a whole chapter, get the text and how many talks cite each verse. Optional context (0-10) adds that many verses before and after, within the chapter, as text only; the asked-for verse numbers are then bold, only to tell them apart, so leave the bold out of quotes, and cite a context verse by its own number in the same chapter. Citations come from scripture links and references in talks and their footnotes; a verse quoted without a reference is not counted. {QUOTE_VERSES}')
    def get_verses(reference: str, context: int = 0) -> str:
        return lookup_references(con, reference, max(0, min(context, 10)), speaker)

    if args.http:
        # Stateless: any request can land on a freshly restarted machine without losing a session.
        keys = os.environ.get("PROPHETS_TOKENS", "").split()
        if not keys:  # invite-only (#13): never serve every tool to anyone who finds the address
            sys.exit("--http needs PROPHETS_TOKENS: one or more keys, separated by spaces, one per invitee.")
        import uvicorn  # installed with mcp
        app = require_keys(mcp.streamable_http_app(stateless_http=True, host="0.0.0.0"), keys)
        logs = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
        for form in logs["formatters"].values():  # a time on every line, so a call can be matched to a question
            form["fmt"], form["datefmt"] = "%(asctime)s " + form["fmt"], "%Y-%m-%d %H:%M:%S"
        uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)), log_config=logs)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
