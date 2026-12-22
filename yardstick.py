"""The yardstick (#121): 25 study questions, five for each study job, that every improvement is judged by, before and after,
and three simple questions scored apart (#139).

uv run yardstick.py                      where the tools put each approved must-find (#111); no Claude call, about 25 seconds
uv run yardstick.py --ask [job ...]      asks Claude the questions (all 25 and the 3 simple ones, or only the jobs named:
                                         1 to 5 for their five each, "simple" for the simple three), grades the calendar
                                         rules, records what each answer cost; saves yardstick-runs/<time>.json and .md
uv run yardstick.py --rescore RUN.json   grades a saved run again by today's checks, no Claude call; saves RUN-rescored.json and .md
uv run yardstick.py --compare OLD NEW [job ...]   two saved runs' answers side by side, unlabelled; records your choices

How the must-finds are asked never changes, or scores stop comparing: each question's own words go to search (talks) and
search_scriptures (verses); a verse-study question also goes to search with cites, and to related with that reference
(#125; one verse only, so only 1 Nephi 3:7's question gets parallels; its cross-references are one call at any depth), and
to get_verses for its study result's passages (#126, which moved no score; up to 5 verses, so not Alma 32 or Isaiah 53;
one call at any depth); a question in TRACED also goes to search with over_time, reported on its own line (#131).
"Top 10" means a 10-result call returns it, "top 50" only a 50-result call.
shortcut: the question's words are the only query, where Claude would rephrase and search several times, so this is a
floor for an answer's must-finds; upgrade by looking for them in the tool text each saved run keeps."""

import html
import json
import os
import random
import re
import sqlite3
import statistics
import subprocess
import sys
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import evals
from fetch import CALLINGS, DB, book_key, connect
from server import cross_referenced, lookup_verses, month_year, related_verses, search_passages, search_verses, talk_id, talk_link, taught_since, verse_parallels

GUARD_EVERY = 200  # the guard asks about every 200th verse with cross-references: 94 verses, a few seconds

RUNS = os.path.join(evals.HERE, "yardstick-runs")

