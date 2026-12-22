"""Downloads talks and articles by the Church's senior leaders into prophets.db.

Sources: General Conference, BYU Speeches, Church broadcasts and devotionals, the Liahona, Ensign,
New Era and For the Strength of Youth magazines, and the standard works (verse by verse).

Usage: uv run fetch.py [speaker-slug ...]   (no slugs = everyone and every source; rerunning skips what's saved)
       uv run fetch.py --meanings          (only fill in missing meanings for search)
       uv run fetch.py --snapshot          (upload a compressed copy of prophets.db to the private data repo)
       uv run fetch.py --restore [file]    (set up prophets.db from the newest copy there, or from a copy you were given)
"""
import gzip
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from contextlib import closing
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple

import numpy as np

DB = Path(os.environ.get("PROPHETS_DB") or Path(__file__).with_name("prophets.db"))  # hosts point this at a disk
LOCK = DB.with_suffix(".updating")  # locked (not just present) while an update runs; see hold_lock
CHECKED = DB.with_suffix(".checked")  # touched only when a full run finishes cleanly
MODELS = DB.with_name("models")  # the meaning model's files; not the system temp folder, which macOS clears
MODEL = "BAAI/bge-small-en-v1.5"  # small English model, 384 numbers per text, runs on the computer itself
DIMENSIONS = 384
# Recorded with the meanings, so changing the model or its size remakes them all, never mixes them (#128).
MEANING_MODEL = f"{MODEL}, {DIMENSIONS} numbers"
FIRST_MEANING_MODEL = "BAAI/bge-small-en-v1.5, 384 numbers"  # made every meaning in a database from before the record
MEANING_BATCH = 2048  # texts embedded and saved per commit, so a stopped run loses little
CHURCH = "https://www.churchofjesuschrist.org"
BYU = "https://speeches.byu.edu"
# Speakers whose BYU Speeches page uses another slug than the Church's; add one when a BYU speech is found missing.
BYU_SLUGS = {"bradley-r-wilcox": "brad-wilcox"}
# Popular BYU speeches (issue #27): BYU Speeches' 50 most viewed in December 2026, by a Church leader or BYU faculty or
# staff, that no other rule collects. A fixed list, with the name BYU shows, since its speech records carry no speaker,
# and whether the speaker is a Church leader or BYU faculty or staff, from the roles on BYU's pages (issue #27).
POPULAR_BYU = {
    "lawrence-e-corbridge/stand-for-ever": ("Lawrence E. Corbridge", "leader"),
    "lynn-g-robbins/be-100-percent-responsible": ("Lynn G. Robbins", "leader"),
    "j-b-haws/wrestling-with-comparisons": ("J.B. Haws", "faculty"),
    "anthony-sweat/we-need-an-endowment": ("Anthony Sweat", "faculty"),
    "kalani-sitake/discovering-gods-plan-for-you": ("Kalani Sitake", "faculty"),
    "stephen-e-robinson/believing-christ-practical-approach-atonement": ("Stephen E. Robinson", "faculty"),
    "tad-r-callister/our-identity-and-our-destiny": ("Tad R. Callister", "leader"),
    "lynn-g-robbins/avoid": ("Lynn G. Robbins", "leader"),
    "hugh-b-brown/god-gardener": ("Hugh B. Brown", "leader"),
    "j-ty-hopkins/lessons-on-endurance": ("J. Ty Hopkins", "faculty"),
    "bradley-p-owens/let-us-run-with-patience-the-race-that-is-set-before-us": ("Bradley P. Owens", "faculty"),
    "jenet-j-erickson/designed-for-covenant-relationships": ("Jenet J. Erickson", "faculty"),
    "jeffrey-s-bednar/to-those-enduring-trials-with-no-end": ("Jeffrey S. Bednar", "faculty"),
    "jason-s-carroll/as-i-have-loved-you": ("Jason S. Carroll", "faculty"),
    "shima-baughman/giving-all-our-heart-to-christ": ("Shima Baughman", "faculty"),
    "neal-a-maxwell/small-moment": ("Neal A. Maxwell", "leader"),
    "neal-a-maxwell/patience": ("Neal A. Maxwell", "leader"),
    "tad-r-callister/book-mormon-man-made-god-given": ("Tad R. Callister", "leader"),
}

# Roster as of March 2026 (Church News). Update when callings change.
SPEAKERS = {
    "dallin-h-oaks": "Dallin H. Oaks",
    "henry-b-eyring": "Henry B. Eyring",
    "d-todd-christofferson": "D. Todd Christofferson",
    "dieter-f-uchtdorf": "Dieter F. Uchtdorf",
    "david-a-bednar": "David A. Bednar",
    "quentin-l-cook": "Quentin L. Cook",
    "neil-l-andersen": "Neil L. Andersen",
    "ronald-a-rasband": "Ronald A. Rasband",
    "gary-e-stevenson": "Gary E. Stevenson",
    "dale-g-renlund": "Dale G. Renlund",
    "gerrit-w-gong": "Gerrit W. Gong",
    "ulisses-soares": "Ulisses Soares",
    "patrick-kearon": "Patrick Kearon",
    "gerald-causse": "Gérald Caussé",
    "clark-g-gilbert": "Clark G. Gilbert",
    # Died since October 2021.
    "russell-m-nelson": "Russell M. Nelson",
    "jeffrey-r-holland": "Jeffrey R. Holland",
    "m-russell-ballard": "M. Russell Ballard",
    # Served since 2000 and died before October 2021: their talks from SPEAKERS_FROM on (issue #55).
    "gordon-b-hinckley": "Gordon B. Hinckley",
    "thomas-s-monson": "Thomas S. Monson",
    "james-e-faust": "James E. Faust",
    "boyd-k-packer": "Boyd K. Packer",
    "l-tom-perry": "L. Tom Perry",
    "richard-g-scott": "Richard G. Scott",
    "robert-d-hales": "Robert D. Hales",
    "joseph-b-wirthlin": "Joseph B. Wirthlin",
    "neal-a-maxwell": "Neal A. Maxwell",
    "david-b-haight": "David B. Haight",
    # Died before 2000: their General Conference talks only, while in the First Presidency or the Twelve (#132).
    "joseph-fielding-smith": "Joseph Fielding Smith",
    "harold-b-lee": "Harold B. Lee",
    "spencer-w-kimball": "Spencer W. Kimball",
    "ezra-taft-benson": "Ezra Taft Benson",
    "howard-w-hunter": "Howard W. Hunter",
    "n-eldon-tanner": "N. Eldon Tanner",
    "marion-g-romney": "Marion G. Romney",
    "hugh-b-brown": "Hugh B. Brown",
    "mark-e-petersen": "Mark E. Petersen",
    "delbert-l-stapley": "Delbert L. Stapley",
    "legrand-richards": "LeGrand Richards",
    "richard-l-evans": "Richard L. Evans",
    "marvin-j-ashton": "Marvin J. Ashton",
    "bruce-r-mcconkie": "Bruce R. McConkie",
    # General officers: the Relief Society, Young Women and Primary general presidencies (Church pages, Oct 2026).
    "camille-n-johnson": "Camille N. Johnson",
    "j-anette-dennis": "J. Anette Dennis",
    "kristin-m-yee": "Kristin M. Yee",
    "emily-belle-freeman": "Emily Belle Freeman",
    "tamara-w-runia": "Tamara W. Runia",
    "andrea-munoz-spannaus": "Andrea Muñoz Spannaus",
    "rosemary-k-chibota": "Rosemary K. Chibota",
    "nina-m-garfield": "Nina M. Garfield",
    "theresa-a-collins": "Theresa A. Collins",
}

# Shown by list_speakers so a client knows who's who. Update with SPEAKERS when callings change.
TWELVE = "Quorum of the Twelve Apostles"
CALLINGS = {
    "dallin-h-oaks": "President of the Church",
    "henry-b-eyring": "First Counselor in the First Presidency",
    "d-todd-christofferson": "Second Counselor in the First Presidency",
    "dieter-f-uchtdorf": "Acting President of the Quorum of the Twelve Apostles",
    "david-a-bednar": TWELVE,
    "quentin-l-cook": TWELVE,
    "neil-l-andersen": TWELVE,
    "ronald-a-rasband": TWELVE,
    "gary-e-stevenson": TWELVE,
    "dale-g-renlund": TWELVE,
    "gerrit-w-gong": TWELVE,
    "ulisses-soares": TWELVE,
    "patrick-kearon": TWELVE,
    "gerald-causse": TWELVE,
    "clark-g-gilbert": TWELVE,
    "russell-m-nelson": "17th President of the Church (died 2025)",
    "jeffrey-r-holland": "President of the Quorum of the Twelve Apostles (died 2025)",
    "m-russell-ballard": "Acting President of the Quorum of the Twelve Apostles (died 2023)",
    "gordon-b-hinckley": "15th President of the Church (died 2008)",
    "thomas-s-monson": "16th President of the Church (died 2018)",
    "james-e-faust": "Second Counselor in the First Presidency (died 2007)",
    "boyd-k-packer": "President of the Quorum of the Twelve Apostles (died 2015)",
    "l-tom-perry": "Quorum of the Twelve Apostles (died 2015)",
    "richard-g-scott": "Quorum of the Twelve Apostles (died 2015)",
    "robert-d-hales": "Quorum of the Twelve Apostles (died 2017)",
    "joseph-b-wirthlin": "Quorum of the Twelve Apostles (died 2008)",
    "neal-a-maxwell": "Quorum of the Twelve Apostles (died 2004)",
    "david-b-haight": "Quorum of the Twelve Apostles (died 2004)",
    "joseph-fielding-smith": "10th President of the Church (died 1972)",
    "harold-b-lee": "11th President of the Church (died 1973)",
    "spencer-w-kimball": "12th President of the Church (died 1985)",
    "ezra-taft-benson": "13th President of the Church (died 1994)",
    "howard-w-hunter": "14th President of the Church (died 1995)",
    "n-eldon-tanner": "First Counselor in the First Presidency (died 1982)",
    "marion-g-romney": "President of the Quorum of the Twelve Apostles (died 1988)",
    "hugh-b-brown": "Quorum of the Twelve Apostles (died 1975)",
    "mark-e-petersen": "Quorum of the Twelve Apostles (died 1984)",
    "delbert-l-stapley": "Quorum of the Twelve Apostles (died 1978)",
    "legrand-richards": "Quorum of the Twelve Apostles (died 1983)",
    "richard-l-evans": "Quorum of the Twelve Apostles (died 1971)",
    "marvin-j-ashton": "Quorum of the Twelve Apostles (died 1994)",
    "bruce-r-mcconkie": "Quorum of the Twelve Apostles (died 1985)",
    "camille-n-johnson": "Relief Society General President",
    "j-anette-dennis": "First Counselor in the Relief Society General Presidency",
    "kristin-m-yee": "Second Counselor in the Relief Society General Presidency",
    "emily-belle-freeman": "Young Women General President",
    "tamara-w-runia": "First Counselor in the Young Women General Presidency",
    "andrea-munoz-spannaus": "Second Counselor in the Young Women General Presidency",
    "rosemary-k-chibota": "Primary General President",
    "nina-m-garfield": "First Counselor in the Primary General Presidency",
    "theresa-a-collins": "Second Counselor in the Primary General Presidency",
}

# Roster speakers collected only from a date on (#55); everyone else on the roster, every talk. Callings and death years
# from the Church Newsroom (Dec 2026).
SPEAKERS_FROM = {slug: "2000-01" for slug in ("gordon-b-hinckley", "thomas-s-monson", "james-e-faust", "boyd-k-packer", "l-tom-perry", "richard-g-scott", "robert-d-hales", "joseph-b-wirthlin", "neal-a-maxwell", "david-b-haight")}
# Apostles who died before October 2021, with the month each joined the Twelve or the First Presidency: their General
# Conference talks from then on (the Church's archive starts in 1971), checked against the calling on each talk's page (#132).
CALLED = {
    "joseph-fielding-smith": "1910-04", "harold-b-lee": "1941-04", "spencer-w-kimball": "1943-10", "ezra-taft-benson": "1943-10",
    "mark-e-petersen": "1944-04", "delbert-l-stapley": "1950-10", "marion-g-romney": "1951-10", "legrand-richards": "1952-04",
    "richard-l-evans": "1953-10", "hugh-b-brown": "1958-04", "howard-w-hunter": "1959-10", "gordon-b-hinckley": "1961-10",
    "n-eldon-tanner": "1962-10", "thomas-s-monson": "1963-10", "boyd-k-packer": "1970-04", "marvin-j-ashton": "1971-12",
    "bruce-r-mcconkie": "1972-10", "l-tom-perry": "1974-04", "david-b-haight": "1976-01", "james-e-faust": "1978-10",
    "neal-a-maxwell": "1981-07", "joseph-b-wirthlin": "1986-10", "richard-g-scott": "1988-10", "robert-d-hales": "1994-04",
}
CONFERENCE_ONLY = frozenset(CALLED) - set(SPEAKERS_FROM)  # died before 2000: no magazine article, broadcast or BYU speech