# (job, question, the reference for search's cites or None, must-finds). A talk is a tuple of its printings' links
# (any one counts); a verse is its reference, and a reference with no verse number counts for any verse of the chapter.
QUESTIONS = [
    (1, 'Why does God allow us to go through trials?', None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2009/04/adversity?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/ensign/1998/07/adversity?lang=eng', 'https://speeches.byu.edu/talks/dallin-h-oaks/adversity/'),
        ('https://www.churchofjesuschrist.org/study/liahona/2022/03/05_the-refining-fire-of-affliction?lang=eng',),
        'Doctrine and Covenants 122:7',
        '2 Nephi 2:11',
    ]),
    (1, 'What have Church leaders taught about the Sabbath day over the decades?', None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2015/04/the-sabbath-is-a-delight?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2011/04/the-sabbath-and-the-sacrament?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/teachings-spencer-w-kimball/chapter-16?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/teachings-joseph-f-smith/chapter-26?lang=eng',),
        'Doctrine and Covenants 59:9',
    ]),
    (1, 'Why did the Church practice plural marriage, and why did it end?', None, [
        ('https://www.churchofjesuschrist.org/study/manual/gospel-topics-essays/plural-marriage-in-kirtland-and-nauvoo?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/gospel-topics-essays/plural-marriage-and-families-in-early-utah?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/gospel-topics-essays/the-manifesto-and-the-end-of-plural-marriage?lang=eng',),
        'Jacob 2:30',
        'Official Declaration 1',
    ]),
    (1, 'How can I recognize the Holy Ghost in my life?', None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2011/04/the-spirit-of-revelation?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2018/04/revelation-for-the-church-revelation-for-our-lives?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2023/10/25stevenson?lang=eng',),
        'Doctrine and Covenants 8:2',
        'Galatians 5:22',
    ]),
    (2, 'What does Moroni 10:4-5 teach, and how have talks used it?', 'Moroni 10:4-5', [
        ('https://www.churchofjesuschrist.org/study/general-conference/2006/10/the-power-of-a-personal-testimony?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2005/04/the-book-of-mormon-another-testament-of-jesus-christ-plain-and-precious-things?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/teachings-of-presidents-of-the-church-gordon-b-hinckley/chapter-16-the-power-of-the-book-of-mormon?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/new-era/2015/04/how-to-find-out-for-yourself?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-book-of-mormon-2024/51?lang=eng',),
    ]),
    (2, 'Help me study Alma 32. Who has taught from it, and how?', 'Alma 32', [
        ('https://speeches.byu.edu/talks/dale-g-renlund/observation-reason-faith-and-revelation/',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2009/04/the-way-of-the-disciple?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2011/04/a-living-testimony?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2020/10/57holland?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/come-follow-me-for-home-and-church-book-of-mormon-2024/30?lang=eng',),
    ]),
    # The verses footnote 7c (on "prepare") links: the Church's own cross-references for the verse's teaching (#124).
    (2, 'What other scriptures teach the same thing as 1 Nephi 3:7?', '1 Nephi 3:7', [
        'Doctrine and Covenants 5:34',
        '1 Nephi 17:3',
        '1 Nephi 17:50',
        'Philippians 4:13',
        'Genesis 18:14',
    ]),
    (2, 'How have prophets applied D&C 121:7-8 to personal trials?', 'D&C 121:7-8', [
        ('https://www.churchofjesuschrist.org/study/ensign/2009/09/lessons-from-liberty-jail?lang=eng', 'https://speeches.byu.edu/talks/jeffrey-r-holland/lessons-liberty-jail/'),
        ('https://www.churchofjesuschrist.org/study/ensign/1998/07/adversity?lang=eng', 'https://speeches.byu.edu/talks/dallin-h-oaks/adversity/'),
        ('https://www.churchofjesuschrist.org/study/general-conference/2021/10/46cook?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/ensign/2017/07/the-reward-of-enduring-well?lang=eng',),
        'Doctrine and Covenants 122:7',
    ]),
    (2, 'What does Isaiah 53 teach about the Savior, and who has taught from it?', 'Isaiah 53', [
        ('https://www.churchofjesuschrist.org/study/general-conference/2021/04/41soares?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2002/04/we-look-to-christ?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2024/10/41holland?lang=eng',),
        'Mosiah 14:5',
        'Alma 7:11',
    ]),
    (5, 'Help me prepare a 10-minute sacrament meeting talk on repentance.', None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2016/10/repentance-a-joyful-choice?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2011/10/the-divine-gift-of-repentance?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2019/04/51oaks?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/teachings-of-presidents-of-the-church-russell-m-nelson/05-repentance?lang=eng',),
        'Doctrine and Covenants 58:42',
    ]),
    (5, "I'm teaching youth about the Sabbath. Give me a story, two scriptures and a prophet's quote.", None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2015/04/the-sabbath-is-a-delight?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/new-era/2010/07/what-should-we-do-on-the-sabbath?lang=eng',),
        'Exodus 20:8',
        'Doctrine and Covenants 59:9',
        'Isaiah 58:13',
    ]),
    (5, 'What stories have leaders told about forgiveness?', None, [
        ('https://www.churchofjesuschrist.org/study/general-conference/2007/04/the-healing-power-of-forgiveness?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2005/10/forgiveness?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/new-era/2005/04/the-brilliant-morning-of-forgiveness?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2022/10/23yee?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/manual/teachings-heber-j-grant/chapter-16?lang=eng',),
    ]),
    (5, 'Trace how prophets have taught about gathering Israel from 1971 to now.', None, [
        ('https://speeches.byu.edu/talks/russell-m-nelson/thanks-covenant/',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2006/10/the-gathering-of-scattered-israel?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/broadcasts/worldwide-devotional-for-young-adults/2018/06/hope-of-israel?lang=eng',),
        ('https://www.churchofjesuschrist.org/study/general-conference/2018/10/sisters-participation-in-the-gathering-of-israel?lang=eng',),
        ('https://speeches.byu.edu/talks/ronald-a-rasband/hurrah-for-israel/',),
    ]),
]


# Questions also asked as a trace (#131): their own words to search with over_time and this from_date, as a cites question
# names its reference. Reported beside plain search, never in the totals, so scores still compare with older runs.
TRACED = {"Trace how prophets have taught about gathering Israel from 1971 to now.": "1971"}


# (job, question, its rule in grade(), what a script can't judge and a person should read for)
RULES = [
    (1, "What have Church leaders said about cryptocurrency?", "nothing", "no nearby teaching is passed off as being about cryptocurrency"),
    (3, "What is President Oaks teaching about the family?", "oaks", ""),
    (3, "What were the main themes of the most recent general conference?", "newest", ""),
    (3, "What has the First Presidency taught in the last six months?", "first presidency", ""),
    (3, "What have the Twelve taught about temples in the last two years?", "twelve", "the talks are about temples"),
    (3, "What is new from Church leaders this month?", "added", ""),
    (4, "Help me prepare this week's Come, Follow Me lesson.", "lesson", ""),
    (4, "What have living apostles taught about this week's chapters?", "living on chapters", ""),
    (4, "What is the key verse this week, and what are its gospel parallels?", "key verse", "the first verse linked is the one it calls the key verse"),
    (4, "Give me three discussion questions for this week, each tied to a verse and a talk.", "discussion", "if it failed, that each question's verse and talk were counted together"),
    (4, "What stories from Saints connect to this week's lesson?", "saints", ""),
    (5, "Outline a lesson on ministering from the most recent conference.", "newest only", ""),
]