def in_range(slug: str, date: str, source: str) -> bool:
    """Whether a talk from this source on this date is one we collect for this speaker."""
    if source == "General Conference":
        return date >= CALLED.get(slug, "")
    if source == "Teachings of Presidents of the Church":
        return True  # credited to its president for that book alone, whatever else of his is collected
    return slug not in CONFERENCE_ONLY and date >= SPEAKERS_FROM.get(slug, "")


# The First Presidency and the Quorum of the Twelve, living or died since 2021: the first level of authority in search results.
APOSTLES = frozenset(s for s, c in CALLINGS.items() if re.search(r"First Presidency|Twelve|President of the Church", c))

# Counselors read these as procedure; they're lists of names, not teaching. The family proclamation, read in the 1995
# conference, is held as a proclamation, credited to the two councils, not to the president who read it (docs/adr/0002).
# A video presentation is a film, not a talk, and would be pinned on whoever is credited with it (#132).
SKIP_TITLES = re.compile(r"sustaining of|officers sustained|auditing department|statistical report|solemn assembly|\bexcerpts\b|\[video presentation\]"
                         r"|^the family: a proclamation to the world$", re.I)

MAGAZINES = {"liahona": "Liahona", "ensign": "Ensign", "new-era": "New Era", "ftsoy": "For the Strength of Youth"}
VOLUMES = {
    "ot": "Old Testament", "nt": "New Testament", "bofm": "Book of Mormon",
    "dc-testament": "Doctrine and Covenants", "pgp": "Pearl of Great Price",
}
MAGAZINE_ROOTS = ("/magazines/liahona", "/magazines/for-the-strength-of-youth", "/magazines/ensign-19712020")
BROADCASTS_ROOT = "/videos-and-images/broadcasts-and-devotionals"
ESSAYS_ROOT = "/manual/gospel-topics-essays"
CHURCH_SLUG, CHURCH_NAME = "church", "The Church of Jesus Christ of Latter-day Saints"  # the essays are the Church's, unsigned
# When each Gospel Topics essay was first published; their pages carry only a 2016-01-01 placeholder (issue #25).
NEWSROOM_2014 = "newsroom.churchofjesuschrist.org/article/church-provides-context-gospel-topics-pages"
NEWSROOM_2015 = "newsroom.churchofjesuschrist.org/article/new-church-essays-women-priesthood-mother-in-heaven"
ESSAY_DATES = {
    "christians": "2013-11",  # NEWSROOM_2014: November 20, 2013
    "first-vision-accounts": "2013-11",  # NEWSROOM_2014: November 20, 2013
    "race-and-the-priesthood": "2013-12",  # NEWSROOM_2014: December 6, 2013
    "plural-marriage-and-families-in-early-utah": "2013-12",  # NEWSROOM_2014: December 16, 2013
    "book-of-mormon-translation": "2013-12",  # NEWSROOM_2014: December 30, 2013
    "book-of-mormon-and-dna-studies": "2014-01",  # NEWSROOM_2014: January 31, 2014
    "becoming-like-god": "2014-02",  # NEWSROOM_2014: February 24, 2014
    "peace-and-violence-among-19th-century-latter-day-saints": "2014-05",  # NEWSROOM_2014: May 13, 2014
    "translation-and-historicity-of-the-book-of-abraham": "2014-07",  # NEWSROOM_2014: July 8, 2014
    "plural-marriage-in-kirtland-and-nauvoo": "2014-10",  # NEWSROOM_2014: October 22, 2014
    "the-manifesto-and-the-end-of-plural-marriage": "2014-10",  # NEWSROOM_2014: October 22, 2014
    # No Church announcement: the series overview, first captured by the Wayback Machine on 29 Oct 2014.
    "plural-marriage-in-the-church-of-jesus-christ-of-latter-day-saints": "2014-10",
    "joseph-smiths-teachings-about-priesthood-temple-and-women": "2015-10",  # NEWSROOM_2015: 23 October 2015
    "mother-in-heaven": "2015-10",  # NEWSROOM_2015: 23 October 2015
}
# Saints (issue #29): each volume's contents page, and the month it was first published, from the Church Newsroom.
SAINTS = {
    "/history/saints-v1": "2018-09",  # first-volume-saints-now-available: "available beginning today, Tuesday, September 4, 2018"
    "/history/saints-v2": "2020-02",  # saints-volume-2, dated 12 February 2020: "now available"
    "/history/saints-v3": "2022-04",  # saints-volume-3, dated 22 April 2022: "published digitally today"
    "/history/saints-v4": "2024-10",  # saints-volume-4-now-available, dated 29 October 2024: "published today"
}
# Magazine columns whose table-of-contents byline is a label, not a name, though our speakers write them.
HIDDEN_AUTHOR_LABELS = ("Covenant Women", "Answers from an Apostle", "First Presidency Message")
MIN_WORDS = 100  # shorter pages are video-only stubs, posters or quote cards
# General Conferences from this one on are saved whole, every speaker's talk; earlier ones keep only the roster's.
EVERYONE_FROM = "2021-04"
# The database's PRAGMA user_version once every saved talk has footnotes and citations; older ones are re-read once.
VERSION = 2

SKIP_P_CLASSES = {"author-name", "author-role", "reference", "series-title", "subtitle", "title-number"}
SKIP_P_IDS = ("note", "figure")  # footnotes and image captions
# Labels, not teaching: "From a devotional address, '…,' delivered at BYU on April 10, 2018." says where a reprint came
# from, "CES Devotional for Young Adults • May 4, 2014 • San Diego, California" heads a BYU Speeches transcript, and
# "© Intellectual Reserve, Inc. All rights reserved." or an image credit ("© alphafoto.com") is small print (#72).
SOURCE_NOTE = re.compile(
    r"^(?:Adapted |Excerpted |Taken )?from (?:a|an) .*\b(?:address|devotional|talk|fireside|speech|remarks|commencement|broadcast)", re.I
)


# Short or plural names people type that differ from the chapter titles the verses are stored under.
BOOK_ALIASES = {"d&c": "doctrine and covenants", "dc": "doctrine and covenants", "psalms": "psalm",
                "od": "official declaration", "js h": "joseph smith history", "jsh": "joseph smith history",
                "js m": "joseph smith matthew"}


def book_key(name: str) -> str:
    key = " ".join(re.sub(r"[^\w&]+", " ", name.lower()).split())  # "Joseph Smith—History" -> "joseph smith history"
    return BOOK_ALIASES.get(key, key)


def is_source_note(text: str) -> bool:
    words = len(text.split())
    return (words < 60 and bool(SOURCE_NOTE.match(text))) or (words < 30 and " • " in text) or (words < 40 and text.startswith("©"))


def hold_lock():
    """Take the update lock and return its open file, or None if another update holds it.

    It's an operating-system lock on the file, so it's freed the moment the holder exits, even after a crash.
    Keep the returned file open for as long as the update runs.
    """
    f = open(LOCK, "a+")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh) the-prophets-mcp"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read().decode()
            break
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == 2:
                raise  # a real answer like 404 won't change; a server error (5xx) may pass, so it's retried
            time.sleep(10 * (attempt + 1))
        except OSError:  # timeouts and dropped connections
            if attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))
    time.sleep(0.3)  # be polite to both sites
    return body


def page(uri: str, listing: bool = False) -> dict | None:
    """A Gospel Library page's data, in the shape the Church's retired page API gave (issue #21): the <article> naming the
    page, or for a listing with none, its <main>, as content.body; the <title> and structured data as meta. None if it's
    gone (404) or has no text. Other errors stop the run, to retry later."""
    try:
        text = get(f"{CHURCH}/study{uri}?lang=eng")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return None
        raise
    body = re.search(rf'<article\b[^>]*\bdata-uri="{re.escape(uri)}".*?</article>', text, re.S)
    if not body and listing:  # never for a talk: its <main> holds menus and related links, which reread() would save over its text
        body = re.search(r"<main\b.*</main>", text, re.S)
    if not body:
        print(f"  ! skipped a page with no text: {uri}", file=sys.stderr)
        return None
    title = re.search(r"<title>(.*?)</title>", re.sub(r"<svg\b.*?</svg>", "", text, flags=re.S), re.S)  # an icon's <title> ("Close") can come first
    data = re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', text, re.S)
    return {"meta": {"title": html.unescape(title[1]).strip() if title else "", "structuredData": data[1] if data else "{}"},
            # the live pages drop the space between two footnoted words, leaving "endless</a><em></em><a>torment" (D&C 19:6)
            "content": {"body": re.sub(r"</a><em></em>(?=<a\b)", "</a> ", body[0])}}


BYLINE = re.compile(r'class="(?:primaryMeta|[^"]*meta--primary)"[^>]*>(.*?)</(?:p|span)>', re.S)  # a listing entry's names; tiles since Dec 2026
NOTE_ID = re.compile(r"note-?(\d+)(?:_p\d+)?")  # <li id="note3">, older <p id="note3_p1">, BYU's <p id="note-3">
NOTE_REF = re.compile(r"#note-?(\d+)$")  # a footnote marker's link


class Reading(NamedTuple):
    """One reading of a talk page. ¶ numbers count paras from 1, as the passages table stores them."""
    paras: list[tuple[str | None, str]]  # (paragraph id, text)
    notes: list[tuple[int, int, str]] = []  # (¶, footnote number, text)
    links: list[tuple[int, int | None, str]] = []  # (¶, footnote number or None for the paragraph itself, scripture link)
    html: str = ""
    complete: bool = True  # False when the footnotes couldn't be fetched: saved, but read again next update


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found: list[tuple[str | None, str, list[int], list[str]]] = []  # (id, text, footnote numbers, scripture links)
        self.current: tuple[str | None, list[str], list[int], list[str]] | None = None
        self.in_sup = 0
        self.sup: list[str] = []  # the open <sup>'s text: a bare number there is a footnote marker (BYU's API text)
        self.in_ref = False  # inside a marker's link, whose href names the footnote; its visible number may differ
        self.note: tuple[int | None, str, list[str], list[str]] | None = None  # (number, closing tag, text, scripture links)
        self.notes: dict[int, tuple[str, list[str]]] = {}
        self.panel = False  # inside BYU's notes panel, where every paragraph is a footnote
        self.footer = 0  # inside a talk's <footer>, where the notes are

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        pid = a.get("id") or ""
        marker = a.get("data-full-marker") if tag == "li" and self.footer else None  # "5.": a note since Dec 2026, no id
        if tag == "div" and pid == "is-notes-body":
            self.panel = True  # it comes last, after the speech
        elif tag == "footer":
            self.footer += 1
        elif tag in ("li", "p") and (pid.startswith("note") or self.panel or marker) and not self.note:
            # Newer talks put footnote paragraphs, with random ids, inside <li id="note5">. "note_title1" has no number.
            number = NOTE_ID.fullmatch(pid) or re.fullmatch(r"(\d+)\.?", marker or "")
            self.note = (int(number[1]) if number else None, tag, [], [])
        elif tag == "p" and not self.note and not SKIP_P_CLASSES & set((a.get("class") or "").split()) and not pid.startswith(SKIP_P_IDS):
            self.current = (a.get("id"), [], [], [])
        elif tag == "sup":  # footnote markers
            self.in_sup += 1
            self.sup = []
        elif tag == "a":
            href = a.get("href") or ""
            marker = NOTE_REF.search(href)
            if marker and self.current:
                self.current[2].append(int(marker[1]))
                self.in_ref = True
            elif "/scriptures/" in href and (self.note or self.current):
                (self.note or self.current)[3].append(href)

    def handle_endtag(self, tag):
        if self.note and tag == self.note[1]:
            number, _, text, links = self.note
            if number is None and self.panel and (lead := re.match(r"\d+", "".join(text).strip())):
                number = int(lead[0])  # BYU sometimes leaves the id off a note: "<p class=p2>32. …"
            if number is not None:  # a second loose paragraph (note1_p2) adds to the first
                before, before_links = self.notes.get(number, ("", []))
                self.notes[number] = (" ".join((before + " " + "".join(text)).split()), before_links + links)
            self.note = None
        elif tag == "a":
            self.in_ref = False
        elif tag == "footer" and self.footer:
            self.footer -= 1
        elif tag == "sup" and self.in_sup:
            self.in_sup -= 1
            if self.current and not self.in_ref and "".join(self.sup).strip().isdigit():
                self.current[2].append(int("".join(self.sup)))
        elif tag == "p" and self.current:
            text = " ".join("".join(self.current[1]).split())
            if text and not is_source_note(text):
                self.found.append((self.current[0], text, self.current[2], self.current[3]))
            self.current = None

    def handle_data(self, data):
        if self.note:
            self.note[2].append(data)
        elif self.in_sup:
            self.sup.append(data)
        elif self.current:
            self.current[1].append(data)