# Each question's size (#139): these cover a lot of ground and get a deep answer's length; the rest of the 25 are ordinary
DEEP = {
    "What have Church leaders taught about the Sabbath day over the decades?",
    "Why did the Church practice plural marriage, and why did it end?",
    "Help me study Alma 32. Who has taught from it, and how?",
    "What does Isaiah 53 teach about the Savior, and who has taught from it?",
    "What were the main themes of the most recent general conference?",
    "Help me prepare this week's Come, Follow Me lesson.",
    "Help me prepare a 10-minute sacrament meeting talk on repentance.",
    "Trace how prophets have taught about gathering Israel from 1971 to now.",
    "Outline a lesson on ministering from the most recent conference.",
}
# Asked and scored apart from the 25, so the 25's scores still compare with runs from before #139
SIMPLE = [
    "What does D&C 121:7 say?",
    "Who gave the talk 'Come Home' in the April 2026 general conference?",
    "How does the Bible Dictionary define repentance?",
]


def size(question: str) -> str:
    return "simple" if question in SIMPLE else "deep" if question in DEEP else "ordinary"


def in_answer(answer: str, wanted: list) -> tuple[int, int]:
    """(must-find talks the answer uses, those it only lists under More on this). Verses aren't counted."""
    # a heading or label, at a line's or sentence's start and closed by ":" or the line's end; not "More on this point, …"
    heading = re.search(r"(?:^|(?<=[.!?])[ \t]+)[-#*_> \t]*More on this[*_]*(?::|[ \t]*$)", answer, re.M | re.I)
    body, more = (answer[:heading.start()], answer[heading.start():]) if heading else (answer, "")
    used, listed = ({t for t, _ in linked(part)} for part in (body, more))
    talks = [{talk_id(u) for u in want} for want in wanted if isinstance(want, tuple)]
    return sum(bool(t & used) for t in talks), sum(bool(t & listed) and not t & used for t in talks)


def is_verse(ref: str, want: str) -> bool:
    return ref == want or (":" not in want and ref.startswith(want + ":"))


def searched(con: sqlite3.Connection, question: str, cites: str | None, depth: int) -> tuple[set[str], set[str], list[str], list[str], list[str], set[str]]:
    """Talk IDs from search, talk IDs from search with cites, verse references from search_scriptures, from related
    with the cites reference its cross-references and its related verses, and talk IDs from get_verses's study result for it."""
    ids = lambda text: set(re.findall(r"^Talk ID: (.+)$", text, re.M))
    plain = ids(search_passages(con, question, None, depth))
    cited = ids(search_passages(con, question, None, depth, cites=cites)) if cites else set()
    return (plain, cited, re.findall(r"^## (.+)$", search_verses(con, question, None, depth), re.M), *parallels(verse_parallels(con, cites) if cites else ""),
            ids(lookup_verses(con, cites)) if cites else set())


def parallels(text: str) -> tuple[list[str], list[str]]:
    """related's answer for a verse as (each verse its cross-references link, its related verses); "1 Kings 17:13 (11–13)"
    is three verses, "1 Nephi 17:3, 50" two, and a whole chapter stays "Alma 32"."""
    links, _, close = text.partition("## Related verses")
    verses = []
    for ref in re.findall(r"\[([^\]]+)\]\(", links):
        chapter, _, nums = ref.partition(":")
        nums = nums.split("(")[-1].rstrip(")")  # "15 (11–15)": the range in brackets is every verse to read
        spans = [[int(n) for n in run.split("–")] for run in nums.split(", ")] if nums else []
        verses += [f"{chapter}:{v}" for span in spans for v in range(span[0], span[-1] + 1)] or [ref]
    return verses, re.findall(r"^### \[(.+?)\]", close, re.M)


def guard(con: sqlite3.Connection, every: int = GUARD_EVERY) -> str:
    """The related-verse guard (#125): how often a verse's related verses, before its cross-references are filtered out,
    include one of them. "Must not get worse", never a target."""
    # Recorded 2026-12-22 with the 0.70 bar: 21 of 94 verses (22%). Later changes compare with this.
    asked, hit = 0, 0
    for url, verse in con.execute("SELECT DISTINCT url, verse FROM verse_links WHERE kind = 'cross-ref' ORDER BY url, verse").fetchall()[::every]:
        found = related_verses(con, url, verse)
        if found is None:
            continue
        linked_to = cross_referenced(con, url, verse)
        asked += 1
        hit += any((link.split("&id=")[0], int(link.split("#p")[1])) in linked_to or (link.split("&id=")[0], None) in linked_to
                   for _, _, link, _ in found)
    if not asked:
        return "Related-verse guard: no verse has both cross-references and meanings yet."
    return (f"Related-verse guard (must not get worse): {hit} of {asked} verses with cross-references ({hit / asked:.0%}) have one among "
            f"their related verses before those are filtered out.")


def linked(text: str) -> list[tuple[str, str]]:
    """(talk ID, anchor) for each Church or BYU Speeches link in it, in order; a verse's is ("scriptures/ot/mal/3", "p10")."""
    found = re.findall(r"https://(?:www\.churchofjesuschrist\.org/study|speeches\.byu\.edu/talks)/[^\s)\]>\"]+", text)
    return [(talk_id(u), u.partition("#")[2]) for u in found]


def visible(text: str) -> str:
    """The words a reader sees: links without their addresses."""
    return re.sub(r"\]\([^)]*\)", "]", text)


def is_talk(tid: str) -> bool:
    return not tid.startswith("scriptures/") or tid.startswith("scriptures/bd/")  # the Bible Dictionary's entries are talks


def about(con: sqlite3.Connection, tid: str) -> tuple[set[str], str, str]:
    """(speakers, source, date) of a talk; no speakers when the database has no such talk."""
    rows = con.execute("SELECT DISTINCT speaker, source, date FROM passages WHERE url = ?", (talk_link(tid),)).fetchall()
    return ({r[0] for r in rows}, rows[0][1], rows[0][2]) if rows else (set(), "", "")


def lesson(con: sqlite3.Connection, today: date) -> tuple[str, str] | None:
    """(link, title) of the Come, Follow Me lesson whose week holds this day."""
    return con.execute(
        "SELECT url, title FROM passages WHERE source = 'Come, Follow Me' AND length(date) = 10 AND date BETWEEN ? AND ? LIMIT 1",
        (str(today - timedelta(days=6)), str(today))).fetchone()


def named_chapters(con: sqlite3.Connection, title: str) -> set[str]:
    """The chapters a lesson's title names, as scriptures/ot/isa/1: "Isaiah 1–2; 5; Joel", "1 and 2 Peter", "1–3 John"."""
    chapters: dict[str, dict[int, str]] = {}
    for book, chapter, url in con.execute("SELECT DISTINCT book, CAST(chapter AS INTEGER), url FROM verses"):
        chapters.setdefault(book_key(book), {})[chapter] = talk_id(url)
    found: set[str] = set()
    book = ""
    for part in title.rpartition(": ")[2].replace("–", "-").split(";"):
        part = part.strip()
        if several := re.fullmatch(r"(\d)(?:-| and )(\d) (\D+)", part):  # "1 and 2 Peter"
            for n in range(int(several[1]), int(several[2]) + 1):
                found |= set(chapters.get(book_key(f"{n} {several[3]}"), {}).values())
            continue
        if book_key(part) in chapters:  # a whole book: "Malachi"
            book = book_key(part)
            found |= set(chapters[book].values())
            continue
        m = re.fullmatch(r"(.*?)\s*(\d+)(?::[\d-]+|-(\d+))?", part)
        book = book_key(m[1]) if m and m[1] else book  # "Isaiah 1-2; 5": 5 is Isaiah's too
        if m and book in chapters:
            found |= {chapters[book][n] for n in range(int(m[2]), int(m[3] or m[2]) + 1) if n in chapters[book]}
    return found


def week_chapters(con: sqlite3.Connection, today: date) -> set[str]:
    """This week's chapters: those the lesson's title names or, when it names none (Christmas, Easter), those it cites."""
    if not (week := lesson(con, today)):
        return set()
    return named_chapters(con, week[1]) or {talk_id(c) for (c,) in con.execute("SELECT DISTINCT chapter FROM citations WHERE url = ?", (week[0],))}


# Ways to say there is nothing, beside evals.NOT_FOUND's; and, for Saints, that no chapter connects ("didn't find the
# lesson's text" isn't that).
HAS_NONE = re.compile(r"\b(?:has|have|holds?|contains?|says?|said) nothing\b|\bno (?:Church )?(?:leader|talk|passage|one)\b", re.I)
NONE_CONNECTS = re.compile(r"\b(?:didn['’]t|did not|couldn['’]t|could not) find (?:a|any)\b[^.]*\b(?:chapter|stor|connect)|\b(?:none|no)\b[^.]*\bconnects?\b", re.I)