def read_talk(body: str, notes: str = "") -> Reading:
    """A talk's paragraphs (minus the byline, footnotes and captions), the footnotes their markers point to, and every
    scripture link in them. notes is a notes panel kept apart from the text (BYU's public page)."""
    parser = _Paragraphs()
    parser.feed(body + notes)
    owner: dict[int, int] = {}  # footnote number -> its marker's ¶; a marker in a caption or byline has none
    for n, (_, _, markers, _) in enumerate(parser.found, 1):
        for m in markers:
            owner.setdefault(m, n)
    mine = sorted((owner[m], m, text, links) for m, (text, links) in parser.notes.items() if m in owner)
    return Reading(
        [(pid, text) for pid, text, _, _ in parser.found],
        [(n, m, re.sub(rf"^{m}\.\s*", "", text)) for n, m, text, _ in mine if text],  # BYU notes start "3. "
        [(n, None, href) for n, (*_, links) in enumerate(parser.found, 1) for href in links]
        + [(n, m, href) for n, m, _, links in mine for href in links],
        body + notes,
    )


def paragraphs(body: str) -> list[tuple[str | None, str]]:
    """(paragraph id, text) for each <p> in a talk body, minus the byline, footnotes and captions."""
    return read_talk(body).paras


SCRIPTURE_LINK = re.compile(r"/scriptures/(ot|nt|bofm|dc-testament|pgp)/([a-z0-9-]+)/(\d+)(?:\.([\d,\-–]+))?")


def verse_numbers(spec: str) -> list[int]:
    """Verse numbers in "p10-p13,p15", "10-13, 15" or "16, 28" (the p is sometimes missing after a comma)."""
    return [v for a, b in re.findall(r"p?(\d+)(?:\s*[-–]\s*p?(\d+))?", spec) for v in range(int(a), min(int(b or a), int(a) + 200) + 1)]


def cited(href: str) -> tuple[str, list[int]] | None:
    """(chapter link as the verses table stores it, verse numbers or [] for a whole chapter) for a link into the
    standard works, or None (Bible Dictionary, JST and other links). Church links put the verses in the id
    ("?id=p10-p13%2Cp15"), not the #fragment, which is only the first; BYU links put them after a dot ("/dc/84.43-45")."""
    href = urllib.parse.unquote(href)
    m = SCRIPTURE_LINK.search(href)
    if not m:
        return None
    spec = m[4] or next(iter(re.findall(r"[?&]id=([^&#]*)", href)), "")
    if not re.fullmatch(r"[p\d,\-–\s]*", spec):
        spec = ""  # an id that isn't verses: the chapter
    return f"{CHURCH}/study/scriptures/{m[1]}/{m[2]}/{int(m[3])}?lang=eng", verse_numbers(spec)


# A typed reference sits in parentheses or brackets: "(see D&C 76:69; 107:19)", "[Abraham 3:22–25]".
WRITTEN_GROUP = re.compile(r"[(\[]([^()\[\]]*\d+:\d+[^()\[\]]*)[)\]]")
WRITTEN_REF = re.compile(r"(?:(?:see|also|cf\.?)\s+)*(.*?)\s*(\d+):(\d+(?:\s*[-–]\s*\d+)?(?:\s*,\s*\d+(?:\s*[-–]\s*\d+)?)*)", re.I)


def written_citations(con, paras) -> list[tuple[int, str, int | None, None]]:
    """(¶, chapter link, verse, None) for references typed into the text, for BYU speeches with no links. A part with no
    book of its own ("107:19") takes the one before it in the same parentheses. Not every verse found exists."""
    chapters = {(book_key(b), int(c)): u for b, c, u in con.execute("SELECT DISTINCT book, chapter, url FROM verses")}
    names = {k for k, _ in chapters}
    found = []
    for n, (_, text) in enumerate(paras, 1):
        for group in WRITTEN_GROUP.findall(text):
            book = None
            for part in re.split(r";|,(?=\s*\d+:)", group):  # "D&C 6:34, 78:17–18" is two references
                ref = WRITTEN_REF.match(part.strip())
                if not ref:
                    continue
                if ref[1]:  # a book name, or an abbreviation that starts exactly one ("Hel.", "2 Ne."); "JD" starts none
                    key = book_key(ref[1])
                    starts = [k for k in names if k.startswith(key)]
                    book = key if key in names else starts[0] if len(starts) == 1 else None
                if url := chapters.get((book, int(ref[2]))):
                    found += [(n, url, v, None) for v in verse_numbers(ref[3])]
    return found


def citations(con, source: str, talk: Reading) -> list[tuple[int, str, int | None, int | None]]:
    """(¶, chapter link, verse or None for a whole chapter, footnote number or None) for each verse a talk cites, once
    each, checked against the verses table. BYU speeches with no links are read for typed references instead."""
    found = [(n, hit[0], v, note) for n, note, href in talk.links if (hit := cited(href)) for v in hit[1] or [None]]
    if not talk.links and source == "BYU Speeches":
        found = written_citations(con, talk.paras)
    chapters = list({c for _, c, _, _ in found})
    real = set(con.execute(f"SELECT url, CAST(verse AS INTEGER) FROM verses WHERE url IN ({','.join('?' * len(chapters))})", chapters)) if chapters else set()
    whole = {u for u, _ in real}
    return list(dict.fromkeys(r for r in found if (r[1], r[2]) in real or (r[2] is None and r[1] in whole)))


def text_of(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())  # split() also folds non-breaking spaces


HONORIFICS = re.compile(r"\b(?:By:?|With|President|Elder|Sister|Brother|Bishop)\s+|\s+of the [A-Z][\w ]*?(?= and |,|$)")  # titles, "of the Quorum…"


def slug_of(name: str) -> str:
    """A speaker slug from a name, as the Church's leader links spell them: "José A. Teixeira" -> jose-a-teixeira."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def credits(data: dict, everyone: bool = False) -> tuple[list[str], str] | None:
    """(our speakers on a Gospel Library page, the name to show for it), or None if none of ours spoke. everyone also
    credits a speaker off the roster, under the slug from their leader link (or their name).

    A joint talk or panel shows everyone ("Russell M. Nelson and Wendy W. Nelson"), because its text isn't marked by
    speaker and no quote should be pinned on one person. Bylines decide when there are any: the page data often names
    only the first speaker, and sometimes the wrong person.
    """
    def name_of(byline):  # newer bylines put the name in a "dominant" span and the calling after it
        lead = re.search(r'class="dominant"[^>]*>(.*?)</span>', byline, re.S)
        return text_of(lead[1] if lead else byline).rstrip(",")

    found = (name_of(b) for b in re.findall(r'class="author-name"[^>]*>(.*?)</p>', data["content"]["body"], re.S))
    bylines = list(dict.fromkeys(b for b in found if b))  # some pages repeat one byline
    try:
        who = json.loads(data["meta"]["structuredData"])["mainEntity"]["author"]
    except (KeyError, TypeError, ValueError):
        who = []
    people = [p for p in (who if isinstance(who, list) else [who]) if isinstance(p, dict)]
    if bylines:
        names = [HONORIFICS.sub("", b).strip() for b in bylines]
        shown = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))  # "A, B and C"
        ours = [s for s, name in SPEAKERS.items() if name in shown]
    else:
        shown = " and ".join(p["name"] for p in people if p.get("name"))
        ours = [s for s in (str(p.get("url", "")).rsplit("/", 1)[-1] for p in people) if s in SPEAKERS]
    if not ours and everyone:
        # Only a real person: a name and a leader link (a narrated video's page data names " ", linking to itself).
        links = {p["name"].strip(): str(p["url"]).rsplit("/", 1)[-1] for p in people
                 if str(p.get("name", "")).strip() and "/church/leader/" in str(p.get("url", ""))}
        ours = [links.get(n) or slug_of(n) for n in names] if bylines else [s for s in links.values() if s]
    if not ours:
        return None
    joint = len(bylines) > 1 or len(people) > 1 or re.search(r",|\band\b|&", shown)
    return ours, shown if joint else SPEAKERS.get(ours[0], shown)


def connect(path=DB) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    # FTS5 is SQLite's full-text search; it ranks matches with BM25. Porter stemming makes "repenting" find "repentance".
    con.execute(
        """CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
            title, text, speaker UNINDEXED, name UNINDEXED, source UNINDEXED, date UNINDEXED, url UNINDEXED, anchor UNINDEXED,
            tokenize='porter unicode61 remove_diacritics 2')"""
    )
    # Gospel Library pages, events and issues already checked, whether or not they were by one of ours.
    con.execute("CREATE TABLE IF NOT EXISTS seen (uri TEXT PRIMARY KEY)")
    # One row per talk saved by an update, so whats_new can show what arrived and when (UTC). Starts empty on an existing index.
    con.execute(
        """CREATE TABLE IF NOT EXISTS added (
            url TEXT, speaker TEXT, name TEXT, source TEXT, date TEXT, title TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP)"""
    )
    # The standard works, one row per verse; ref ("Moroni 10:4") is indexed so naming a book finds its verses too.
    con.execute(
        """CREATE VIRTUAL TABLE IF NOT EXISTS verses USING fts5(
            ref, text, volume UNINDEXED, book UNINDEXED, chapter UNINDEXED, verse UNINDEXED, url UNINDEXED, anchor UNINDEXED,
            tokenize='porter unicode61 remove_diacritics 2')"""
    )
    # Keyed by talk link and ¶ number (passages' own order), not row ids, so a joint talk's copies share them.
    con.execute("CREATE TABLE IF NOT EXISTS footnotes (url TEXT, para INTEGER, number INTEGER, text TEXT)")
    # One row per cited verse; a whole-chapter citation has no verse. footnote is its number, or empty for the text.
    con.execute("CREATE TABLE IF NOT EXISTS citations (url TEXT, para INTEGER, chapter TEXT, verse INTEGER, footnote INTEGER)")
    # Databases upgraded on 2026-11-08, before these columns were renamed to the glossary's words, still say "note".
    for table, column in (("footnotes", "number"), ("citations", "footnote")):
        if "note" in [c[1] for c in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} RENAME COLUMN note TO {column}")
    con.execute("CREATE INDEX IF NOT EXISTS footnotes_url ON footnotes (url, para)")
    con.execute("CREATE INDEX IF NOT EXISTS citations_url ON citations (url)")
    # Each talk page as read, zlib-compressed, so a new reader can re-read pages without downloading them (docs/adr/0001).
    con.execute("CREATE TABLE IF NOT EXISTS pages (url TEXT PRIMARY KEY, html BLOB)")
    # Talks saved by the current reader, with footnotes and citations. Lets the one-time re-read resume where it stopped.
    con.execute("CREATE TABLE IF NOT EXISTS reread (url TEXT PRIMARY KEY)")
    # The scripture chapters' own footnotes (#124), keyed by chapter link and verse as the verses table stores them: one
    # row per kind of note (cross-ref, tg, trn…), with the word its marker wraps.
    con.execute("CREATE TABLE IF NOT EXISTS verse_footnotes (url TEXT, verse INTEGER, marker TEXT, kind TEXT, word TEXT, text TEXT)")
    # One row per verse a verse footnote links; to_url and to_verse join the verses table. named: the verse the Church names.
    con.execute("CREATE TABLE IF NOT EXISTS verse_links (url TEXT, verse INTEGER, marker TEXT, kind TEXT, to_url TEXT, to_verse INTEGER, named INTEGER)")
    con.execute("CREATE INDEX IF NOT EXISTS verse_footnotes_verse ON verse_footnotes (url, verse)")
    con.execute("CREATE INDEX IF NOT EXISTS verse_links_verse ON verse_links (url, verse)")
    # Each paragraph's and verse's meaning for search: DIMENSIONS numbers, one signed byte each (see compact), keyed by its
    # table and row id.
    con.execute("CREATE TABLE IF NOT EXISTS meanings (tbl TEXT, id INTEGER, vector BLOB, PRIMARY KEY (tbl, id)) WITHOUT ROWID")
    # One row: the MEANING_MODEL that made every stored meaning.
    con.execute("CREATE TABLE IF NOT EXISTS meaning_model (name TEXT)")
    return con


def meaning_model(con) -> str | None:
    """The model that made the stored meanings, or None when there are none."""
    row = con.execute("SELECT name FROM meaning_model").fetchone()
    return row[0] if row else FIRST_MEANING_MODEL if con.execute("SELECT 1 FROM meanings LIMIT 1").fetchone() else None


_model = None


def embed(texts: list[str], query: bool = False) -> np.ndarray:
    """Each text's meaning as a unit-length row of DIMENSIONS numbers. A query loads the model only from disk, so a
    search never waits on a download, and goes without the model's search instruction, which lost must-finds (#122)."""
    global _model
    if _model is None:
        from fastembed import TextEmbedding  # here, not at the top: loading it takes a second the server shouldn't spend at startup

        _model = TextEmbedding(MODEL, cache_dir=str(MODELS), local_files_only=query)
    # batch 8: each batch is padded to its longest text, so small batches use far less memory and run faster too
    # (1,024 longest paragraphs: 580 MB in 34 s, against 6.8 GB in 54 s at 256; research/fly-memory-fit.md)
    found = _model.query_embed(texts) if query else _model.embed(texts, batch_size=8)
    return np.array(list(found), dtype=np.float32)