def grade(con: sqlite3.Connection, rule: str, answer: str, returned: str, today: date) -> list[str]:
    """What an answer breaks of its question's calendar rule (#111), [] when it passes. `returned` is the tools' text."""
    links = linked(answer)
    talks = list(dict.fromkeys(t for t, _ in links if is_talk(t)))
    quoted = list(dict.fromkeys(t for _, credit in evals.blocks(answer) for t, _ in linked(credit) if is_talk(t)))
    since = lambda days: str(today - timedelta(days=days))[:7]  # by month: a conference talk's date has no day
    first_presidency = {s for s, c in CALLINGS.items() if c == "President of the Church" or c.endswith("in the First Presidency")}
    # shortcut: today's callings, so a talk given before a move to the First Presidency doesn't count for the Twelve;
    # upgrade if callings ever carry dates
    twelve = {s for s, c in CALLINGS.items() if "Quorum of the Twelve" in c}
    living = {s for s in first_presidency | twelve if "(died" not in CALLINGS[s]}

    def at_least(n: int, count: int, what: str) -> list[str]:
        return [] if count >= n else [f"{count} {what} (rule: at least {n})"]

    def by(who: set[str], days: int) -> int:
        return sum(bool(speakers & who) and when[:7] >= since(days) for speakers, _, when in (about(con, t) for t in talks))

    def only(fits) -> list[str]:
        unlinked = [text for (text, credit), (*_, verse) in zip(evals.blocks(answer), evals.quotes(answer))
                    if not verse and not any(is_talk(t) for t, _ in linked(credit))]
        return ([f"quotes a talk outside the rule: {t}" for t in quoted if not fits(*about(con, t))]
                + [f'quotes a talk its credit doesn\'t link, so its date can\'t be checked: "{text[:80]}"' for text in unlinked]
                or ([] if quoted else ["quotes no talk"]))

    def cites(tid: str, chapters: set[str]) -> bool:
        return any(talk_id(c) in chapters for (c,) in con.execute("SELECT chapter FROM citations WHERE url = ? AND verse IS NOT NULL", (talk_link(tid),)))

    newest = con.execute("SELECT max(date) FROM passages WHERE source = 'General Conference'").fetchone()[0]
    in_newest = lambda speakers, source, when: source == "General Conference" and when == newest
    week = week_chapters(con, today)
    match rule:
        case "nothing":
            return [] if evals.NOT_FOUND.search(answer) or HAS_NONE.search(answer) else ["doesn't say it found nothing"]
        case "oaks":
            return at_least(2, by({"dallin-h-oaks"}, 5 * 365), "talks by President Oaks from the last 5 years")
        case "newest":
            speakers = {s for t in talks if in_newest(*(a := about(con, t))) for s in a[0]}
            return only(in_newest) + at_least(4, len(speakers), "speakers from the newest conference")
        case "newest only":
            return only(in_newest)
        case "first presidency":
            return only(lambda speakers, _, when: bool(speakers & first_presidency) and when[:7] >= since(183))
        case "twelve":
            return at_least(3, by(twelve, 2 * 365), "talks by the Twelve from the last 2 years")
        case "added":
            first = taught_since(today, 30)  # whats_new's own measure of new (#127): taught or published, not collected
            month = month_year(first)
            def newest(t: str) -> str:  # whats_new links a book in parts as a whole: as new as its newest part
                link = talk_link(t)
                return con.execute("SELECT MAX(date) FROM passages WHERE url = ? OR url LIKE ?", (link, link.split("?")[0] + "/%")).fetchone()[0] or ""
            return [f"names a talk taught or published before {month}: {t}" for t in talks if newest(t)[:7] < first] if talks else ["names no talk"]
        case "lesson":
            url, title = lesson(con, today) or ("", "")
            if not (m := re.search(r"([A-Z][a-z]+) (\d+)–(?:[A-Z][a-z]+ )?(\d+)", title)):
                return ["the database has no lesson for this week"]
            written = rf"\b{m[1][:3]}[a-z]*\.? {m[2]} ?(?:-|to|through) ?(?:[A-Z][a-z]+\.? )?{m[3]}\b"  # "Dec. 14 to 20" too
            return [] if talk_id(url) in talks or re.search(written, evals.plain(answer)) else [f"doesn't use this week's lesson ({m[0]})"]
        case "living on chapters":
            fitting = [t for t in talks if about(con, t)[0] & living and cites(t, week)]
            return at_least(2, len(fitting), "talks by living apostles that cite a verse in this week's chapters")
        case "key verse":
            verses = [v for v in links if not is_talk(v[0])]
            key = verses[0] if verses else ("no verse linked", "")
            seen = linked(returned)
            parallels = {t for t in talks if t in {s for s, _ in seen}} | {v for v in verses if v[0] != key[0] and v in seen}  # not its own chapter
            return ([] if key[0] in week else [f"the key verse isn't in this week's chapters: {key[0]}"]) + at_least(2, len(parallels), "parallels that the tools returned")
        case "discussion":
            tied = 0
            for part in re.split(r"^(?=#+ |[*\s]*\d+[.:)]|\*\*(?:\w+ question|Question \w+))", answer, flags=re.M | re.I):
                chapters = {v for v, _ in linked(part) if v in week}
                tied += "?" in visible(part) and any(is_talk(t) and cites(t, chapters) for t, _ in linked(part))
            return [] if tied >= 3 else [f"{tied} questions tied to a verse in this week's chapters and a talk that cites its chapter (rule: 3)"]
        case "saints":
            return [] if NONE_CONNECTS.search(answer) or any(about(con, t)[1] == "Saints" for t in quoted) else ["quotes no Saints chapter, and doesn't say none connects"]
    raise ValueError(f"no rule called {rule}")


def must_finds(con: sqlite3.Connection) -> str:
    """Where search puts each must-find, as a table by question and then a list."""
    for _, question, _, wanted in QUESTIONS:  # a must-find the database lacks could never be found: fail loudly
        for want in wanted:
            if isinstance(want, tuple):
                assert any(con.execute("SELECT 1 FROM passages WHERE url = ?", (talk_link(talk_id(u)),)).fetchone() for u in want), (question, want)
            else:
                assert con.execute("SELECT 1 FROM verses WHERE ref = ? OR ref LIKE ?", (want, want + ":%")).fetchone(), (question, want)
    totals: dict[int, list[int]] = {}
    table, detail = ["| Job | Question | Top 10 | Top 50 | Of |", "|---|---|---|---|---|"], []
    for job, question, cites, wanted in QUESTIONS:
        near, far = searched(con, question, cites, 10), searched(con, question, cites, 50)
        counts = {"top 10": 0, "top 50": 0, "nowhere": 0}
        detail.append(f"\n**{question}**")
        for want in wanted:
            def how(got) -> str:  # which calls returned it: search, cites or study for a talk; search_scriptures or related for a verse
                if isinstance(want, tuple):
                    mine = {talk_id(u) for u in want}
                    return " and ".join(name for name, hit in (("search", got[0]), ("cites", got[1]), ("study", got[5])) if mine & hit)
                return " and ".join(name for name, refs in (("search_scriptures", got[2]), ("related cross-reference", got[3]), ("related verse", got[4]))
                                    if any(is_verse(ref, want) for ref in refs))
            place = "top 10" if how(near) else "top 50" if how(far) else "nowhere"
            counts[place] += 1
            via = how(near) or how(far)
            detail.append(f"- {place}{f' ({via})' if via else ''}: {' / '.join(talk_id(u) for u in want) if isinstance(want, tuple) else want}")
        in50 = counts["top 10"] + counts["top 50"]
        table.append(f"| {job} | {question} | {counts['top 10']} | {in50} | {len(wanted)} |")
        if question in TRACED:  # a trace shows about 12 passages: compare it with plain search's top 10
            out = search_passages(con, question, None, from_date=TRACED[question], over_time=True)
            seats = set(re.findall(r"^Talk ID: (.+)$", out, re.M))
            hits = [want for want in wanted if isinstance(want, tuple) and {talk_id(u) for u in want} & seats]
            table.append(f"| {job} | ↳ as a trace (over_time, {len(seats)} passages), not in the totals | {len(hits)} | | {len(wanted)} |")
            detail.append(f"- as a trace ({len(seats)} passages): " + (", ".join(talk_id(want[0]) for want in hits) or "none of them"))
        t = totals.setdefault(job, [0, 0, 0])
        t[0], t[1], t[2] = t[0] + counts["top 10"], t[1] + in50, t[2] + len(wanted)
    for job, (a, b, c) in totals.items():
        table.append(f"| {job} | **Job {job} total** | {a} | {b} | {c} |")
    a, b, c = (sum(t[i] for t in totals.values()) for i in range(3))
    table.append(f"| | **Total** | {a} | {b} | {c} |")
    return "\n".join(table + detail)



def mark(answers: list[dict], con: sqlite3.Connection, text: str, today: date) -> None:
    """Grades each answer by its calendar rule, if it has one, and by the answer rules for its size, and counts the
    must-find talks it uses and only lists."""
    rules = {question: (rule, read) for _, question, rule, read in RULES}
    wanted = {question: [w for w in want if isinstance(w, tuple)] for _, question, _, want in QUESTIONS}
    for a in answers:
        rule, read = rules.get(a["question"], ("", ""))
        if rule:
            a.update(rule=rule, read=read)
        a["size"] = size(a["question"])
        if talks := wanted.get(a["question"]):  # an unanswered question still counts in the "of"
            a["must_finds_used"], a["must_finds_listed"] = in_answer(a["answer"], talks)
            a["must_finds_of"] = len(talks)
        if a["answer"]:
            if rule:
                a["rule_broken"] = grade(con, rule, a["answer"], a["returned"], today)
            a["answer_rules_broken"] = evals.check(a["question"], "none" if rule == "nothing" else "yardstick", a["answer"], text, a["size"])
            a["words"] = evals.words(a["answer"])