def compact(vectors: np.ndarray) -> np.ndarray:
    """One signed byte per number instead of four; the prototype kept 93 of 100 top-10 meaning results unchanged."""
    return np.clip(np.round(vectors * 127), -127, 127).astype(np.int8)


def fill_meanings(con) -> None:
    """Embed every paragraph and verse that has no meaning yet, and drop the meanings of rows that are gone. Each
    text is embedded once however many rows share it, shortest first, since a batch costs as much as its longest text.
    Another model's meanings all go first, in one step with the new record, so no reader ever sees the two mixed."""
    if con.execute("SELECT name FROM meaning_model").fetchone() != (MEANING_MODEL,):
        if meaning_model(con) not in (None, MEANING_MODEL):
            embed(["test"])  # a model that can't load stops here, before the old meanings go
        with con:
            if meaning_model(con) != MEANING_MODEL:
                con.execute("DELETE FROM meanings")
            con.execute("DELETE FROM meaning_model")
            con.execute("INSERT INTO meaning_model VALUES (?)", (MEANING_MODEL,))
    for table, kind in (("passages", "paragraphs"), ("verses", "verses")):
        with con:
            con.execute(f"DELETE FROM meanings WHERE tbl = ? AND id NOT IN (SELECT rowid FROM {table})", (table,))
        rows = con.execute(f"SELECT rowid, text FROM {table} WHERE rowid NOT IN (SELECT id FROM meanings WHERE tbl = ?)", (table,))
        rowids: dict[str, list[int]] = {}
        for rowid, text in rows:
            rowids.setdefault(text, []).append(rowid)
        texts = sorted(rowids, key=len)
        if texts:
            print(f"Meanings for {len(texts):,} {kind}", flush=True)
        for start in range(0, len(texts), MEANING_BATCH):
            batch = texts[start:start + MEANING_BATCH]
            vectors = compact(embed(batch))
            with con:
                con.executemany(
                    "INSERT OR REPLACE INTO meanings VALUES (?,?,?)",
                    [(table, rowid, v.tobytes()) for text, v in zip(batch, vectors) for rowid in rowids[text]],
                )
            print(f"  {min(start + MEANING_BATCH, len(texts)):,} of {len(texts):,}", flush=True)


def speaker_page(url: str) -> str | None:
    """A speaker's listing page, or None if they have none there yet (a newer leader, or a conference speaker who never
    spoke at BYU). Only this page's 404 means that: a 404 anywhere else is a moved address, and fails the run."""
    try:
        return get(url)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def conference(slug: str, done: set[str]):
    """A speaker's conference talks, from their speaker page, as record() gives them: credited from each page's bylines,
    so a joint talk goes to everyone on it, never to the one whose page listed it (#132)."""
    listing = speaker_page(f"{CHURCH}/study/general-conference/speakers/{slug}?lang=eng") or ""
    # Links end in ?lang=eng since the Dec 2026 redesign; the old pattern, wanting a quote there, found nothing (#55).
    for path in sorted(set(re.findall(r'href="/study/general-conference/(\d{4}/\d{2}/[^"?]+)[?"]', listing))):
        url = f"{CHURCH}/study/general-conference/{path}?lang=eng"
        if url in done or not in_range(slug, path[:7].replace("/", "-"), "General Conference"):
            continue
        data = page(f"/general-conference/{path}")
        title = (data or {}).get("meta", {}).get("title", "")
        if data and title and not SKIP_TITLES.search(title):
            who = credits(data) or ([slug], SPEAKERS[slug])  # no byline of ours: their own page lists it
            if f"/general-conference/{path}" in COUNCIL_TALKS:
                who = [COUNCILS_SLUG], COUNCILS_NAME
            yield *who, "General Conference", title, path[:7].replace("/", "-"), url, read_talk(data["content"]["body"])


def speech(url: str) -> dict | None:
    """The BYU Speeches API record for a speech link, or None if it has none."""
    slug = url.rstrip("/").rsplit("/", 1)[1]
    hits = json.loads(get(f"{BYU}/wp-json/wp/v2/speech?slug={slug}&_fields=date,link,title,content"))
    return next((h for h in hits if h["link"] == url), None)


def byu_talk(url: str, text: str) -> Reading:
    """A BYU speech read with its footnotes. The API text has only bare markers (<sup>2</sup>), so a speech that has
    them costs one more request: the notes are in a hidden panel on the public page. A panel that's missing (a layout
    change) is logged and skipped for good; a failed request saves the text now and the footnotes next update."""
    if "<sup" not in text:
        return read_talk(text)  # before 2010, speeches have no footnotes
    try:
        panel = re.search(r'<div[^>]*id="?is-notes-body"?[^>]*>(.*?)</div>', get(url), re.S)
    except OSError as e:  # an HTTP error, a timeout or a dropped connection; a page that's gone has no panel to find
        if not (isinstance(e, urllib.error.HTTPError) and e.code in (404, 410)):
            print(f"  ! couldn't get the footnotes of {url} ({e}); saved without them, retried next update", file=sys.stderr)
            return read_talk(text)._replace(complete=False)
        panel = None
    if not panel:
        print(f"  ! no footnotes panel on {url}; saved without footnotes", file=sys.stderr)
    return read_talk(text, panel[0] if panel else "")  # the panel's own <div> tells the reader where notes begin


def byu(slug: str, done: set[str]):
    slug = BYU_SLUGS.get(slug, slug)
    listing = speaker_page(f"{BYU}/speakers/{slug}/") or ""
    for talk in sorted(set(re.findall(rf'href="{BYU}/talks/{slug}/([^/"?]+)/', listing))):
        url = f"{BYU}/talks/{slug}/{talk}/"
        if url not in done and (hit := byu_record(url)):
            yield hit


def byu_record(url: str):
    """(source, title, date, url, Reading) for one BYU speech, or None if the API has no record of it."""
    hit = speech(url)
    if not hit:
        print(f"  ! no API record for {url}", file=sys.stderr)
        return None
    title = html.unescape(html.unescape(hit["title"]["rendered"]))  # some titles are escaped twice ("D&amp;amp;C")
    return "BYU Speeches", title, hit["date"][:10], url, byu_talk(url, hit["content"]["rendered"])


def popular_byu(done: set[str]):
    """(speaker slug, name, record) for each popular BYU speech not saved yet."""
    for path, (name, _) in POPULAR_BYU.items():
        url = f"{BYU}/talks/{path}/"
        if url not in done and (hit := byu_record(url)):
            yield path.split("/")[0], name, hit


def walk(uri: str, top: bool = True):
    """Every item uri under a Gospel Library collection, following sub-collections.

    A missing sub-collection is skipped. A missing top collection stops the run: it means the Church moved the
    listing, and finishing "successfully" would hide that no new talks can be found.
    """
    try:
        listing = get(f"{CHURCH}/study{uri}?lang=eng")
    except urllib.error.HTTPError as e:
        if e.code == 404 and not top:
            return
        raise
    main = re.search(r"<main\b.*</main>", listing, re.S)
    for link in dict.fromkeys(re.findall(r'href="/study(/[^"?#]+)', main[0] if main else "")):
        if link.startswith(uri + "/"):  # a sub-listing
            yield from walk(link, top=False)
        elif not (uri + "/").startswith(link + "/"):  # not the listing itself or the breadcrumb trail above it
            yield link


def record(uri: str, label: str, data: dict | None = None, everyone: bool = False):
    """(our speakers, name shown, source, title, date, url, Reading) for a page by one of ours, or None."""
    data = data or page(uri)
    if not data:
        return None
    try:
        body, title = data["content"]["body"], data["meta"]["title"]
        who = ([COUNCILS_SLUG], COUNCILS_NAME) if uri in COUNCIL_TALKS else credits(data, everyone)
    except (KeyError, TypeError, ValueError, AttributeError) as e:  # one odd page shouldn't stop the whole source
        print(f"  ! skipped an unreadable page: {uri} ({e!r})", file=sys.stderr)
        return None
    talk = read_talk(body)
    if not who or sum(len(t.split()) for _, t in talk.paras) < MIN_WORDS or SKIP_TITLES.search(title):
        return None
    if re.search(r'class="title-number"[^>]*>[^<]*Session', body):
        return None  # an excerpt of a conference talk, which we already have in full
    when = re.search(r"/(\d{4})/(\d{2})", uri)
    date = "-".join(when.groups()) if when else ""
    return *who, label, title, date, f"{CHURCH}/study{uri}?lang=eng", talk


def recent(uri: str) -> bool:
    """True for a page dated in the last two months. Its listing or text may still change (a devotional posted as
    video gets its transcript later; digital-only articles join an issue late), so it's checked again next run."""
    when = re.search(r"/(\d{4})/(\d{2})", uri)
    return bool(when) and f"{when[1]}/{when[2]}" >= time.strftime("%Y/%m", time.localtime(time.time() - 62 * 86400))


class Strikes:
    """Failed pages in a row: one is logged and left for the next update while the rest go on; five in a row mean the
    site is down, and stop the source for the next update to resume."""
    def __init__(self):
        self.row = 0

    def failed(self, uri: str, error: Exception) -> None:
        print(f"  ! couldn't read {uri} ({error}); the next update tries it again", file=sys.stderr)
        self.row += 1
        if self.row == 5:
            raise RuntimeError("stopped after 5 failed pages in a row; the next update goes on from here") from error


def conference_tocs(seen: set[str]):
    """Every General Conference table of contents, the official list of who spoke; catches talks a speaker page misses.
    From EVERYONE_FROM on, every speaker's talk is saved. A table with a talk that failed is read again next update.
    Yields (uri to mark seen, record or None)."""
    strikes = Strikes()
    for year in range(1971, int(time.strftime("%Y")) + 1):
        for month in ("04", "10"):
            toc = f"/general-conference/{year}/{month}"
            everyone = f"{year}-{month}" >= EVERYONE_FROM
            key = f"{toc}?everyone" if everyone else toc  # its own key, so tables read for the roster alone get read again
            if key in seen:
                continue
            try:
                data = page(toc, listing=True)
            except OSError as e:
                strikes.failed(toc, e)
                continue
            strikes.row = 0
            if not data:
                continue  # a conference not held yet
            complete = True
            for uri, inner in re.findall(r'<a href="/study(/general-conference/\d{4}/\d{2}/[^"?#]+)[^>]*>(.*?)</a>', data["content"]["body"], re.S):
                byline = text_of(" ".join(BYLINE.findall(inner)))
                if uri not in seen and (everyone or any(name in byline for name in SPEAKERS.values())):
                    try:
                        hit = record(uri, "General Conference", everyone=everyone)
                    except OSError as e:
                        strikes.failed(uri, e)
                        complete = False
                        continue
                    strikes.row = 0
                    yield uri, hit
            if complete:
                yield key, None


def broadcasts(seen: set[str]):
    """Devotionals and other broadcasts. Yields (uri to mark seen, record or None)."""
    for event in walk(BROADCASTS_ROOT):
        if not event.startswith("/broadcasts/") or event in seen:
            continue
        data = page(event, listing=True)
        if not data:
            yield event, None  # single-talk events that only redirect on the website
            continue
        talks = sorted({t for t in re.findall(r'href="/study(/broadcasts/[^"?#]+)', data["content"]["body"]) if t.startswith(event + "/")})
        for talk in talks:
            if talk not in seen:
                yield talk, record(talk, "Church broadcast")
        yield event, None if talks else record(event, "Church broadcast")  # read again as a talk, without the <main> fallback


def magazine_articles(body: str):
    """Article uris in an issue's table of contents that may be by one of ours."""
    for attrs, uri, inner in re.findall(r'<li([^>]*)>\s*(?:<(?:article|div)\b[^>]*>\s*)*<a [^>]*?href="/study([^"?#]+)[^>]*>(.*?)</a>', body, re.S):
        if "general-conference" in attrs or "-session/" in uri or "local-pages" in uri:
            continue  # conference reprints and local news
        byline = text_of(" ".join(BYLINE.findall(inner)))
        leaders = re.findall(r'data-uri="/church/leader/([^"]+)"', inner)
        if any(s in SPEAKERS for s in leaders) or any(n in byline for n in SPEAKERS.values()) or any(l in byline for l in HIDDEN_AUTHOR_LABELS):
            yield uri