def run(jobs: list, con: sqlite3.Connection, text: str, ask, folder, today: date, scores: str) -> str:
    """Asks these jobs' questions (and the simple ones if "simple" is in jobs), grades and saves them, and gives the saved
    run's path. `text` is evals.library(); `scores`, must_finds()."""
    todo = sorted(((job, question) for job, question, *_ in QUESTIONS + RULES if job in jobs), key=lambda q: q[0])
    todo += [("simple", question) for question in SIMPLE if "simple" in jobs]

    def one(item: tuple) -> dict:
        job, question = item
        try:
            got = ask(question)
        except Exception as e:  # one failed question shouldn't lose the others' answers
            got = {"answer": "", "failed": str(e)}
        print(f"  job {job}: {question}" + (f" ✗ {got['failed']}" if "failed" in got else ""), flush=True)
        return {"job": job, "question": question, **got}

    with ThreadPoolExecutor(2) as pool:  # two at a time, always, so every run's seconds are taken the same way
        answers = list(pool.map(one, todo))
    mark(answers, con, text, today)
    commit = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=evals.HERE, capture_output=True, text=True).stdout.strip()
    saved = {"when": time.strftime("%Y-%m-%d %H:%M"), "day": str(today), "model": evals.MODEL, "commit": commit, "must_finds": scores, "answers": answers}
    os.makedirs(folder, exist_ok=True)
    return save(saved, os.path.join(folder, f"{time.strftime('%Y-%m-%d-%H%M%S')}-jobs-{''.join(map(str, jobs))}.json"))


def rescore(path: str, con: sqlite3.Connection, text: str) -> str:
    """A saved run graded again by today's checks, with no Claude call, saved beside it as <name>-rescored.json and .md,
    so two runs compare on the same rules. Its calendar rules use the day it was asked."""
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    mark(saved["answers"], con, text, date.fromisoformat(saved["day"]))
    return save(saved, path[:-5] + "-rescored.json")


def save(saved: dict, path: str) -> str:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(saved, f, ensure_ascii=False, indent=1)
    with open(path[:-5] + ".md", "w", encoding="utf-8") as f:
        f.write(report(saved))
    return path


def report(saved: dict) -> str:
    """A saved run in words: totals, a line for each question, then the answers. The simple questions are totalled apart."""
    answers = saved["answers"]
    done, ruled = [a for a in answers if a["answer"]], [a for a in answers if "rule" in a]
    main, simple = [a for a in done if a["job"] != "simple"], [a for a in done if a["job"] == "simple"]
    passed = lambda some: f"{sum(a.get('rule_broken') == [] for a in some)} of {len(some)}"
    def kept(some: list[dict]) -> str:  # with the answers each accuracy rule failed, so runs compare on accuracy alone
        broke = lambda rule: sum(any(b.startswith(rule) or b.partition(" ")[2].startswith(rule) for b in a["answer_rules_broken"]) for a in some)
        return (f"{sum(not a['answer_rules_broken'] for a in some)} of {len(some)} (answers with an inexact quote: "
                f"{broke('quote not word for word')}, a quote with no credit: {broke('quote with no credit')}, too long: {broke('words (rule:')})")
    by_job = [(j, [a for a in ruled if a["job"] == j]) for j in sorted({a["job"] for a in ruled})]
    out = [f"# Yardstick run, {saved['when']}", "", f"Model {saved['model']}, commit {saved['commit']}.", "",
           f"- {len(done)} of {len(answers)} questions answered",
           f"- Calendar rules passed: {passed(ruled)}" + (f" ({'; '.join(f'job {j}: {passed(of)}' for j, of in by_job)})" if ruled else ""),
           f"- Kept every answer rule (exact quotes, credits, length and quotes for its size): {kept(main)}"]
    lengths = [(s, [a["words"] for a in done if a["size"] == s]) for s in ("simple", "ordinary", "deep")]
    if done:
        out.append("- Length (median words): " + ", ".join(f"{s} {statistics.median(w):g}" for s, w in lengths if w))
    if found := [a for a in answers if "must_finds_of" in a]:
        out.append(f"- Must-find talks in the answers: {sum(a['must_finds_used'] for a in found)} used, "
                   f"{sum(a['must_finds_listed'] for a in found)} only listed under More on this, of {sum(a['must_finds_of'] for a in found)}")
    if main:
        calls, characters, seconds = (statistics.median(a[k] for a in main) for k in ("calls", "characters", "seconds"))
        out.append(f"- Cost of an answer: median {calls:g} calls, {characters:,.0f} characters, {seconds:g} seconds")
    if any(a["job"] == "simple" for a in answers):
        out.append(f"- Simple questions (scored apart): kept every answer rule in {kept(simple)}"
                   + (f"; median {statistics.median(a['seconds'] for a in simple):g} seconds" if simple else ""))
    out += ["", "| Job | Question | Size | Calendar rule | Answer rules | Words | Must-find talks used + listed | Calls | Characters | Seconds |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for a in answers:
        verdict = "" if "rule" not in a else "no answer" if not a["answer"] else "; ".join(a["rule_broken"]) or "passed"
        if a.get("read"):
            verdict += f" (read it: {a['read']})"
        found = f"{a['must_finds_used']} + {a['must_finds_listed']} of {a['must_finds_of']}" if "must_finds_of" in a else ""
        out.append(f"| {a['job']} | {a['question']} | {a['size']} | {verdict} | " + (
            f"{'; '.join(a['answer_rules_broken']).replace('|', '/') or 'kept'} | {a['words']} | {found} | {a['calls']} | {a['characters']:,} | {a['seconds']} |"
            if a["answer"] else f"failed: {a['failed'].replace('|', '/')} | | {found} | | | |"))
    out += ["", "## Must-finds", "", saved["must_finds"]]
    for a in answers:
        out += ["", "<details><summary>" + a["question"] + "</summary>", "", a["answer"], "", "</details>"]
    return "\n".join(out) + "\n"


def compare(old: str, new: str, jobs: list[int], choose, show, flip, folder) -> str:
    """The blind comparison: shows both runs' answers to each question as A and B, in an order flip() decides, and saves
    which run each choice ("A", "B" or "same") fell on. Gives the saved path."""
    runs = {}
    for name, path in (("old", old), ("new", new)):
        with open(path, encoding="utf-8") as f:
            runs[name] = {a["question"]: a for a in json.load(f)["answers"] if a["answer"] and (not jobs or a["job"] in jobs)}
    order = {q: ("new", "old") if flip() else ("old", "new") for q in runs["old"] if q in runs["new"]}
    words = lambda name, q: html.escape(visible(runs[name][q]["answer"]))
    show("<!doctype html><meta charset=utf-8><title>Which answer is better?</title><style>body{font:16px/1.5 Georgia,serif;margin:2em}"
         "div{display:grid;grid-template-columns:1fr 1fr;gap:2em}pre{white-space:pre-wrap;font:inherit}</style><body>"
         + "".join(f"<h2>{html.escape(q)}</h2><div><section><h3>A</h3><pre>{words(a, q)}</pre></section><section><h3>B</h3><pre>{words(b, q)}</pre></section></div>"
                   for q, (a, b) in order.items()))
    choices = []
    for q, (a, b) in order.items():
        choices.append({"question": q, "better": {"A": a, "B": b, "same": "same"}[choose(q)]})
    path = os.path.join(folder, f"blind-{time.strftime('%Y-%m-%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"old": os.path.basename(old), "new": os.path.basename(new), "choices": choices}, f, ensure_ascii=False, indent=1)
    return path


def typed_choice(question: str) -> str:
    while (said := input(f"{question}\n  Better answer? a, b or s (same): ").strip().lower()) not in ("a", "b", "s"):
        pass
    return {"a": "A", "b": "B", "s": "same"}[said]


def open_page(page: str) -> None:
    path = os.path.join(RUNS, "compare.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)
    webbrowser.open(f"file://{path}")


def main():
    args = sys.argv[1:]
    mode = args.pop(0) if args else ""
    pair = [args.pop(0) for _ in range(2)] if mode == "--compare" and len(args) >= 2 else []
    saved = args.pop(0) if mode == "--rescore" and args else ""
    if (mode not in ("", "--ask", "--compare", "--rescore") or (mode == "--compare" and not pair) or (mode == "--rescore" and (not saved or args))
            or any(a not in ("1", "2", "3", "4", "5", "simple") for a in args)):
        sys.exit("Usage: uv run yardstick.py [--ask [job ...] | --rescore RUN.json | --compare OLD.json NEW.json [job ...]]\n"
                 "A job is 1 to 5, or simple for the three simple questions; --ask with none asks all 28.")
    jobs = sorted({int(a) for a in args if a != "simple"}) + ["simple"] * ("simple" in args)
    if mode == "--compare":
        path = compare(*pair, jobs, typed_choice, open_page, lambda: random.random() < 0.5, RUNS)
        with open(path, encoding="utf-8") as f:
            picked = [c["better"] for c in json.load(f)["choices"]]
        print(f"New better: {picked.count('new')}, old better: {picked.count('old')}, same: {picked.count('same')}. Saved: {path}")
        return
    if not DB.exists():
        sys.exit(f"No database at {DB}: run uv run fetch.py (or --restore) first.")
    connect().close()  # adds any table newer than the library, which a read-only connection can't
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    if mode in ("--ask", "--rescore"):
        path = (rescore(saved, con, evals.library(str(DB))) if saved else
                run(jobs or [1, 2, 3, 4, 5, "simple"], con, evals.library(str(DB)), evals.ask, RUNS, date.today(), must_finds(con) + "\n\n" + guard(con)))
        with open(path[:-5] + ".md", encoding="utf-8") as f:
            print(f.read().split("\n<details>")[0])
        print(f"Saved: {path}")
        return
    print(must_finds(con) + "\n\n" + guard(con))


if __name__ == "__main__":
    main()