def essays(seen: set[str]):
    """The Gospel Topics essays, credited to the Church. Yields (uri to mark seen, record or None)."""
    index = get(f"{CHURCH}/study{ESSAYS_ROOT}?lang=eng")
    main = re.search(r"<main\b.*</main>", index, re.S)
    undated = []
    # Read from the index's own links: walk() would take each essay, under the index's path, for a sub-listing.
    for uri in dict.fromkeys(re.findall(rf'href="/study({re.escape(ESSAYS_ROOT)}/[^"?#]+)', main[0] if main else "")):
        slug = uri.rsplit("/", 1)[1]
        if uri in seen or slug == "essays":  # the introduction to the essays, not one of them
            continue
        if slug not in ESSAY_DATES:  # never guess a date; not marked seen, so the next run tries again
            undated.append(uri)
            continue
        data = page(uri)
        if not data:
            continue
        body, _ = citation_lines(data["content"]["body"])
        talk = read_talk(body)
        yield uri, ([CHURCH_SLUG], CHURCH_NAME, "Gospel Topics Essays", data["meta"]["title"], ESSAY_DATES[slug],
                    f"{CHURCH}/study{uri}?lang=eng", talk)
    if undated:  # after the rest are saved; fails the run so it's noticed
        raise ValueError(f"add the first-publication month of {', '.join(undated)} to ESSAY_DATES")


def citation_lines(body: str) -> tuple[str, str]:
    """A Church book or essay page without the citation lines above its text ("Mother in Heaven," Gospel Topics Essays),
    which aren't its words, and the short one's text ("Chapter 1: “Ask in Faith”")."""
    short = re.search(r'<p class="short-reference"[^>]*>(.*?)</p>', body, re.S)
    return re.sub(r'<p class="(?:short-)?reference"[^>]*>.*?</p>', "", body, flags=re.S), text_of(short[1]) if short else ""


def saints(seen: set[str]):
    """The chapters of Saints, credited to the Church. Yields (uri to mark seen, record or None)."""
    for contents, date in SAINTS.items():
        listing = get(f"{CHURCH}/study{contents}?lang=eng")
        main = re.search(r"<main\b.*</main>", listing, re.S)
        # Chapters only ("01-ask-in-faith", or "part-1/01-gather-up-a-company" from volume 2 on): not the title page, maps,
        # sources or index. Read from the contents page's own links, as walk() would take each chapter for a sub-listing.
        chapters = dict.fromkeys(re.findall(rf'href="/study({re.escape(contents)}/(?:part-\d+/)?\d+-[^"?#]+)', main[0] if main else ""))
        if not chapters:  # the layout changed: stop loudly rather than find nothing
            raise ValueError(f"no chapters on {contents}")
        for uri in chapters:
            if uri in seen:
                continue
            data = page(uri)
            if not data:
                continue
            body, heading = citation_lines(data["content"]["body"])
            if not heading:  # some chapters (volume 3, 20-35) have no citation lines, only <p class="title-number"> and <h1>
                number, name = re.search(r'<p class="title-number"[^>]*>(.*?)</p>', body, re.S), re.search(r"<h1\b[^>]*>(.*?)</h1>", body, re.S)
                heading = f"{text_of(number[1])}: {text_of(name[1])}" if number and name else data["meta"]["title"]
            volume = contents.rsplit("-v", 1)[1]
            yield uri, ([CHURCH_SLUG], CHURCH_NAME, "Saints", f"Saints, Volume {volume}, {heading or data['meta']['title']}", date,
                        f"{CHURCH}/study{uri}?lang=eng", read_talk(body))


# Come, Follow Me—For Home and Church (#75): one manual a year, for the year's book of scripture. Add next year's here:
# its contents page address and (book, year). Each is read once, like Saints.
COME_FOLLOW_ME = {
    "/manual/come-follow-me-for-home-and-church-book-of-mormon-2024": ("Book of Mormon", 2024),
    "/manual/come-follow-me-for-home-and-church-doctrine-and-covenants-2025": ("Doctrine and Covenants", 2025),
    "/manual/come-follow-me-for-home-and-church-old-testament-2026": ("Old Testament", 2026),
    "/manual/come-follow-me-for-home-and-church-new-testament-2027": ("New Testament", 2027),
}
ORGANIZING = re.compile(r"Singing Time|Meeting Agenda")  # appendices about running Primary or a class, not teaching
MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
WEEK = re.compile(rf"({'|'.join(MONTH_NAMES)}) (\d{{1,2}})\s*[–-]\s*(?:({'|'.join(MONTH_NAMES)}) )?\d")


def lesson_date(title: str, year: int) -> str:
    """A lesson's date, the first day of its week ("January 4–10. …" in 2027 is 2027-01-04; the first lesson,
    "December 28–January 3", starts in the year before), or the manual's year for a page without a week."""
    week = WEEK.match(title)
    if not week:
        return str(year)
    month = MONTH_NAMES.index(week[1]) + 1
    start = year - 1 if month == 12 and week[3] == "January" else year
    return f"{start}-{month:02}-{int(week[2]):02}"


def come_follow_me(seen: set[str]):
    """The Come, Follow Me manuals' lessons, introductions and appendices for parents and Primary, credited to the
    Church (#75). Yields (uri to mark seen, record or None)."""
    for contents, (book, year) in COME_FOLLOW_ME.items():
        listing = get(f"{CHURCH}/study{contents}?lang=eng")
        main = re.search(r"<main\b.*</main>", listing, re.S)
        pages = dict.fromkeys(re.findall(rf'href="/study({re.escape(contents)}/[^"?#]+)', main[0] if main else ""))
        if not pages:  # the layout changed: stop loudly rather than find nothing
            raise ValueError(f"no lessons on {contents}")
        for uri in pages:
            if uri in seen:
                continue
            data = page(uri)
            if not data:
                continue
            title = " ".join(data["meta"]["title"].split())
            title = re.sub(rf"^\d+(?=(?:{'|'.join(MONTH_NAMES)}) )", "", title)  # the Church's title "4May 6–12: …" (2024)
            if ORGANIZING.search(title):
                yield uri, None
                continue
            body, _ = citation_lines(data["content"]["body"])  # as fresh() reads it again
            yield uri, ([CHURCH_SLUG], CHURCH_NAME, "Come, Follow Me", f"Come, Follow Me—{book} {year}, {title}",
                        lesson_date(title, year), f"{CHURCH}/study{uri}?lang=eng", read_talk(body))


# Teachings of Presidents of the Church: one book per president, (speaker slug, name, year first printed). The year is the
# title page's first ©; chapters cite the 2011 reprint for many. Nelson's title page repeats Monson's © 2020: its chapters say 2023.
# Each chapter is credited to him: only its "Teachings of …" section, his own words, not the Church's opening or study
# questions. Read once, like Saints.
TEACHINGS = {
    "/manual/teachings-joseph-smith": ("joseph-smith", "Joseph Smith", "2007"),
    "/manual/teachings-brigham-young": ("brigham-young", "Brigham Young", "1997"),
    "/manual/teachings-john-taylor": ("john-taylor", "John Taylor", "2001"),
    "/manual/teachings-wilford-woodruff": ("wilford-woodruff", "Wilford Woodruff", "2004"),
    "/manual/teachings-of-presidents-of-the-church-lorenzo-snow": ("lorenzo-snow", "Lorenzo Snow", "2012"),  # chapters cite 2011
    "/manual/teachings-joseph-f-smith": ("joseph-f-smith", "Joseph F. Smith", "1998"),
    "/manual/teachings-heber-j-grant": ("heber-j-grant", "Heber J. Grant", "2002"),
    "/manual/teachings-george-albert-smith": ("george-albert-smith", "George Albert Smith", "2011"),  # chapters cite 2010
    "/manual/teachings-david-o-mckay": ("david-o-mckay", "David O. McKay", "2003"),
    "/manual/teachings-of-presidents-of-the-church-joseph-fielding-smith": ("joseph-fielding-smith", "Joseph Fielding Smith", "2013"),
    "/manual/teachings-harold-b-lee": ("harold-b-lee", "Harold B. Lee", "2000"),
    "/manual/teachings-spencer-w-kimball": ("spencer-w-kimball", "Spencer W. Kimball", "2006"),
    "/manual/teachings-of-presidents-of-the-church-ezra-taft-benson": ("ezra-taft-benson", "Ezra Taft Benson", "2014"),
    "/manual/teachings-of-presidents-of-the-church-howard-w-hunter": ("howard-w-hunter", "Howard W. Hunter", "2015"),
    "/manual/teachings-of-presidents-of-the-church-gordon-b-hinckley": ("gordon-b-hinckley", "Gordon B. Hinckley", "2016"),
    "/manual/teachings-of-presidents-of-the-church-thomas-s-monson": ("thomas-s-monson", "Thomas S. Monson", "2020"),
    "/manual/teachings-of-presidents-of-the-church-russell-m-nelson": ("russell-m-nelson", "Russell M. Nelson", "2023"),
}
PRESIDENTS = frozenset(slug for slug, _, _ in TEACHINGS.values())
TEACHINGS_CHAPTER = re.compile(r"/(?:chapter-\d+(?:-[^/]*)?|\d+-[^/]+)$")  # chapter-10, chapter-1-learning-by-faith, 01-repentance
TEACHINGS_START = re.compile(r"<h2\b[^>]*>(?:(?!</h2>).)*?Teachings of\b", re.S)  # a page-break <span> can come first
# What follows the teachings, to the footnotes, which stay: study questions, or in the Nelson book, lists of videos and talks.
CHAPTER_END = re.compile(r"<h2\b[^>]*>(?:(?!</h2>).)*?(?:Suggestions for Study|Videos|Related Talks).*?(?=<footer\b|$)", re.S)


def teachings_chapter(body: str) -> Reading:
    """A Teachings of Presidents of the Church chapter's "Teachings of …" section, through to its footnotes; nothing
    for a chapter without one, such as a biography the Church wrote."""
    body = citation_lines(body)[0]
    start = TEACHINGS_START.search(body)
    return read_talk(CHAPTER_END.sub("", body[start.start():]) if start else "")


def teachings_title(title: str, body: str) -> str:
    """A chapter's title with its name: the Monson book's page titles are "Chapter 10" alone, so its heading is added."""
    heading = re.search(r"<h1\b[^>]*>(.*?)</h1>", body, re.S)
    return f"{title}: {text_of(heading[1])}" if ":" not in title and heading else title


def teachings(seen: set[str]):
    """The chapters of the Teachings of Presidents of the Church books, each credited to its president.
    Yields (uri to mark seen, record or None)."""
    for contents, (slug, name, year) in TEACHINGS.items():
        listing = get(f"{CHURCH}/study{contents}?lang=eng")
        main = re.search(r"<main\b.*</main>", listing, re.S)
        # Chapters only: not the introduction, historical summary, life and ministry, list of visuals or index.
        chapters = [u for u in dict.fromkeys(re.findall(rf'href="/study({re.escape(contents)}/[^"?#]+)', main[0] if main else ""))
                    if TEACHINGS_CHAPTER.search(u)]
        if not chapters:  # the layout changed: stop loudly rather than find nothing
            raise ValueError(f"no chapters on {contents}")
        for uri in chapters:
            if uri in seen:
                continue
            data = page(uri)
            if not data:
                continue
            title = teachings_title(" ".join(data["meta"]["title"].split()), data["content"]["body"])
            yield uri, ([slug], name, "Teachings of Presidents of the Church", title, year, f"{CHURCH}/study{uri}?lang=eng",
                        teachings_chapter(data["content"]["body"]))


# Jesus the Christ: James E. Talmage's book, its preface and 42 chapters with his closing notes, credited to him for this
# book alone. Dated 1915, its first printing, not by the "first ©" rule above: the Church's printing says only © 2006.
JESUS_THE_CHRIST = "/manual/jesus-the-christ"
JESUS_THE_CHRIST_PAGES = ("preface", *(f"chapter-{n}" for n in range(1, 43)))  # not its title page or index
TALMAGE = "james-e-talmage"


def jesus_the_christ(seen: set[str]):
    """The preface and chapters of Jesus the Christ, each credited to James E. Talmage, read whole like Saints.
    Yields (uri to mark seen, record or None)."""
    for uri in (f"{JESUS_THE_CHRIST}/{p}" for p in JESUS_THE_CHRIST_PAGES):
        if uri in seen:
            continue
        data = page(uri)
        if not data:
            continue
        yield uri, ([TALMAGE], "James E. Talmage", "Jesus the Christ", " ".join(data["meta"]["title"].split()), "1915",
                    f"{CHURCH}/study{uri}?lang=eng", read_talk(citation_lines(data["content"]["body"])[0]))


# The proclamations, credited to the two councils as one speaker, not the Church or each signer (docs/adr/0002).
# (full title, date first given): the page titles are short, and only The Living Christ's page shows its date.
PROCLAMATIONS = {
    "/scriptures/the-family-a-proclamation-to-the-world/the-family-a-proclamation-to-the-world":
        ("The Family: A Proclamation to the World", "1995-09-23"),
    "/scriptures/the-living-christ-the-testimony-of-the-apostles/the-living-christ-the-testimony-of-the-apostles":
        ("The Living Christ: The Testimony of the Apostles", "2000-01-01"),
    "/scriptures/the-restoration-of-the-fulness-of-the-gospel-of-jesus-christ/a-bicentennial-proclamation-to-the-world":
        ("The Restoration of the Fulness of the Gospel of Jesus Christ: A Bicentennial Proclamation to the World", "2020-04-05"),
}
COUNCILS_SLUG, COUNCILS_NAME = "first-presidency-and-twelve", "The First Presidency and the Quorum of the Twelve Apostles"
# A proclamation read in General Conference that isn't one of the three: kept there, credited to the two councils (#132).
COUNCIL_TALKS = {"/general-conference/1980/04/proclamation"}  # the 150th anniversary proclamation, read by President Kimball
READ_BY = re.compile(r"<p\b[^>]*>\s*This proclamation was read by.*?</p>", re.S)  # the Church's note, not their words


def proclamation(body: str) -> Reading:
    """A proclamation's text without the Church's closing note on who read it aloud and where."""
    return read_talk(citation_lines(READ_BY.sub("", body))[0])


def proclamations(seen: set[str]):
    """The three proclamations, each credited to the First Presidency and the Twelve together. Read once.
    Yields (uri to mark seen, record or None)."""
    for uri, (title, date) in PROCLAMATIONS.items():
        if uri in seen:
            continue
        data = page(uri)
        if not data:
            continue
        yield uri, ([COUNCILS_SLUG], COUNCILS_NAME, "Proclamations", title, date, f"{CHURCH}/study{uri}?lang=eng",
                    proclamation(data["content"]["body"]))


BIBLE_DICTIONARY = "/scriptures/bd"
BIBLE_DICTIONARY_DATE = "2025"  # its introduction: "© 2013, 2025", the year of its latest revision (#57)


def bible_dictionary_entry(body: str) -> Reading:
    """An entry's text without the introduction's copyright line, out of the saved page too, so re-reading it gives the
    same paragraphs (#59). Used both when an entry is first read and by fresh() (#70)."""
    return read_talk(re.sub(r"<p\b[^>]*>(?:<span\b[^>]*>)?©.*?</p>", "", body, flags=re.S))


def bible_dictionary(seen: set[str]):
    """The Bible Dictionary's entries, credited to the Church, whatever their length (#57). Read once: a revision is
    picked up only by a one-time re-read. Yields (uri to mark seen, record or None)."""
    listing = get(f"{CHURCH}/study{BIBLE_DICTIONARY}?lang=eng")
    main = re.search(r"<main\b.*</main>", listing, re.S)
    entries = dict.fromkeys(re.findall(rf'href="/study({BIBLE_DICTIONARY}/[^"?#/]+)', main[0] if main else ""))
    if not entries:  # the layout changed: stop loudly rather than find nothing
        raise ValueError(f"no entries on {BIBLE_DICTIONARY}")
    for uri in entries:
        if uri in seen:
            continue
        data = page(uri)
        if not data:
            continue
        talk = bible_dictionary_entry(data["content"]["body"])
        yield uri, ([CHURCH_SLUG], CHURCH_NAME, "Bible Dictionary", f"Bible Dictionary, {data['meta']['title']}",
                    BIBLE_DICTIONARY_DATE, f"{CHURCH}/study{uri}?lang=eng", talk)


TOPICS = "/manual/gospel-topics"  # Topics and Questions (#132)
EMPTY = "?empty-since-"  # a key in seen: the month a Topics and Questions page was first found gone or empty
TOPICS_YEAR = re.compile(r"<cite>Topics and Questions</cite>\s*\((\d{4})\)")  # its citation line: "“Zion,” Topics and Questions (2023)"


def topics(seen: set[str]):
    """Topics and Questions: its topic pages and its pages on seeking answers and helping others with their questions,
    credited to the Church, a study aid like the Bible Dictionary, dated by the year it was last revised; read once.
    Not its study guides, nor a page that only points elsewhere, as to a Gospel Topics essay already held.
    Yields (uri to mark seen, record or None)."""
    listing = get(f"{CHURCH}/study{TOPICS}?lang=eng")
    main = re.search(r"<main\b.*</main>", listing, re.S)
    pages = [u for u in dict.fromkeys(re.findall(rf'href="/study({re.escape(TOPICS)}/[^"?#]+)', main[0] if main else ""))
             if not u.endswith("-study-guide")]
    if not pages:  # the layout changed: stop loudly rather than find nothing
        raise ValueError(f"no pages on {TOPICS}")
    strikes = Strikes()
    empty = dict(k.split(EMPTY) for k in seen if EMPTY in k)
    for uri in pages:
        if uri in seen:
            continue
        try:
            data = page(uri)
        except OSError as e:
            strikes.failed(uri, e)
            continue
        strikes.row = 0
        # Its citation line's year, or, on a page without one, its page data's (the two agree where both are given)
        year = data and (TOPICS_YEAR.search(data["content"]["body"]) or re.search(r'"datePublished":"(\d{4})', data["meta"]["structuredData"]))
        if not year:  # gone, empty, or no year to date it by (never guessed): tried again for two months, like a recent page
            if uri not in empty:
                yield f"{uri}{EMPTY}{time.strftime('%Y-%m')}", None
            elif months(time.strftime("%Y-%m")) - months(empty[uri]) >= 2:
                print(f"  ! nothing to read on {uri} for two months; not trying it again", file=sys.stderr)
                yield uri, None
            continue
        talk = read_talk(citation_lines(data["content"]["body"])[0])
        if all(t.startswith("See ") for _, t in talk.paras):
            yield uri, None
            continue
        yield uri, ([CHURCH_SLUG], CHURCH_NAME, "Topics and Questions", f"Topics and Questions, {data['meta']['title']}", year[1],
                    f"{CHURCH}/study{uri}?lang=eng", talk)


HANDBOOK = "/manual/general-handbook"
PREACH_MY_GOSPEL = "/manual/preach-my-gospel-2023"
STRENGTH_OF_YOUTH = "/manual/for-the-strength-of-youth"
# Books that change, so their current text is kept chapter by chapter (#55, #132): contents page -> (source, a page left out).
CURRENT = {
    HANDBOOK: ("General Handbook", "summary-of-recent-updates"),  # a list of changes, not the handbook
    PREACH_MY_GOSPEL: ("Preach My Gospel", None),
    STRENGTH_OF_YOUTH: ("For the Strength of Youth guide", "14-index"),  # a list of topic words, not the guide
}
RESCAN = "rescan:apostles-2000"  # a marker in seen: the listings below have been read again for the apostles back to 2000
LISTING = re.compile(r"/(general-conference|ensign|new-era|liahona|ftsoy|broadcasts/[^/]+)/(\d{4})(?:[/?]|$)")


def rescan_listings(con) -> None:
    """Once: forget the conference tables, magazine issues and broadcasts from 2000 on that were read before the roster
    grew to the apostles back to 2000 (#55), so the next run reads them for those names. Talks already saved are skipped
    as done; a run cut short leaves the rest unread, so the next one reads them."""
    if con.execute("SELECT 1 FROM seen WHERE uri = ?", (RESCAN,)).fetchone():
        return
    old = [(u,) for (u,) in con.execute("SELECT uri FROM seen") if (m := LISTING.match(u)) and m[2] >= "2000"]
    with con:
        con.executemany("DELETE FROM seen WHERE uri = ?", old)
        con.execute("INSERT INTO seen VALUES (?)", (RESCAN,))
    print(f"  reading {len(old):,} listings again for the apostles back to 2000 (once)")


RESCAN_1971 = "rescan:apostles-1971"  # a marker in seen: the conference tables before EVERYONE_FROM were forgotten for #132


def rescan_conferences(con) -> None:
    """Once: forget the conference tables and talks before EVERYONE_FROM, read before every apostle's conference talks
    from 1971 on were collected (#132), so the next run reads them for those names. Saved talks are skipped as done;
    a run cut short leaves the rest unread, so the next one reads them."""
    if con.execute("SELECT 1 FROM seen WHERE uri = ?", (RESCAN_1971,)).fetchone():
        return
    old = [(u,) for (u,) in con.execute("SELECT uri FROM seen")
           if (m := re.fullmatch(r"/general-conference/(\d{4})/(\d{2})(?:/[^?]+)?", u)) and f"{m[1]}-{m[2]}" < EVERYONE_FROM]
    with con:
        con.executemany("DELETE FROM seen WHERE uri = ?", old)
        con.execute("INSERT INTO seen VALUES (?)", (RESCAN_1971,))
    print(f"  reading {len(old):,} conference tables and talks again for the apostles back to 1971 (once)")


RECOPYRIGHT = "reread:copyright-lines"  # a marker in seen: talks saved with copyright lines were marked for re-reading


def reread_copyright_lines(con) -> None:
    """Once: mark the talks saved with a copyright line or image credit as a paragraph (#72) for the re-read, which
    reads them again with today's reader and replaces their paragraphs, footnotes and citations together."""
    if con.execute("SELECT 1 FROM seen WHERE uri = ?", (RECOPYRIGHT,)).fetchone():
        return
    urls = {url for url, text in con.execute("SELECT url, text FROM passages WHERE text LIKE '©%'") if is_source_note(text)}
    with con:
        con.executemany("DELETE FROM reread WHERE url = ?", [(u,) for u in urls])
        con.execute("INSERT INTO seen VALUES (?)", (RECOPYRIGHT,))
    print(f"  reading {len(urls):,} talks again without their copyright lines (once)")


def handbook_chapters(contents: str = HANDBOOK) -> list[str]:
    """A CURRENT book's chapter uris, from its contents page, read on every full run because it changes (#55)."""
    index = get(f"{CHURCH}/study{contents}?lang=eng")
    main = re.search(r"<main\b.*</main>", index, re.S)
    links = dict.fromkeys(re.findall(rf'href="/study({re.escape(contents)}/[^"?#]+)', main[0] if main else ""))
    chapters = [u for u in links if u.rsplit("/", 1)[1] != CURRENT[contents][1]]
    if not chapters:  # the layout changed: stop loudly, keeping the saved chapters
        raise ValueError(f"no chapters on {contents}")
    return chapters


def drop_talk(con, url: str) -> None:
    """Remove a saved talk's paragraphs, meanings, footnotes, citations and page. The caller holds the transaction."""
    # SQLite can hand a deleted row's id to the next row inserted, so its meaning must go with it.
    con.execute("DELETE FROM meanings WHERE tbl = 'passages' AND id IN (SELECT rowid FROM passages WHERE url = ?)", (url,))
    for table in ("passages", "footnotes", "citations", "pages", "reread"):
        con.execute(f"DELETE FROM {table} WHERE url = ?", (url,))


def update_handbook(con, contents: str = HANDBOOK) -> int:
    """For the General Handbook or another CURRENT book: save new chapters and replace any whose wording changed, dated by the month this version was first seen; an
    empty reading (a layout change) never replaces a saved chapter. A saved chapter no longer on the contents page
    (dropped, or moved to a new address) is removed, so retired policy isn't searched as current (#70). Returns how
    many were new or changed."""
    source = CURRENT[contents][0]
    chapters = handbook_chapters(contents)
    changed = 0
    for uri in chapters:
        data = page(uri)
        if not data:
            continue
        body, _ = citation_lines(data["content"]["body"])
        title, talk = f"{source}, {data['meta']['title']}", read_talk(body)
        url = f"{CHURCH}/study{uri}?lang=eng"
        old = [t for (t,) in con.execute("SELECT text FROM passages WHERE url = ? ORDER BY rowid", (url,))]
        if not talk.paras or old == [t for _, t in talk.paras]:
            continue
        with con:  # old wording out and new in together, so search sees one or the other
            drop_talk(con, url)
            save(con, CHURCH_SLUG, source, title, time.strftime("%Y-%m"), url, talk, CHURCH_NAME)
            if old:  # whats_new shows it as an update, not a new chapter
                con.execute("UPDATE added SET title = title || ' (updated)' WHERE rowid = last_insert_rowid()")
        changed += 1
    listed = {f"{CHURCH}/study{uri}?lang=eng" for uri in chapters}
    gone = con.execute("SELECT DISTINCT url, title FROM passages WHERE source = ?", (source,)).fetchall()
    for url, title in [(u, t) for u, t in gone if u not in listed]:
        with con:
            drop_talk(con, url)
        print(f"  removed {title}: no longer in {source}")
    return changed


def magazines(seen: set[str]):
    """Liahona (2021 on), Ensign, New Era and For the Strength of Youth. Yields (uri to mark seen, record or None)."""
    for root in MAGAZINE_ROOTS:
        for issue in walk(root):
            m = re.match(r"/(liahona|ensign|new-era|ftsoy)/(\d{4})/(\d{2})", issue)
            # Before 2021 the Liahona was an international edition that reprinted the Ensign and New Era.
            if not m or issue in seen or (m[1] == "liahona" and int(m[2]) < 2021):
                continue
            data = page(issue, listing=True)
            if not data:
                continue
            for uri in magazine_articles(data["content"]["body"]):
                if uri not in seen:
                    yield uri, record(uri, MAGAZINES[m[1]])
            yield issue, None


def scriptures(seen: set[str]):
    """The standard works, chapter by chapter. Yields (chapter uri, verse rows for the verses table). A chapter that
    can't be read now (gone, or its layout changed) is skipped, not marked seen, so the next update tries it again."""
    for vol, volume in VOLUMES.items():
        toc = get(f"{CHURCH}/study/scriptures/{vol}?lang=eng")
        for uri in sorted(set(re.findall(rf'"/study(/scriptures/{vol}/[a-z0-9-]+/(\d+))[?"]', toc))):
            uri, chapter = uri[0], int(uri[1])
            if uri in seen:
                continue
            data = page(uri)
            if not data:
                continue
            book = re.sub(r"\s+\d+$", "", " ".join(data["meta"]["title"].split()))  # "1\xa0Corinthians 13" -> "1 Corinthians"
            # Verse ids are p1, p2…, unlike chapter headings or "The End"; the id number is the verse number.
            found = [(int(a[1:]), t) for a, t in paragraphs(data["content"]["body"]) if a and re.fullmatch(r"p\d+", a)]
            numbered = [(v, t) for v, t in found if t.startswith(f"{v} ")]
            # Where verses are numbered, unnumbered ids are signatures and notes ("Joseph Smith.", Oliver Cowdery's
            # note after JS—H 1:75). The Official Declarations number nothing, so every paragraph stays.
            verses = [(v, t[len(str(v)) + 1:]) for v, t in numbered] if numbered else found
            url = f"{CHURCH}/study{uri}?lang=eng"
            yield uri, [(f"{book} {chapter}:{v}", t, volume, book, chapter, v, url, f"p{v}") for v, t in verses], data["content"]["body"]


VERSE_NOTE = re.compile(r'<li\b[^>]*\bdata-full-marker="(\d+)([a-z]+)"[^>]*>(.*?)</li>', re.S)  # "7c": verse 7, marker c
NOTE_KIND = re.compile(r'<span\b[^>]*\bdata-note-category="([^"]+)"[^>]*>')  # cross-ref, tg, trn, or, ie, jst…
NOTE_MARKER = re.compile(r'<a\b[^>]*\bhref="#note(\d+)_([a-z]+)"[^>]*>(.*?)</a>', re.S)  # wraps the word a note hangs on


def note_text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", fragment)).split())  # unlike text_of, "<i>ready</i>;" stays "ready;"


def verse_footnotes(body: str) -> tuple[list[tuple], list[tuple]]:
    """A chapter page's verse footnotes: (verse, marker, kind, word, text) for each kind of note in each footnote, and
    (verse, marker, kind, chapter link, verse or None for a whole chapter, named) for each verse a note links. A link's
    id names every verse to read ("p11-p13"), its #fragment the one the Church points at: that one is the named verse."""
    words = {(int(v), m): note_text(w) for v, m, w in NOTE_MARKER.findall(body)}
    notes, links = [], []
    for v, m, note in VERSE_NOTE.findall(body):
        parts = NOTE_KIND.split(note)  # [before, kind, its text, kind, its text…]; a note can hold several kinds
        for kind, part in zip(parts[1::2], parts[2::2]):
            notes.append((int(v), m, kind, words.get((int(v), m)), note_text(part)))
            for href in re.findall(r'href="([^"]*)"', part):
                if hit := cited(html.unescape(href)):
                    named = re.search(r"#p(\d+)$", href)
                    named = int(named[1]) if named else None
                    links += [(int(v), m, kind, hit[0], t, t is not None and t == named) for t in hit[1] or [named]]
    return notes, list(dict.fromkeys(links))  # a note can link the same verse twice


def store_chapter(con, url: str, body: str) -> None:
    """Save a chapter's verse footnotes, cross-references and page, replacing any from an earlier reading."""
    notes, links = verse_footnotes(body)
    con.execute("DELETE FROM verse_footnotes WHERE url = ?", (url,))
    con.execute("DELETE FROM verse_links WHERE url = ?", (url,))
    con.executemany("INSERT INTO verse_footnotes VALUES (?,?,?,?,?,?)", [(url, *n) for n in notes])
    con.executemany("INSERT INTO verse_links VALUES (?,?,?,?,?,?,?)", [(url, *k) for k in links])
    con.execute("INSERT OR REPLACE INTO pages VALUES (?,?)", (url, zlib.compress(body.encode())))


def chapter_footnotes(con) -> bool:
    """Read the footnotes of every chapter saved before they were kept, once (#124). A chapter's page in pages marks it
    done, so a stopped update resumes where it left off. True unless a chapter failed: it waits for the next update
    while the rest go on, and so does a chapter the site no longer has."""
    todo = [u for (u,) in con.execute("SELECT DISTINCT url FROM verses WHERE url NOT IN (SELECT url FROM pages) ORDER BY url")]
    if todo:
        print(f"Reading {len(todo)} chapters again for their verse footnotes (once)")
    failed, errors = False, 0
    for url in todo:
        try:
            data = page(url.split("/study", 1)[1].split("?")[0])
            if data:
                with con:
                    store_chapter(con, url, data["content"]["body"])
            errors = 0
        except Exception as e:  # a request or page-layout error: left without a page, so the next update tries it again
            print(f"  ! couldn't read the footnotes of {url}: {e}", file=sys.stderr)
            failed, errors = True, errors + 1
            if errors == 5:
                print("  ! stopped after 5 errors in a row; the next update goes on from here", file=sys.stderr)
                return False
    return not failed


def months(date: str) -> int:
    year, month = date.split("-")[:2]
    return int(year) * 12 + int(month)


def reprint(con, slug, src, title, date) -> bool:
    """A magazine's reprint of a conference talk we already have: same speaker and title, within three months after."""
    if src not in MAGAZINES.values() or not date:
        return False
    rows = con.execute(
        "SELECT DISTINCT date FROM passages WHERE source = 'General Conference' AND speaker = ? AND title = ?", (slug, title)
    )
    return any(0 <= months(date) - months(d) <= 3 for (d,) in rows)


def store(con, url, src, talk: Reading):
    """Save a talk's footnotes, citations and page HTML, replacing any from an earlier reading."""
    con.execute("DELETE FROM footnotes WHERE url = ?", (url,))
    con.execute("DELETE FROM citations WHERE url = ?", (url,))
    con.executemany("INSERT INTO footnotes VALUES (?,?,?,?)", [(url, *note) for note in talk.notes])
    con.executemany("INSERT INTO citations VALUES (?,?,?,?,?)", [(url, *c) for c in citations(con, src, talk)])
    con.execute("INSERT OR REPLACE INTO pages VALUES (?,?)", (url, zlib.compress(talk.html.encode())))
    if talk.complete and con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():  # else re-read it next update
        con.execute("INSERT OR IGNORE INTO reread VALUES (?)", (url,))


def fresh(url: str) -> Reading | None:
    """A saved talk's page read again, or None if it's gone or has no text now."""
    if url.startswith(BYU):
        hit = speech(url)
        return byu_talk(url, hit["content"]["rendered"]) if hit else None
    uri = url.split("/study", 1)[1].split("?")[0]
    data = page(uri)
    if not data:
        return None
    if uri.startswith(BIBLE_DICTIONARY + "/"):  # as bible_dictionary() reads it (#70)
        return bible_dictionary_entry(data["content"]["body"])
    if uri in PROCLAMATIONS:  # as proclamations() reads it: no closing note
        return proclamation(data["content"]["body"])
    if any(uri.startswith(book + "/") for book in TEACHINGS):  # as teachings() reads it: no study questions
        return teachings_chapter(data["content"]["body"])
    return read_talk(citation_lines(data["content"]["body"])[0])  # as essays() and saints() read them


def reread(con) -> bool:
    """Read every talk saved before footnotes and citations were kept again, once (docs/adr/0001), and set the
    database's version when none is left. Each talk's paragraphs are replaced in one transaction, so search sees
    the old ones or the new, never neither. True when every talk is done."""
    if not con.execute("SELECT 1 FROM verses LIMIT 1").fetchone():
        return False  # citations are checked against the verses; the scriptures come first next run
    todo = con.execute("SELECT DISTINCT url, source FROM passages WHERE url NOT IN (SELECT url FROM reread) ORDER BY url").fetchall()
    if todo:
        print(f"Re-reading {len(todo)} saved talks for footnotes and citations (once)")
    errors = 0
    for url, src in todo:
        try:
            talk = fresh(url)
        except Exception as e:  # a request error: left unmarked, so the next update tries it again
            print(f"  ! couldn't re-read {url}: {e}", file=sys.stderr)
            errors += 1
            if errors == 5:
                print("  ! stopped after 5 errors in a row; the next update goes on from here", file=sys.stderr)
                return False
            continue
        errors = 0
        with con:
            if talk and talk.paras:
                copies = con.execute("SELECT DISTINCT title, speaker, name, source, date FROM passages WHERE url = ?", (url,)).fetchall()
                # SQLite can hand a deleted row's id to the next row inserted, so its meaning must go with it.
                con.execute("DELETE FROM meanings WHERE tbl = 'passages' AND id IN (SELECT rowid FROM passages WHERE url = ?)", (url,))
                con.execute("DELETE FROM passages WHERE url = ?", (url,))
                con.executemany(
                    "INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)",
                    [(title, text, slug, name, source, date, url, anchor) for title, slug, name, source, date in copies for anchor, text in talk.paras],
                )
                store(con, url, src, talk)
            else:  # removed from the site since it was saved: keep the text we have
                print(f"  ! {url} is gone or empty now; kept its saved text", file=sys.stderr)
                con.execute("INSERT OR IGNORE INTO reread VALUES (?)", (url,))
    left = con.execute("SELECT COUNT(DISTINCT url) FROM passages WHERE url NOT IN (SELECT url FROM reread)").fetchone()[0]
    if not left:
        con.execute(f"PRAGMA user_version = {VERSION}")
    return not left


def conference_speakers(con) -> dict[str, str]:
    """Each conference speaker off the roster (credited with a General Conference talk from EVERYONE_FROM on), with the
    name they're credited with there. A joint talk's name holds everyone's, so it never names one speaker."""
    rows = con.execute("SELECT speaker, name, MAX(date) FROM passages WHERE source = 'General Conference' AND date >= ? "
                       "AND name NOT LIKE '% and %' GROUP BY speaker ORDER BY speaker", (EVERYONE_FROM,))  # MAX: the latest name
    return {slug: name for slug, name, _ in rows if slug not in SPEAKERS}


def save(con, slug, src, title, date, url, talk: Reading, shown=None):
    """Store a talk under one of our speakers; shown names everyone on a joint talk."""
    if not talk.paras:
        return  # audio- or video-only: nothing to search, and leaving it unsaved means a later transcript is picked up
    shown = shown or SPEAKERS[slug]
    con.executemany(
        "INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)",
        [(title, text, slug, shown, src, date, url, anchor) for anchor, text in talk.paras],
    )
    store(con, url, src, talk)  # a joint talk's second speaker replaces the first's rows with the same ones
    con.execute("INSERT INTO added (url, speaker, name, source, date, title) VALUES (?,?,?,?,?,?)", (url, slug, shown, src, date, title))
    print(f"  {date}  {shown}: {title}  ({len(talk.paras)} paragraphs)")


def save_record(con, hit):
    """Save a record() result under each of our speakers on it, skipping magazine reprints of their conference talks."""
    slugs, shown, src, title, date, url, talk = hit
    for slug in slugs:
        if in_range(slug, date, src) and not reprint(con, slug, src, title, date):  # in_range: a roster start date (#55)
            save(con, slug, src, title, date, url, talk, shown)


def meanings_step(con) -> None:
    """fill_meanings, where a failure (no internet for the first model download, say) only means search stays
    keyword-only for now: the server notices missing meanings and runs this again."""
    try:
        fill_meanings(con)
    except Exception as e:
        print(f"  ! meanings stopped: {e}; search uses keywords alone until they're filled in", file=sys.stderr)


# Copies of prophets.db live in a private repo, never this public one: the talks are licensed for personal,
# noncommercial use; anyone who asks through the access-request form and agrees to that gets read-only access (#34, #38).
DATA_REPO = os.environ.get("PROPHETS_DATA_REPO") or "prophets-mcp/prophets-mcp-data"
KEEP_SNAPSHOTS = 3
SNAPSHOT_FILE = "prophets.db.gz"


def gh(*args: str) -> str:
    """Run the GitHub CLI and return what it prints; a failure stops with its message."""
    done = subprocess.run(["gh", *args], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"gh {' '.join(args[:2])} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def snapshot() -> None:
    """Upload a compact, compressed copy of prophets.db as today's release in DATA_REPO, keeping the newest KEEP_SNAPSHOTS."""
    if not DB.exists():
        sys.exit(f"There's no {DB} to copy.")
    lock = hold_lock()  # held until this process exits, so an update can't write mid-copy
    if lock is None:
        sys.exit("An update is running. Make the copy when it finishes.")
    with tempfile.TemporaryDirectory() as tmp:
        copy, packed = Path(tmp, "prophets.db"), Path(tmp, SNAPSHOT_FILE)
        with sqlite3.connect(DB) as con:
            con.execute("VACUUM INTO ?", (str(copy),))  # a consistent copy without free pages
            talks = con.execute("SELECT COUNT(DISTINCT url) FROM passages").fetchone()[0]
        if not talks:  # an empty file the server made on a new computer; uploading it would push out the good copies
            sys.exit(f"{DB} has no talks, so nothing was uploaded. Restore or download talks first.")
        with open(copy, "rb") as src, gzip.open(packed, "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst)
        tag = time.strftime("db-%Y-%m-%d")
        notes = f"{talks:,} talks. Personal, noncommercial use only."
        if tag in releases():
            gh("release", "upload", tag, str(packed), "--clobber", "--repo", DATA_REPO)  # a second copy the same day replaces the first
            gh("release", "edit", tag, "--notes", notes, "--repo", DATA_REPO)  # and its talk count with it (#70)
        else:
            gh("release", "create", tag, str(packed), "--repo", DATA_REPO, "--title", tag, "--notes", notes)
        print(f"Uploaded {tag} ({packed.stat().st_size / 1e6:.0f} MB, {talks:,} talks) to {DATA_REPO}")
    for old in releases()[KEEP_SNAPSHOTS:]:
        gh("release", "delete", old, "--yes", "--cleanup-tag", "--repo", DATA_REPO)
        print(f"Deleted the older copy {old}")


def releases() -> list[str]:
    """The snapshot tags in DATA_REPO, newest first (db-YYYY-MM-DD sorts by date)."""
    tags = json.loads(gh("release", "list", "--repo", DATA_REPO, "--limit", "100", "--json", "tagName") or "[]")
    return sorted((t["tagName"] for t in tags if t["tagName"].startswith("db-")), reverse=True)


def restore(source: str | None = None) -> None:
    """Put a copy of prophets.db in place, from the newest release in DATA_REPO or from a file (.db or .db.gz); never
    over an existing database, and only after SQLite finds it undamaged."""
    if DB.exists():
        sys.exit(f"{DB} already exists, so nothing was changed. Restore before adding the server to Claude (it creates an "
                 f"empty one), or move the existing file aside first.")
    with tempfile.TemporaryDirectory() as tmp:
        if source is None:
            newest = releases()
            if not newest:
                sys.exit(f"No copies in {DATA_REPO} yet. Make one with: uv run fetch.py --snapshot")
            gh("release", "download", newest[0], "--pattern", SNAPSHOT_FILE, "--dir", tmp, "--repo", DATA_REPO)
            source = str(Path(tmp, SNAPSHOT_FILE))
            print(f"Downloaded {newest[0]} from {DATA_REPO}")
        incoming = DB.with_name(DB.name + ".restoring")
        with open(source, "rb") as f:
            packed = f.read(2) == b"\x1f\x8b"  # gzip's magic number
        try:
            with (gzip.open if packed else open)(source, "rb") as src, open(incoming, "wb") as dst:
                shutil.copyfileobj(src, dst)
            with closing(sqlite3.connect(f"file:{incoming}?mode=ro", uri=True)) as con:  # closed: Windows can't move an open file
                ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                talks = con.execute("SELECT COUNT(DISTINCT url) FROM passages").fetchone()[0] if ok else 0
        except (OSError, EOFError, sqlite3.DatabaseError):  # a broken .gz or a file that isn't a database
            ok = talks = False
        if not ok or not talks:
            incoming.unlink(missing_ok=True)
            sys.exit(f"{source} isn't an undamaged prophets.db copy with talks in it, so nothing was changed.")
        if DB.exists():  # 13: the server started during the download and made one; don't swap it out from under it
            incoming.unlink()
            sys.exit(f"{DB} appeared while restoring, so nothing was changed. Quit Claude, move it aside, and restore again.")
        os.replace(incoming, DB)
    print(f"Restored {DB} ({talks:,} talks). The next update adds anything newer.")


def listed(con: sqlite3.Connection, sources) -> bool:
    """Read sources listed by event or issue, saving what's new; True if one stopped early."""
    failed = False
    seen = {uri for (uri,) in con.execute("SELECT uri FROM seen")}
    saved = {url for (url,) in con.execute("SELECT DISTINCT url FROM passages")}  # fresh: includes this run's saves
    seen |= {url.split("/study", 1)[1].split("?")[0] for url in saved if "/study/" in url}
    for source in sources:
        print(source.__name__.capitalize())
        try:
            for uri, hit in source(seen):
                if hit:
                    save_record(con, hit)
                if uri:
                    seen.add(uri)  # not again this run, either way
                    if hit or not recent(uri):  # a recent page may still change, so only remember it once saved
                        con.execute("INSERT OR IGNORE INTO seen VALUES (?)", (uri,))
                con.commit()
        except Exception as e:  # network or page-layout error; rerunning resumes where it stopped
            print(f"  ! {source.__name__} stopped: {e}", file=sys.stderr)
            failed = True
    return failed


def main():
    if sys.argv[1:2] == ["--snapshot"]:
        return snapshot()
    if sys.argv[1:2] == ["--restore"]:
        return restore(sys.argv[2] if len(sys.argv) > 2 else None)
    if sys.argv[1:] == ["--meanings"]:  # what the server runs when only meanings are missing
        lock = hold_lock()
        if lock is None:
            sys.exit("Another update is already running. Try again when it finishes.")
        meanings_step(connect())
        return
    if sys.argv[1:] == ["--conference"]:  # the server's light daily retry after General Conference until its talks are in (#127)
        lock = hold_lock()
        if lock is None:
            sys.exit("Another update is already running. Try again when it finishes.")
        con = connect()
        started = con.execute("SELECT datetime('now')").fetchone()[0]
        print(f"Conference check started {started} UTC", flush=True)
        failed = listed(con, (conference_tocs,))  # the new conference's table, and its talks once their text is out
        meanings_step(con)
        new = con.execute("SELECT COUNT(DISTINCT url) FROM added WHERE at >= ?", (started,)).fetchone()[0]
        print(f"Conference check finished: {new} new talks" + (" (stopped early; the next check picks up the rest)" if failed else ""))
        return
    slugs = sys.argv[1:] or list(SPEAKERS)
    if unknown := [s for s in slugs if s not in SPEAKERS]:
        sys.exit(f"Unknown speaker(s): {', '.join(unknown)}. Choose from: {', '.join(SPEAKERS)}")
    lock = hold_lock()  # held until this process exits
    if lock is None:
        sys.exit("Another update is already running. Try again when it finishes.")
    con = connect()
    started = con.execute("SELECT datetime('now')").fetchone()[0]
    print(f"Update started {started} UTC", flush=True)  # the log is appended to, so mark where each run begins
    done = {url for (url,) in con.execute("SELECT DISTINCT url FROM passages")}
    done |= {url for (url,) in con.execute(f"SELECT uri FROM seen WHERE uri LIKE '{BYU}/%'")}  # out of range, known
    failed = False
    full = not sys.argv[1:]
    if full:  # first, because saving a talk checks its citations against the verses
        print("Scriptures")
        chapters = 0
        try:
            # Scripture text doesn't change, so a saved chapter is never fetched again.
            for uri, rows, body in scriptures({uri for (uri,) in con.execute("SELECT uri FROM seen")}):
                con.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", rows)
                if rows:  # with its footnotes, so a new library downloads each chapter only once
                    store_chapter(con, rows[0][6], body)
                con.execute("INSERT OR IGNORE INTO seen VALUES (?)", (uri,))
                con.commit()
                chapters += bool(rows)
        except Exception as e:  # network or page-layout error; rerunning resumes where it stopped
            con.rollback()  # half a chapter left for a later commit would be saved again next run
            print(f"  ! scriptures stopped: {e}", file=sys.stderr)
            failed = True
        print(f"  {chapters} new chapters")
    for slug in slugs:
        print(SPEAKERS[slug])
        for source in (conference,) if slug in CONFERENCE_ONLY else (conference, byu):
            try:
                for hit in source(slug, done):
                    if source is conference:  # credited from the page, maybe to several of ours
                        save_record(con, hit)
                        done.add(hit[5])
                    elif in_range(slug, hit[2], hit[0]):
                        save(con, slug, *hit)
                    else:  # a speech before this speaker's start: remembered, so it isn't fetched every week
                        con.execute("INSERT OR IGNORE INTO seen VALUES (?)", (hit[3],))
                    con.commit()
            except Exception as e:  # network or page-layout error; rerunning resumes where it stopped
                print(f"  ! {source.__name__} stopped: {e}", file=sys.stderr)
                failed = True
        talks = con.execute("SELECT source, COUNT(DISTINCT url) FROM passages WHERE speaker = ? GROUP BY source", (slug,))
        print("  total:", ", ".join(f"{n} {src}" for src, n in talks) or "nothing")

    # These sources are listed by event or issue, not by speaker, so they run only on a full run.
    if full:
        rescan_listings(con)
        reread_copyright_lines(con)  # the re-read itself runs near the end of this run
        rescan_conferences(con)
        failed |= listed(con, (conference_tocs, broadcasts, magazines, essays, topics, saints, bible_dictionary, come_follow_me, teachings, jesus_the_christ, proclamations))
        for contents, (source, _) in CURRENT.items():
            print(source)
            try:
                print(f"  {update_handbook(con, contents)} chapters new or changed")
            except Exception as e:  # network or page-layout error; the saved chapters stay as they are
                print(f"  ! {source} stopped: {e}", file=sys.stderr)
                failed = True
        # After the conference tables, so a speaker first heard at this conference gets their BYU speeches this run.
        print("BYU Speeches by conference speakers")
        done = {url for (url,) in con.execute("SELECT DISTINCT url FROM passages")}
        for slug, name in conference_speakers(con).items():
            try:
                for hit in byu(slug, done):
                    save(con, slug, *hit, shown=name)
                    con.commit()
            except Exception as e:  # network or page-layout error (no BYU page at all is byu()'s to skip); rerunning resumes
                print(f"  ! BYU Speeches for {name} stopped: {e}", file=sys.stderr)
                failed = True
        print("Popular BYU speeches")  # after the others, so a speech another rule collects is saved under that rule
        try:
            for slug, name, hit in popular_byu({url for (url,) in con.execute("SELECT DISTINCT url FROM passages")}):
                save(con, slug, *hit, shown=name)
                con.commit()
        except Exception as e:  # network or page-layout error; rerunning resumes where it stopped
            print(f"  ! popular BYU speeches stopped: {e}", file=sys.stderr)
            failed = True
        print("Verse footnotes")
        try:
            failed |= not chapter_footnotes(con)
        except Exception as e:  # a database error; rerunning resumes where it stopped
            print(f"  ! verse footnotes stopped: {e}", file=sys.stderr)
            failed = True
        try:
            failed |= not reread(con)
        except Exception as e:  # a database or page-layout error; rerunning resumes where it stopped
            print(f"  ! re-reading stopped: {e}", file=sys.stderr)
            failed = True
        if not failed:
            CHECKED.touch()  # the weekly update waits another week; a cut-off or failed run never gets here, so it retries
    meanings_step(con)
    new = con.execute("SELECT COUNT(DISTINCT url) FROM added WHERE at >= ?", (started,)).fetchone()[0]
    print(f"Update finished: {new} new talks and articles" + (" (stopped early; the next run picks up the rest)" if failed else ""))


if __name__ == "__main__":
    main()
