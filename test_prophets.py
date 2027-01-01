"""Self-check for the parser, author matching, search and update safety. Run: uv run test_prophets.py"""
import asyncio
import contextlib
import io
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import zlib
from contextlib import closing
from unittest import mock
import datetime

import numpy as np

os.environ["PROPHETS_DB"] = os.path.join(tempfile.mkdtemp(), "prophets.db")  # never touch the real index or lock

import fetch  # noqa: E402
from fetch import CALLINGS, SPEAKERS, connect, credits, hold_lock, magazine_articles, page, paragraphs, recent, record, reprint, walk  # noqa: E402
import server  # noqa: E402
from server import list_sources, lookup_verses, recent_additions, search_passages, search_verses, talk_text  # noqa: E402

# The update lock: one holder at a time, and the operating system frees it when the holder exits, even on a crash.
first = hold_lock()
assert first is not None and hold_lock() is None
first.close()
holder = "import fetch, sys, time; lock = fetch.hold_lock(); print('locked' if lock else 'busy', flush=True); time.sleep(60)"
child = subprocess.Popen([sys.executable, "-c", holder], cwd=os.path.dirname(os.path.abspath(fetch.__file__)), env=os.environ, stdout=subprocess.PIPE, text=True)
assert child.stdout.readline().strip() == "locked"
assert hold_lock() is None, "another process's update must block this one"
child.kill()  # like a crash: no cleanup runs
child.wait()
again = hold_lock()
assert again is not None, "a crashed update must not leave the lock held"
again.close()

# Only "not found" means a page is gone; a server error stops the run so it's retried, instead of skipping the page forever.
def fake_site(pages=None, error=404):
    """A stand-in for fetch.get: Gospel Library pages by uri; any other page answers with the error."""
    def get(url):
        uri = url.split("/study", 1)[-1].split("?")[0]
        if pages and uri in pages:
            return pages[uri]
        raise urllib.error.HTTPError(url, error, "test", None, None)
    return get

real_get = fetch.get
fetch.get = fake_site()
assert page("/gone") is None
assert list(walk("/magazines/x/2020", top=False)) == []  # a missing sub-listing is skipped
try:
    list(walk("/magazines/moved"))
    raise AssertionError("a missing top listing must stop the run")
except urllib.error.HTTPError:
    pass
fetch.get = fake_site(error=503)
try:
    page("/busy")
    raise AssertionError("a server error must stop the run")
except urllib.error.HTTPError:
    pass
fetch.get = fake_site({"/odd": "<html><title>Odd</title><body>No main content</body></html>"})
assert page("/odd") is None  # a page with no text is skipped
# A talk without an <article> naming it is skipped rather than read from <main>; only a listing falls back to <main>.
fetch.get = fake_site({"/moved": '<html><main><nav>Menu</nav><article data-uri="/other"><p id="p1">Related</p></article></main></html>'})
assert page("/moved") is None
assert page("/moved", listing=True)["content"]["body"].startswith("<main>")
# The live pages drop the space between two footnoted words (D&C 19:6); page() puts it back.
dc19 = "/scriptures/dc-testament/dc/19"
fetch.get = fake_site({dc19: f'<main><article data-uri="{dc19}"><p class="verse" id="p6">6 but it is written '
    '<a class="study-note-ref" href="#note6_b"><sup class="marker" data-value="b"></sup><em>endless</em></a><em></em>'
    '<a class="study-note-ref" href="#note6_c"><sup class="marker" data-value="c"></sup><em>torment</em></a><em>.</em></p></article></main>'})
assert paragraphs(page(dc19)["content"]["body"]) == [("p6", "6 but it is written endless torment.")], paragraphs(page(dc19)["content"]["body"])

# The Church retired its page API in December 2026 (issue #21): a talk is read from its web page, trimmed here from
# "Divine Helps for Mortality". The talk is the <article> naming the page; footnotes are <li data-full-marker> in its footer,
# while a numbered list in the talk itself stays text.
oaks = "/general-conference/2025/04/47oaks"
fetch.get = fake_site({oaks: (
    '<html><body><svg role="img"><title>Close</title></svg><title>Divine Helps for Mortality</title><script type="application/ld+json">'
    '{"@type":"Article","mainEntity":{"author":{"@type":"Person","name":"Dallin H. Oaks","url":"/church/leader/dallin-h-oaks"}}}</script>'
    '<main><nav><a href="/study/general-conference/2025/04?lang=eng">April 2025</a></nav>'
    f'<article class="global-template-mobile_lesson" data-uri="{oaks}" lang="en"><header>'
    '<p class="author-name" data-aid="1" id="p_ufX5O">By President Dallin H. Oaks</p><p class="author-role" id="p_qwspT">First Counselor in the First Presidency</p>'
    '<p class="kicker" data-aid="2" id="p_qEJcB">Our Heavenly Father’s plan provides helps to guide us through our mortal journeys.</p></header>'
    '<div class="body-block"><section><p data-aid="3" id="p_fNQkg">There we existed as spirit children of God.'
    '<a class="note-ref" href="#note1"><sup class="marker" data-value="1" aria-label="1"></sup></a></p>'
    '<ol><li data-full-marker="1."><p id="p_list1">A numbered point of the talk.</p></li></ol></section></div>'
    '<footer class="oXBNMG_wrapper inlineFootnotes"><ul class="oXBNMG_footnotes"><li data-full-marker="1."><p data-aid="4" id="p_wB2gh">See '
    '<a class="scripture-ref" href="/study/scriptures/pgp/abr/3?lang=eng&amp;id=p22#p22">Abraham 3:22</a>.</p></li></ul></footer>'
    '</article><article class="tile"><p id="p_rel">Related reading</p></article></main></body></html>')})
data = page(oaks)
assert data["meta"]["title"] == "Divine Helps for Mortality", data["meta"]
assert credits(data) == (["dallin-h-oaks"], "Dallin H. Oaks"), credits(data)
reading = fetch.read_talk(data["content"]["body"])
assert reading.paras == [("p_qEJcB", "Our Heavenly Father’s plan provides helps to guide us through our mortal journeys."),
                         ("p_fNQkg", "There we existed as spirit children of God."), ("p_list1", "A numbered point of the talk.")], reading.paras
assert reading.notes == [(2, 1, "See Abraham 3:22.")], reading.notes
assert (2, 1, "/study/scriptures/pgp/abr/3?lang=eng&id=p22#p22") in reading.links, reading.links

# Listings are read from the page too: a link under the listing is a sub-listing to follow, a link above it is the
# breadcrumb trail, and anything else is an item.
fetch.get = fake_site({
    "/magazines/liahona": '<html><main><nav><a href="/study/magazines?lang=eng">Magazines</a></nav>'
                          '<a href="/study/magazines/liahona/2025?lang=eng">2025</a><a href="/study/liahona/2026/01?lang=eng">January</a></main></html>',
    "/magazines/liahona/2025": '<html><main><a href="/study/magazines/liahona?lang=eng">Liahona</a>'
                               '<a href="/study/liahona/2025/11?lang=eng">November</a><a href="/study/liahona/2025/11?lang=eng">November</a></main></html>',
})
assert list(walk("/magazines/liahona")) == ["/liahona/2025/11", "/liahona/2026/01"], list(walk("/magazines/liahona"))

# Gospel Topics essays (issue #25): listed by the index's own links, the introduction skipped, credited to the Church, dated
# from ESSAY_DATES, the citation lines above each left out. An essay without a date is skipped and fails the run at the end.
essay = "/manual/gospel-topics-essays/mother-in-heaven"
fetch.get = fake_site({
    "/manual/gospel-topics-essays": '<html><main><a href="/study/church-history?lang=eng">Church History</a>'
        + "".join(f'<a href="/study/manual/gospel-topics-essays/{e}?lang=eng">{e}</a>' for e in ("essays", "race-and-the-priesthood", "mother-in-heaven", "a-new-essay"))
        + "</main></html>",
    essay: f'<html><title>Mother in Heaven</title><main><article data-uri="{essay}">'
        '<p class="reference" id="reference1">“Mother in Heaven,” <cite>Gospel Topics Essays</cite> (2016)</p>'
        '<p class="short-reference" id="short_reference1">“Mother in Heaven,” <cite>Gospel Topics Essays</cite></p>'
        '<div class="body-block"><p id="p_a">All human beings are beloved spirit children of heavenly parents.'
        '<a class="note-ref" href="#note1"><sup class="marker" data-value="1"></sup></a></p></div>'
        '<footer><ul><li data-full-marker="1."><p id="p_n1">See Jeremiah 7:18.</p></li></ul></footer></article></main></html>',
})
found = []
try:
    for item in fetch.essays({"/manual/gospel-topics-essays/race-and-the-priesthood"}):
        found.append(item)
    raise AssertionError("an essay without a date must fail the run")
except ValueError as e:
    assert "a-new-essay" in str(e), e
assert [uri for uri, _ in found] == [essay], found
slugs, shown, src, title, date, url, talk = found[0][1]
assert (slugs, shown, src, title, date) == (["church"], "The Church of Jesus Christ of Latter-day Saints", "Gospel Topics Essays", "Mother in Heaven", "2015-10")
assert talk.paras == [("p_a", "All human beings are beloved spirit children of heavenly parents.")], talk.paras
assert talk.notes == [(1, 1, "See Jeremiah 7:18.")], talk.notes  # still ¶1 with the citation lines gone

# Saints (issue #29): chapters only, read from each volume's contents page, titled from the short citation line, dated by volume.
v1, v2 = "/history/saints-v1", "/history/saints-v2"
chapter = f"{v1}/01-ask-in-faith"
contents = lambda vol, chapters: ('<html><main>' + "".join(f'<a href="/study{vol}/{c}?lang=eng">{c}</a>' for c in ("title-page", "preface", *chapters, "sources", "index"))
                                  + "</main></html>")
real_saints = fetch.SAINTS
fetch.SAINTS = {v1: "2018-09", v2: "2020-02"}
fetch.get = fake_site({
    v1: contents(v1, ["01-ask-in-faith", "02-hear-him"]),
    v2: contents(v2, ["part-1/part-1", "part-1/01-gather-up-a-company"]),  # from volume 2, chapters sit under their part
    chapter: f'<html><title>01 Ask in Faith</title><main><article data-uri="{chapter}">'
        '<p class="reference" id="reference1">“Ask in Faith,” chapter 1 of <cite>Saints, Volume 1</cite> (2018)</p>'
        '<p class="short-reference" id="short_reference1">Chapter 1: “Ask in Faith”</p>'
        '<div class="body-block"><p id="p_a">In 1815, the Indonesian island of Sumbawa was lush and green with recent rain.'
        '<a class="note-ref" href="#note1"><sup class="marker" data-value="1"></sup></a></p></div>'
        '<footer><ul><li data-full-marker="1."><p id="p_n1">Raffles, “Narrative of the Effects of the Eruption,” 4–5.</p></li></ul></footer></article></main></html>',
    f"{v2}/part-1/01-gather-up-a-company": f'<html><title>01 Gather Up a Company</title><main><article data-uri="{v2}/part-1/01-gather-up-a-company">'
        '<header><p class="title-number" id="title_number1">Chapter\xa01</p><h1 id="title1">Gather Up a Company</h1></header>'
        '<div class="body-block"><p id="p_b">The Saints crossed the river in the winter of 1846.</p></div></article></main></html>',
})
asked = []
fake = fetch.get
fetch.get = lambda url: asked.append(url.split("/study", 1)[1].split("?")[0]) or fake(url)
found = list(fetch.saints({f"{v1}/02-hear-him"}))  # chapter 2 saved already
assert f"{v2}/part-1/01-gather-up-a-company" in asked and f"{v2}/part-1/part-1" not in asked, asked  # nested chapter read, part opener not
fetch.get = fake_site({v1: "<html><main><a href=\"/study/history/saints-v1/index?lang=eng\">Index</a></main></html>"})
try:
    list(fetch.saints(set()))
    raise AssertionError("a contents page with no chapters must stop the run")
except ValueError:
    pass
fetch.SAINTS = real_saints
assert [uri for uri, _ in found] == [chapter, f"{v2}/part-1/01-gather-up-a-company"], found
assert found[1][1][3:5] == ("Saints, Volume 2, Chapter 1: Gather Up a Company", "2020-02"), found[1][1][3:5]  # titled from title-number and h1
slugs, shown, src, title, date, url, talk = found[0][1]
assert (slugs, src, title, date) == (["church"], "Saints", "Saints, Volume 1, Chapter 1: “Ask in Faith”", "2018-09"), (slugs, src, title, date)
assert [a for a, _ in talk.paras] == ["p_a"] and talk.notes == [(1, 1, "Raffles, “Narrative of the Effects of the Eruption,” 4–5.")], (talk.paras, talk.notes)

# The Bible Dictionary (#57): every entry from its own listing, however short, credited to the Church and dated 2025; an
# entry saved already is skipped, the introduction's copyright line left out, and an empty listing stops the run.
bd = lambda uri, title, paras: (f'<html><title>{title}</title><main><article data-uri="{uri}"><div class="body-block">'
                                + "".join(f'<p id="p{i}">{t}</p>' for i, t in enumerate(paras, 1)) + "</div></article></main></html>")
fetch.get = fake_site({
    "/scriptures/bd": '<html><main><a href="/study/scriptures/study-helps?lang=eng">Study Helps</a>'
        + "".join(f'<a href="/study/scriptures/bd/{e}?lang=eng">{e}</a>' for e in ("introduction", "abba", "faith")) + "</main></html>",
    "/scriptures/bd/introduction": bd("/scriptures/bd/introduction", "Introduction", ["This dictionary provides a concise collection of definitions.", '<span class="language" lang="en">© 2013, 2025 by Intellectual Reserve, Inc. All rights reserved.</span>']),
    "/scriptures/bd/abba": bd("/scriptures/bd/abba", "Abba", ["A personal, familial term for “father” as used in Hebrew."]),
    "/scriptures/bd/faith": bd("/scriptures/bd/faith", "Faith", ["Faith is to hope for things which are not seen, but which are true."]),
})
found = list(fetch.bible_dictionary({"/scriptures/bd/faith"}))  # Faith saved already
assert [uri for uri, _ in found] == ["/scriptures/bd/introduction", "/scriptures/bd/abba"], found
slugs, shown, src, title, date, url, talk = found[1][1]
assert (slugs, src, title, date) == (["church"], "Bible Dictionary", "Bible Dictionary, Abba", "2025"), (slugs, src, title, date)
assert talk.paras == [("p1", "A personal, familial term for “father” as used in Hebrew.")], talk.paras  # 10 words, kept
intro = found[0][1][6]
assert [t for _, t in intro.paras] == ["This dictionary provides a concise collection of definitions."], intro.paras
assert "©" not in intro.html, intro.html  # #59: the saved page agrees with the saved paragraphs
again = fetch.fresh(f"{fetch.CHURCH}/study/scriptures/bd/introduction?lang=eng")  # #70: the one-time re-read reads it the same way
assert again.paras == intro.paras and again.html == intro.html, again.paras

# Come, Follow Me (#75): every page of each manual's contents (an appendix's own pages too) but the ones about running
# Primary or a class, credited to the Church, a lesson dated by its week's first day (the first week starts the year
# before), other pages by the manual's year; a page saved already is skipped, and empty contents stop the run.
cfm = "/manual/come-follow-me-for-home-and-church-new-testament-2027"
real_cfm = fetch.COME_FOLLOW_ME
fetch.COME_FOLLOW_ME = {cfm: ("New Testament", 2027)}
lesson = lambda uri, title, text: (f'<html><title>{title}</title><main><article data-uri="{uri}"><div class="body-block">'
                                   f'<p id="p1">{text}</p></div></article></main></html>')
fetch.get = fake_site({
    cfm: '<html><main><a href="/study/manual?lang=eng">Manuals</a>' + "".join(f'<a href="/study{cfm}/{p}?lang=eng">{p}</a>' for p in
         ("00a", "01", "19", "31a", "54-appendix-b/009-learn", "55-appendix-c", "56-appendix-d", "02")) + "</main></html>",
    f"{cfm}/02": lesson(f"{cfm}/02", "January 4–10. We Have Come to Worship Him: Matthew 2; Luke 2", "The wise men followed the star."),
    f"{cfm}/00a": lesson(f"{cfm}/00a", "Conversion Is Our Goal", "The aim of gospel learning is deeper conversion to Jesus Christ."),
    f"{cfm}/01": lesson(f"{cfm}/01", "December 28–January 3. “Be It unto Me According to Thy Word”: Matthew 1; Luke 1", "From a mortal perspective, it was impossible."),
    f"{cfm}/19": lesson(f"{cfm}/19", "4May 6–12: “In the Strength of the Lord.” Mosiah 7–10", "King Limhi and his people were in bondage."),
    f"{cfm}/31a": lesson(f"{cfm}/31a", "Thoughts to Keep in Mind: Reading the Epistles", "The epistles are letters to the early Saints."),
    f"{cfm}/54-appendix-b/009-learn": lesson(f"{cfm}/54-appendix-b/009-learn", "September: Heavenly Father Will Help Me Learn and Grow", "Children can learn line upon line."),
    f"{cfm}/55-appendix-c": lesson(f"{cfm}/55-appendix-c", "For Primary—Instructions for Singing Time and the Children’s Sacrament Meeting Presentation", "Plan the songs."),
    f"{cfm}/56-appendix-d": lesson(f"{cfm}/56-appendix-d", "Appendix D: For Aaronic Priesthood Quorums and Young Women Classes—Meeting Agenda", "Open with prayer."),
})
found = list(fetch.come_follow_me({f"{cfm}/02"}))  # lesson 2 saved already
fetch.COME_FOLLOW_ME = real_cfm
assert [u.rsplit("/", 1)[1] for u, _ in found] == ["00a", "01", "19", "31a", "009-learn", "55-appendix-c", "56-appendix-d"], found
assert found[5][1] is None and found[6][1] is None  # read, marked seen, not saved
kept = {u.rsplit("/", 1)[1]: hit for u, hit in found if hit}
assert {k: (h[3], h[4]) for k, h in kept.items()} == {
    "00a": ("Come, Follow Me—New Testament 2027, Conversion Is Our Goal", "2027"),
    "01": ("Come, Follow Me—New Testament 2027, December 28–January 3. “Be It unto Me According to Thy Word”: Matthew 1; Luke 1", "2026-12-28"),
    "19": ("Come, Follow Me—New Testament 2027, May 6–12: “In the Strength of the Lord.” Mosiah 7–10", "2027-05-06"),
    "31a": ("Come, Follow Me—New Testament 2027, Thoughts to Keep in Mind: Reading the Epistles", "2027"),
    "009-learn": ("Come, Follow Me—New Testament 2027, September: Heavenly Father Will Help Me Learn and Grow", "2027"),
}, {k: (h[3], h[4]) for k, h in kept.items()}
assert {h[:3] for h in [(tuple(h[0]), h[1], h[2]) for h in kept.values()]} == {(("church",), "The Church of Jesus Christ of Latter-day Saints", "Come, Follow Me")}
assert fetch.lesson_date("December 22–28: “The Matchless Gift of God’s Divine Son”: Christmas", 2025) == "2025-12-22"  # December, same year
assert fetch.lesson_date("December 30–January 5: “The Promised Restoration Goes Forward”", 2025) == "2024-12-30"
assert fetch.lesson_date("March 30–April 5. “He Will Swallow Up Death in Victory”: Easter", 2026) == "2026-03-30"
# Teachings of Presidents of the Church: chapters only, and only their "Teachings of …" section; its footnotes stay.
assert [bool(fetch.TEACHINGS_CHAPTER.search(u)) for u in ("/manual/teachings-brigham-young/chapter-10", "/manual/x/chapter-1-learning-by-faith", "/manual/x/01-repentance", "/manual/x/introduction", "/manual/x/historical-summary", "/manual/x/the-life-and-ministry-of-x")] == [True, True, True, False, False, False]
chapter = ('<p class="title-number">Chapter 10</p><p id="intro1">President Brigham Young said: “Gifts.”</p><h2 id="title2">Teachings of Brigham Young</h2>'
           '<p id="p1">We are perfect<sup><a href="#note1">1</a></sup> in our sphere.</p>'
           '<section><header><h2 class="eden-headings-h2" id="title5"><span class="page-break" data-page="69"></span>Suggestions for Study</h2></header>'
           '<p id="p9">What experiences have you had?</p></section><footer><ol><li id="note1"><p>DBY, 159.</p></li></ol></footer>')
read = fetch.teachings_chapter(chapter)
assert fetch.teachings_title("Chapter 10", '<h1 id="title1">Going Forward with <em>Hope</em></h1>') == "Chapter 10: Going Forward with Hope"  # Monson
assert fetch.teachings_title("Chapter 10: The Influence of the Holy Ghost", "<h1>The Influence of the Holy Ghost</h1>") == "Chapter 10: The Influence of the Holy Ghost"
assert [t for _, t in read.paras] == ["We are perfect in our sphere."] and read.notes == [(1, 1, "DBY, 159.")], read  # the Church's opening left out
nelson = fetch.teachings_chapter('<h2>Teachings of Russell M. Nelson</h2><p id="p1">Repentance is a joyful process for us all.</p><h2>Invitations and Promises</h2><p id="p2">Please do not fear or delay repenting.</p><h2>Videos</h2><p id="p3">Understanding Repentance</p><h2>Related Talks</h2><p id="p4">We Can Do Better</p>')
assert [t for _, t in nelson.paras] == ["Repentance is a joyful process for us all.", "Please do not fear or delay repenting."], nelson.paras  # his invitations stay; lists go
# Jesus the Christ: the preface and 42 chapters, read whole with Talmage's closing notes, credited to him and dated 1915.
real_page = fetch.page
fetch.page = lambda uri: {"meta": {"title": "Chapter 5:  Earthly Advent"}, "content": {"body": '<h1>Earthly Advent</h1><p id="p1">The coming of Christ was no unheralded event.</p><h2>Notes to Chapter 5</h2><p id="p2">The Antiquity of Sacrifice.</p>'}}
jtc = list(fetch.jesus_the_christ({"/manual/jesus-the-christ/chapter-1"}))
fetch.page = real_page
assert len(jtc) == 42 and jtc[0][0] == "/manual/jesus-the-christ/preface" and jtc[-1][0] == "/manual/jesus-the-christ/chapter-42"
slugs, shown, src, title, date, url, talk = jtc[1][1]
assert (slugs, shown, src, title, date) == (["james-e-talmage"], "James E. Talmage", "Jesus the Christ", "Chapter 5: Earthly Advent", "1915")
assert url == "https://www.churchofjesuschrist.org/study/manual/jesus-the-christ/chapter-2?lang=eng" and "The Antiquity of Sacrifice." in [t for _, t in talk.paras]
# Proclamations: full titles and dates, credited to the two councils as one speaker, without the Church's "read by" note.
fetch.page = lambda uri: {"meta": {"title": "The Family Proclamation"}, "content": {"body": '<p class="author-name" id="author1">The First Presidency and Council of the Twelve Apostles</p><p id="p1">We solemnly proclaim that marriage is ordained of God.</p><p id="p10">This proclamation was read by President Gordon B. Hinckley as part of his message.</p>'}}
procs = list(fetch.proclamations({next(iter(fetch.PROCLAMATIONS))}))
fetch.page = real_page
assert [hit[3] for _, hit in procs] == ["The Living Christ: The Testimony of the Apostles", "The Restoration of the Fulness of the Gospel of Jesus Christ: A Bicentennial Proclamation to the World"]
slugs, shown, src, title, date, url, talk = procs[1][1]
assert (slugs, shown, src, date) == (["first-presidency-and-twelve"], "The First Presidency and the Quorum of the Twelve Apostles", "Proclamations", "2020-04-05")
assert [t for _, t in talk.paras] == ["We solemnly proclaim that marriage is ordained of God."], talk.paras
assert fetch.teachings_chapter('<h1>The Ministry of Brigham Young</h1><p id="p1">Brigham Young was the second President.</p>').paras == []  # a biography
fetch.get = fake_site({cfm: '<html><main><a href="/study/manual?lang=eng">Manuals</a></main></html>'})
fetch.COME_FOLLOW_ME = {cfm: ("New Testament", 2027)}
try:
    list(fetch.come_follow_me(set()))
    raise AssertionError("a manual's contents with no pages must stop the run")
except ValueError:
    pass
fetch.COME_FOLLOW_ME = real_cfm
fetch.get = fake_site({"/scriptures/bd": '<html><main><a href="/study/scriptures/study-helps?lang=eng">Study Helps</a></main></html>'})
try:
    list(fetch.bible_dictionary(set()))
    raise AssertionError("a Bible Dictionary listing with no entries must stop the run")
except ValueError:
    pass
fetch.get = real_get
assert record("/liahona/2025/01/odd", "Liahona", {"meta": {}, "content": {"body": "<p>x</p>"}}) is None  # no title: skipped, no crash

# Pages from the last two months may still change, so they're checked again; older ones aren't.
assert recent(time.strftime("/broadcasts/x/%Y/%m/talk"))
assert not recent("/ensign/2005/06/peace-in-our-savior")
assert not recent("/broadcasts/x/undated")

body = '<p class="author-name" id="a">By President X</p><p id="p_1">Faith in Jesus<sup class="marker">1</sup> Christ &amp; hope.</p><p id="p_2"> </p><p id="note_title1">Notes</p><p id="note1_p1">See Mosiah 3:19.</p><p id="figure1_p1">Photo caption</p>'
assert paragraphs(body) == [("p_1", "Faith in Jesus Christ & hope.")], paragraphs(body)

# Credits: the byline decides when there is one (non-breaking spaces and all); otherwise the page data's leader link.
page = lambda sd, byline: {"meta": {"structuredData": json.dumps(sd)}, "content": {"body": f'<p class="author-name">{byline}</p>'}}
assert credits(page({"mainEntity": {"author": {"url": "/church/leader/camille-n-johnson"}}}, "")) == (["camille-n-johnson"], "Camille N. Johnson")
assert credits(page({}, "By President Emily\xa0Belle Freeman")) == (["emily-belle-freeman"], "Emily Belle Freeman")
assert credits(page({"mainEntity": {"author": {"url": "/church/leader/someone-else"}}}, "By Sister Someone")) is None
# The page data named President Eyring, but the byline shows two other writers: not ours.
assert credits(page({"mainEntity": {"author": {"url": "/church/leader/henry-b-eyring"}}}, "John Hilton III and Anthony Sweat")) is None
# Joint talks go to each of our speakers on them, shown with everyone's names.
joint = "By President Camille N. Johnson, Sister J. Anette Dennis, and Sister Kristin M. Yee"
assert credits(page({"mainEntity": {"author": {"url": "/church/leader/camille-n-johnson"}}}, joint)) == (
    ["camille-n-johnson", "j-anette-dennis", "kristin-m-yee"], "Camille N. Johnson, J. Anette Dennis, and Kristin M. Yee")
assert credits(page({}, "President Russell M. Nelson and Sister Wendy W. Nelson")) == (["russell-m-nelson"], "Russell M. Nelson and Wendy W. Nelson")
twice = {"meta": {"structuredData": "{}"}, "content": {"body": '<p class="author-name">By Elder Neil L. Andersen</p><p class="author-name">By Elder Neil L. Andersen</p>'}}
assert credits(twice) == (["neil-l-andersen"], "Neil L. Andersen")  # a repeated byline is still one speaker
# Newer bylines: "By:" with a colon, the name in a "dominant" span, the calling after it; three names read "A, B and C".
panel = {"meta": {"structuredData": "{}"}, "content": {"body": "".join(
    f'<p class="author-name">{by}<span class="dominant">President {n},</span> {c} General President</p>'
    for by, n, c in (("<i>By:</i> ", "Rosemary K. Chibota", "Primary"), ("", "Timothy L. Farnes", "Young Men"), ("", "Emily Belle Freeman", "Young Women")))}}
assert credits(panel) == (["emily-belle-freeman", "rosemary-k-chibota"], "Rosemary K. Chibota, Timothy L. Farnes and Emily Belle Freeman"), credits(panel)
# Off the roster, everyone credits the speaker under their leader link's slug, or one made from their name.
hathaway = {"meta": {"title": "Steady", "structuredData": json.dumps({"mainEntity": {"author": {"name": "Kevin J. Hathaway", "url": "/church/leader/kevin-j-hathaway"}}})},
            "content": {"body": '<p class="author-name">By Elder Kevin\xa0J. Hathaway</p><p class="author-role">Of the Seventy</p><p id="p1">' + "Steady faith grows. " * 40 + "</p>"}}
assert credits(hathaway) is None and credits(hathaway, everyone=True) == (["kevin-j-hathaway"], "Kevin J. Hathaway"), credits(hathaway, everyone=True)
assert credits(page({}, "By Elder José A. Teixeira"), everyone=True) == (["jose-a-teixeira"], "José A. Teixeira")
assert credits(page({"mainEntity": {"author": {"name": " ", "url": "/general-conference/2022/04/34video"}}}, ""), everyone=True) is None  # a video, no speaker

# Footnote paragraphs inside <li id="noteN"> are skipped even with random paragraph ids.
assert paragraphs('<p id="p_a">Our covenant relationship grants access to His power.</p><ol><li id="note5"><p id="p_ef19Q">See Joshua 3:5.</p></li></ol>') == [("p_a", "Our covenant relationship grants access to His power.")]

toc = (
    '<li data-content-type="article"><a href="/study/ftsoy/2024/12/12-the-christ-child"><p class="primaryMeta">President Emily Belle Freeman</p></a></li>'
    '<li><a class="list-tile" href="/study/liahona/2025/01/05-all-are-needed"><p class="primaryMeta">Covenant Women</p></a></li>'
    '<li data-content-type="general-conference-talk"><a href="/study/liahona/2025/05/14johnson"><p class="primaryMeta">Camille N. Johnson</p></a></li>'
    '<li><a href="/study/ensign/2015/05/saturday-morning-session/x"><p class="primaryMeta">Dallin H. Oaks</p></a></li>'
    '<li><a href="/study/ftsoy/2024/04/09-healing"><p class="primaryMeta">Youth Voices</p></a></li>'
)
assert list(magazine_articles(toc)) == ["/ftsoy/2024/12/12-the-christ-child", "/liahona/2025/01/05-all-are-needed"], list(magazine_articles(toc))
# Since December 2026 each entry is a tile: an <article> sits between the <li> and its link, the name in a "meta--primary" span.
tile = lambda attrs, uri, name: (f'<li{attrs}> <article class="eden-horizontal-tiles list-tile"><div class="eden-horizontal-tiles__children">'
    f'<a href="/study{uri}?lang=eng"><div class="eden-horizontal-tiles-body"><div class="eden-horizontal-tiles-body__meta-wrapper">'
    f'<span class="eden-text eden-horizontal-tiles-body__meta eden-horizontal-tiles-body__meta--primary">{name}</span></div></div></a></div></article> </li>')
tiles = tile(' data-content-type="article"', "/liahona/2026/01/10-uchtdorf", "Dieter F. Uchtdorf") + \
    tile(' data-content-type="general-conference-talk"', "/liahona/2025/11/16uchtdorf", "Dieter F. Uchtdorf") + \
    tile(' data-content-type="article"', "/liahona/2026/01/11-someone", "Some One")
assert list(magazine_articles(tiles)) == ["/liahona/2026/01/10-uchtdorf"], list(magazine_articles(tiles))

con = connect(":memory:")
oaks = ("dallin-h-oaks", "Dallin H. Oaks", "General Conference", "2025-10", "https://x/a?lang=eng")
con.executemany(
    "INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)",
    [
        ("Talk A", "Repentance brings a deep and lasting joy to every one of us.", *oaks, "p_1"),
        ("Talk A", "Joy comes to all of us through sincere and daily repentance.", *oaks, "p_2"),
        ("Talk A", "Repentance is a daily joy we can choose again and again.", *oaks, "p_3"),
        ("Talk A", "Repentance brings joy.", *oaks, "p_4"),  # too short to be a useful passage
        ("Talk C", "I am with you.", *oaks[:4], "https://x/c?lang=eng", "p_1"),
        ("Talk B", "Repentance and joy belong together in the life of a disciple.", "henry-b-eyring", "Henry B. Eyring", "BYU Speeches", "1990-01-01", "https://y/b/", None),
    ],
)
out = search_passages(con, 'repenting "joy" OR -', ["dallin-h-oaks"])
assert "[Source](https://x/a?lang=eng&id=p_2#p_2)" in out and "\nSource: " not in out, out  # conference links jump to the paragraph
assert out.count("## ") == 2, out  # at most two passages per talk
assert "p_4" not in out, out  # short paragraphs are skipped
assert "Eyring" not in out, out  # speaker filter
assert "[Source](https://y/b/)\n" in search_passages(con, "joy", ["henry-b-eyring"])  # no anchor, plain link
assert "Nothing matched" in search_passages(con, "zzz", None)
assert "Nothing matched" in search_passages(con, "with you", None)  # filler words alone don't match "I am with you."
assert "we can choose" in search_passages(con, "we can", ["dallin-h-oaks"])  # all filler: searched as typed

# Filters. Several speakers at once; an unknown slug says so and lists the real ones instead of finding nothing.
two = search_passages(con, "repentance joy", ["henry-b-eyring", "dallin-h-oaks"])
assert "Henry B. Eyring" in two and "Dallin H. Oaks" in two, two
# A speaker's name works as well as the slug (#123); one that fits nobody or several people gets the closest five, never a guess.
for name in ("Dallin H. Oaks", "President Oaks", "dallin oaks", "Dallin-H-Oaks"):
    assert search_passages(con, "repentance joy", [name, "Henry B. Eyring"]) == two, name
unclear = search_passages(con, "joy", ["dallin-h-oakes", "Elder Nobody", "Henry B. Eyring"])
assert unclear.startswith('No single speaker matches "dallin-h-oakes". Closest: dallin-h-oaks, ') and 'matches "Elder Nobody"' in unclear and "Eyring" not in unclear, unclear
assert all(line.count(",") == 5 for line in unclear.split("\n")), unclear  # five slugs and the comma after them
def slugs_for(name, *others):  # with these speakers off the roster too
    with closing(connect(":memory:")) as db:
        db.executemany("INSERT INTO passages (speaker, name) VALUES (?, '')", [(s,) for s in others])
        return server.speaker_slugs(db, [name])
assert slugs_for(fetch.CHURCH_NAME, "church") == ["church"]
assert slugs_for(fetch.COUNCILS_NAME, "first-presidency-and-twelve") == ["first-presidency-and-twelve"]
smiths = ("joseph-smith", "joseph-f-smith", "joseph-fielding-smith")
assert slugs_for("Joseph Smith", *smiths) == ["joseph-smith"]  # a whole name beats longer names holding it
assert "Closest: joseph-smith, joseph-f-smith, joseph-fielding-smith." in slugs_for("President Smith", *smiths)
assert "first-presidency-and-twelve" in slugs_for("First Presidency", "first-presidency-and-twelve")  # its proclamations alone would mislead
# Sources, in any capitalization; an unknown one lists the seven.
byu_only = search_passages(con, "repentance joy", None, sources=["byu speeches"])
assert "BYU Speeches" in byu_only and "General Conference" not in byu_only, byu_only
assert search_passages(con, "joy", None, sources=["Conference"]) == (
    "Unknown source: Conference. Sources: General Conference; BYU Speeches; Church broadcast; Liahona; Ensign; New Era; For the Strength of Youth; Gospel Topics Essays; Saints; General Handbook; Preach My Gospel; For the Strength of Youth guide; Bible Dictionary; Topics and Questions; Come, Follow Me; Teachings of Presidents of the Church; Jesus the Christ; Proclamations.")  # semicolons: one name has a comma (#75)
# Date ranges are inclusive and work on both stored forms (Oaks: 2025-10, Eyring: 1990-01-01).
def speakers_found(**dates):
    found = search_passages(con, "repentance joy", ["dallin-h-oaks", "henry-b-eyring"], **dates)
    return {name for name in ("Oaks", "Eyring") if name in found}
assert speakers_found(from_date="2000") == {"Oaks"}
assert speakers_found(to_date="1990") == {"Eyring"}  # all of 1990, though Eyring's date has a day
assert speakers_found(from_date="1990-01", to_date="1990-01") == {"Eyring"}
assert speakers_found(from_date="2025-10", to_date="2025") == {"Oaks"}
assert speakers_found(from_date="1990-01-01", to_date="2025-10") == {"Oaks", "Eyring"}
assert search_passages(con, "joy", None, from_date="spring 2020") == 'Dates look like 2015, 2015-04 or 2015-04-12, not "spring 2020".'
assert speakers_found(from_date="2025-10-01", to_date="2025-10-31") == {"Oaks"}  # a day-precise range still finds a month-only date
for bad in ("2015-13", "2015-02-31"):
    assert search_passages(con, "joy", None, to_date=bad) == f'Dates look like 2015, 2015-04 or 2015-04-12, not "{bad}".', bad
assert search_passages(con, "joy", None, from_date="2021", to_date="2020") == "from_date 2021 is after to_date 2020."

# A passage names its paragraph (counting the short paragraphs search hides) and its talk ID.
home = "https://www.churchofjesuschrist.org/study/general-conference/2026/04/15gilbert?lang=eng"
for n, text in enumerate(["Brothers and sisters, welcome.", "The prodigal son came to himself in a far country and arose.",
                          "Come home, ye who are weary, for the Father runs to meet every returning child."], 1):
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Come Home", text, "clark-g-gilbert", "Clark G. Gilbert", "General Conference", "2026-04", home, f"p{n}"))
passage = search_passages(con, "weary returning child", ["clark-g-gilbert"])
assert passage.startswith('## 1. Clark G. Gilbert, "Come Home" ¶3\nFirst Presidency and Quorum of the Twelve · General Conference, 2026-04\nTalk ID: general-conference/2026/04/15gilbert\nCredit: '), passage
# Quoted phrases match the same words in the same order, ignoring capitals, punctuation and quote or apostrophe style.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("His Hand", "We have seen the Lord’s hand in the lives of His children, day after day.", "patrick-kearon", "Patrick Kearon", "General Conference", "2024-10", "https://www.churchofjesuschrist.org/study/general-conference/2024/10/hand?lang=eng", "p1"))
weary = search_passages(con, '"ye who are weary"', None)
assert "¶3" in weary, weary
assert "¶3" in search_passages(con, "“Ye who are WEARY,”", None)  # curly quotes, capitals, punctuation
assert "His Hand" in search_passages(con, '"the Lord\'s hand"', None)  # straight apostrophe finds a curly one
assert "Nothing matched" in search_passages(con, '"return child"', None)  # stemming would match "returning child"; exact doesn't
assert "Nothing matched" in search_passages(con, '"ye who were weary"', None)
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Ward", "On Sunday we met Brother José and Sister María at the chapel doors.", "patrick-kearon", "Patrick Kearon", "Liahona", "2024-05", "https://www.churchofjesuschrist.org/study/liahona/2024/05/ward?lang=eng", "p1"))
assert "Ward" in search_passages(con, '"brother jose and sister maria"', None)  # accents don't count either
# Near matches by word stem ("faith servant" for "faithful servant") can't crowd a real exact match out of the results.
con.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", [("Near", "A faith servant serves.", "dallin-h-oaks", "Dallin H. Oaks", "Ensign", "2001-01", f"https://www.churchofjesuschrist.org/study/ensign/2001/01/near-{n}?lang=eng", "p1") for n in range(300)])
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Steward", "Well done, thou good and faithful servant: thou hast been faithful over a few things, and the Lord will make thee ruler over many.", "dallin-h-oaks", "Dallin H. Oaks", "Ensign", "2002-02", "https://www.churchofjesuschrist.org/study/ensign/2002/02/steward?lang=eng", "p1"))
assert "Steward" in search_passages(con, '"faithful servant"', None, limit=1)
mixed = search_passages(con, '"ye who are weary" prodigal', None)  # words outside the quotes don't let other paragraphs in
assert "¶3" in mixed and "prodigal son" not in mixed, mixed

# get_talk: a header, then every paragraph numbered in reading order.
assert talk_text(con, "general-conference/2026/04/15gilbert") == """# "Come Home"
Clark G. Gilbert · General Conference, 2026-04
Source: https://www.churchofjesuschrist.org/study/general-conference/2026/04/15gilbert?lang=eng
Talk ID: general-conference/2026/04/15gilbert · 3 paragraphs
¶ numbers count this talk's own paragraphs, not the website's.

¶1 Brothers and sisters, welcome.
¶2 The prodigal son came to himself in a far country and arose.
¶3 Come home, ye who are weary, for the Father runs to meet every returning child.""", talk_text(con, "general-conference/2026/04/15gilbert")
assert talk_text(con, home + "&id=p3#p3") == talk_text(con, "general-conference/2026/04/15gilbert")  # a link from a passage works too
assert talk_text(con, "general-conference/2026/04/15gilbert?lang=eng#p3") == talk_text(con, "general-conference/2026/04/15gilbert")  # an ID with a link's tail
assert "No talk with the ID general-conference/1999/04/nobody" in talk_text(con, "general-conference/1999/04/nobody")
part = talk_text(con, "general-conference/2026/04/15gilbert", start=2, end=3)
assert "Talk ID: general-conference/2026/04/15gilbert · 3 paragraphs, showing ¶2–¶3\n" in part and part.endswith(
    "\n\n¶2 The prodigal son came to himself in a far country and arose.\n¶3 Come home, ye who are weary, for the Father runs to meet every returning child."), part
assert talk_text(con, "general-conference/2026/04/15gilbert", start=3, end=99).endswith("\n\n¶3 Come home, ye who are weary, for the Father runs to meet every returning child.")  # end past the last: up to the last
# A long talk comes in parts of about 5,000 words, split between paragraphs, each saying where to go on.
for n in range(1, 5):
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Long Speech", f"part{n} " + "word " * 1999, "clark-g-gilbert", "Clark G. Gilbert", "BYU Speeches", "2024-01-09", "https://speeches.byu.edu/talks/clark-g-gilbert/long-speech/", None))
long = talk_text(con, "byu/clark-g-gilbert/long-speech")
assert "Talk ID: byu/clark-g-gilbert/long-speech · 4 paragraphs, showing ¶1–¶2\n" in long and "¶2 part2 " in long and "part3" not in long, long[:400]
assert long.endswith("\n\nContinued: call get_talk again for byu/clark-g-gilbert/long-speech with start=3."), long[-200:]
rest = talk_text(con, "https://speeches.byu.edu/talks/clark-g-gilbert/long-speech/#p3", start=3)  # a BYU link with an anchor
assert "showing ¶3–¶4\n" in rest and rest.rstrip().endswith("word") and "Continued" not in rest, rest[-200:]
assert talk_text(con, "byu/clark-g-gilbert/long-speech", start=1, end=4).endswith("start=3, end=4.")  # reading on keeps the asked-for end
# Several talks in one call (#123), split by semicolons, each with its own paragraphs; a wrong one doesn't lose the rest.
gilbert, speech = "general-conference/2026/04/15gilbert", "byu/clark-g-gilbert/long-speech"
assert server.read_talks(con, f"{gilbert} 2-3; {gilbert} ¶1; {home}&id=p3#p3 ¶1–¶2; t/none 4; {gilbert} 9-12;") == "\n\n---\n\n".join([
    talk_text(con, gilbert, 2, 3), talk_text(con, gilbert, 1, 1), talk_text(con, gilbert, 1, 2),
    "No talk with the ID t/none. Use a Talk ID from search, list_talks or whats_new.",
    f"{gilbert} has 3 paragraphs: ask for ¶1 to ¶3."])
assert server.read_talks(con, gilbert, 2, 3) == talk_text(con, gilbert, 2, 3) and server.read_talks(con, speech) == long  # one talk: as before
full = server.read_talks(con, f"{speech} 1; {speech} 2-4; {speech} 4; {gilbert} 1; {gilbert} 2")  # the word limit covers the whole call
assert "¶2 part2 " in full and f"Continued: call get_talk again for {speech} with start=3, end=4." in full and "part3" not in full, full[-300:]
assert full.endswith(f"\n\nNot shown, because this call is full: {gilbert} 1; {gilbert} 2. Call again for the rest."), full[-300:]
# A one-speaker server reads only that speaker's talks.
assert talk_text(con, "general-conference/2026/04/15gilbert", speaker="henry-b-eyring") == "general-conference/2026/04/15gilbert isn't one of Henry B. Eyring's talks. Use a Talk ID from this server's search or list_talks."
assert talk_text(con, "general-conference/2026/04/15gilbert", speaker="clark-g-gilbert") == talk_text(con, "general-conference/2026/04/15gilbert")
for start, end in ((4, None), (3, 2), (0, 2)):
    assert talk_text(con, "general-conference/2026/04/15gilbert", start=start, end=end) == "general-conference/2026/04/15gilbert has 3 paragraphs: ask for ¶1 to ¶3.", (start, end)

# A joint talk stored under two of our speakers shows each paragraph once, with everyone's names.
both = "Camille N. Johnson and J. Anette Dennis"
for slug in ("camille-n-johnson", "j-anette-dennis"):
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Joint", "Ministering together brings the healing power of the Savior to many.", slug, both, "Church broadcast", "2025-02", "https://z/j?lang=eng", "p1"))
joint_out = search_passages(con, "ministering healing", None)
assert joint_out.count("Ministering together") == 1 and both in joint_out, joint_out
assert both in search_passages(con, "ministering healing", ["j-anette-dennis"])

# A reprint under a new title shows its shared paragraph once; a reprint's source note isn't a passage at all.
for url in ("https://b/holier/", "https://e/holier?lang=eng"):
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Holier", "Even in declaring His own divinity, Jesus ministered to the one.", "neil-l-andersen", "Neil L. Andersen", "Ensign", "2019-06", url, None))
assert search_passages(con, "ministered divinity", ["neil-l-andersen"]).count("Even in declaring") == 1
assert paragraphs('<p>CES Devotional for Young Adults • May 4, 2014 • San Diego, California</p>') == []
assert paragraphs('<p>From a devotional address, “A Holier Approach to Ministering,” delivered at Brigham Young University on April 10, 2018.</p>'
                  '<p>From the First Vision, we learn that because of the grace of our Savior we too can be forgiven.</p>') == [
    (None, "From the First Vision, we learn that because of the grace of our Savior we too can be forgiven.")]

# From EVERYONE_FROM on, a conference's table of contents is read for every speaker, once more under its own key even when
# it was read for the roster alone; before then, a speaker off the roster is still skipped.
tocs = {
    "/general-conference/2026/10": {"content": {"body": '<a href="/study/general-conference/2026/10/16hathaway"><p class="primaryMeta">Kevin J. Hathaway</p></a>'
                                                        '<a href="/study/general-conference/2026/10/12oaks"><p class="primaryMeta">Dallin H. Oaks</p></a>'}},
    "/general-conference/2026/10/16hathaway": hathaway,
    "/general-conference/2020/10": {"content": {"body": '<a href="/study/general-conference/2020/10/15someone"><p class="primaryMeta">Some One</p></a>'}},
    # The tile layout since December 2026: the name in a "meta--primary" span.
    "/general-conference/2019/04": {"content": {"body": '<a href="/study/general-conference/2019/04/13oaks?lang=eng"><div><span class="eden-text '
                                                        'eden-horizontal-tiles-body__meta--primary">Dallin H. Oaks</span></div></a>'}},
}
real_page = fetch.page
fetch.page = lambda uri, listing=False: tocs.get(uri)
found = list(fetch.conference_tocs({"/general-conference/2026/10", "/general-conference/2026/10/12oaks"}))
fetch.page = real_page
assert [uri for uri, _ in found] == ["/general-conference/2019/04/13oaks", "/general-conference/2019/04", "/general-conference/2020/10", "/general-conference/2026/10/16hathaway", "/general-conference/2026/10?everyone"], found
assert found[3][1][:5] == (["kevin-j-hathaway"], "Kevin J. Hathaway", "General Conference", "Steady", "2026-10"), found[3][1][:5]

# A magazine's reprint of a conference talk is skipped; a broadcast with the same title, or a much later article, is not.
assert reprint(con, "dallin-h-oaks", "Liahona", "Talk A", "2025-11")
assert not reprint(con, "dallin-h-oaks", "Church broadcast", "Talk A", "2025-11")
assert not reprint(con, "dallin-h-oaks", "Liahona", "Talk A", "2027-01")
assert set(CALLINGS) == set(SPEAKERS), set(CALLINGS) ^ set(SPEAKERS)  # every speaker shows a calling
assert fetch.SKIP_TITLES.search("The Family: A Proclamation to the World") and not fetch.SKIP_TITLES.search("The Family Proclamation and Your Home")  # held under Proclamations
# #132: apostles who died before October 2021 come in for their General Conference talks from their call to the Twelve or
# the First Presidency; those who died before 2000 for nothing else, except a Teachings book credited to its president.
assert fetch.in_range("james-e-faust", "1978-10", "General Conference") and not fetch.in_range("james-e-faust", "1975-04", "General Conference")
assert fetch.in_range("gordon-b-hinckley", "1975-04", "General Conference") and not fetch.in_range("gordon-b-hinckley", "1995-04", "Ensign")
assert fetch.in_range("spencer-w-kimball", "1975-04", "General Conference") and not fetch.in_range("spencer-w-kimball", "1975-04", "Ensign")
assert not fetch.in_range("spencer-w-kimball", "1975-04", "BYU Speeches") and fetch.in_range("spencer-w-kimball", "2006", "Teachings of Presidents of the Church")
assert fetch.in_range("dallin-h-oaks", "1975-04", "Ensign")  # living: every talk
assert set(fetch.CALLED) <= set(SPEAKERS) and all("(died" in CALLINGS[s] for s in fetch.CALLED)
assert "spencer-w-kimball" in fetch.APOSTLES and "spencer-w-kimball" not in server.LIVING and server.named("Spencer W. Kimball") == "Spencer W. Kimball (died 1985)"

# whats_new, on a fixed today: a saved talk shows once (even when joint), an old addition drops out of the window, and the
# speaker filter holds.
today = datetime.date(2026, 12, 22)
fetch.save(con, "camille-n-johnson", "Liahona", "New Light", "2026-11", "https://www.churchofjesuschrist.org/study/liahona/2026/11/new-light?lang=eng", fetch.Reading([("p1", "x")]), both)
fetch.save(con, "j-anette-dennis", "Liahona", "New Light", "2026-11", "https://www.churchofjesuschrist.org/study/liahona/2026/11/new-light?lang=eng", fetch.Reading([("p1", "x")]), both)
fetch.save(con, "dallin-h-oaks", "BYU Speeches", "Old News", "2020-01-01", "https://o/n/", fetch.Reading([(None, "x")]))
fetch.save(con, "dallin-h-oaks", "BYU Speeches", "Video Only", "2026-11-01", "https://v/o/", fetch.Reading([]))  # no transcript: not saved
con.execute("UPDATE added SET at = '2026-12-20 10:00:00'")
con.execute("UPDATE added SET at = '2026-10-01 10:00:00' WHERE title = 'Old News'")
new = recent_additions(con, None, 30, today)
assert new.count("New Light") == 1 and "Old News" not in new and "Video Only" not in new, new
assert "\n1 taught or published since November 2026: 1 Liahona.\n" in new, new
assert ": New Light · Talk ID: liahona/2026/11/new-light · https://" in new, new  # every listed talk shows its ID
# #127: by the date taught or published, living prophets and apostles first (a joint talk counts once); older items only
# newly collected become one count line per source; upcoming lessons soonest first; at most WHATS_NEW_EACH per source.
for n in range(12):
    fetch.save(con, "church", "Bible Dictionary", f"Bible Dictionary, Entry {n:02}", "2025", f"https://b/d/{n}", fetch.Reading([("p1", "x")]), "The Church of Jesus Christ of Latter-day Saints")
    fetch.save(con, "church", "Come, Follow Me", f"Come, Follow Me—New Testament 2027, Lesson {n:02}", f"2027-{n + 1:02}-04", f"https://www.churchofjesuschrist.org/study/manual/cfm-nt-2027/{n}?lang=eng", fetch.Reading([("p1", "x")]), "The Church of Jesus Christ of Latter-day Saints")
fetch.save(con, "gerrit-w-gong", "BYU Speeches", "Covenant Belonging", "2026-12-08", "https://g/b/", fetch.Reading([("p1", "x")]))
fetch.save(con, "dallin-h-oaks", "Liahona", "Draw Closer", "2027-02", "https://o/d/", fetch.Reading([("p1", "x")]))
fetch.save(con, "russell-m-nelson", "Liahona", "Joyful", "2026-11", "https://n/j/", fetch.Reading([("p1", "x")]))
fetch.save(con, "dallin-h-oaks", "Ensign", "Reread", "2015-04", "https://o/r/", fetch.Reading([("p1", "x")]))
fetch.save(con, "dallin-h-oaks", "Liahona", "This Month", "2026-12", "https://o/m/", fetch.Reading([("p1", "x")]))  # collected early (#127)
for n in (1, 2):  # dated by the month collected, so never "new"; one of them changed since it was last read
    fetch.save(con, "church", "General Handbook", f"General Handbook, {n}. Chapter{' (updated)' if n == 2 else ''}", "2026-12", f"https://www.churchofjesuschrist.org/study/manual/general-handbook/{n}-x?lang=eng", fetch.Reading([("p1", "x")]), "The Church of Jesus Christ of Latter-day Saints")
fetch.save(con, "church", "Preach My Gospel", "Preach My Gospel, Chapter 1", "2026-12", "https://www.churchofjesuschrist.org/study/manual/preach-my-gospel-2023/03-chapter-1?lang=eng", fetch.Reading([("p1", "x")]), "The Church of Jesus Christ of Latter-day Saints")
for n in range(15):  # #132: old conference talks newly collected are counted, never listed
    fetch.save(con, "spencer-w-kimball", "General Conference", f"Old Talk {n}", "1975-04", f"https://k/{n}", fetch.Reading([("p1", "x")]))
con.execute("UPDATE added SET at = '2026-12-21 10:00:00' WHERE at > '2026-12-21'")
con.execute("UPDATE added SET at = '2026-09-01 10:00:00' WHERE title = 'This Month'")
big = recent_additions(con, None, 30, today)
lines = big.split("\n")
assert lines[0] == "Last update: none finished yet. Updates run weekly, and daily after General Conference until its talks are in.", lines[0]
assert "17 taught or published since November 2026 (13 of them dated ahead): 12 Come, Follow Me, 4 Liahona, 1 BYU Speeches." in big, big
living = big.split("Living prophets and apostles:\n", 1)[1].split("\n\n")[0].split("\n")
assert [line.split(": ", 1)[1].split(" · ")[0] for line in living] == ["Draw Closer", "Covenant Belonging", "This Month"], living  # this month's issue, collected in the autumn, too
assert "- Dallin H. Oaks, 2027-02 (dated ahead), Liahona: Draw Closer · Talk ID: " in big, big
assert big.index("Living prophets and apostles:") < big.index("\nLiahona:\n") < big.index("Joyful") < big.index("\nCome, Follow Me:"), big  # the Church's own last
assert "Russell M. Nelson (died 2025), 2026-11, Liahona: Joyful" in big and big.index("Joyful") > big.index("New Light"), big
# A Church publication in many parts is one line per book, with its link; the Handbook's current text is "collected", not new.
assert "\nCome, Follow Me:\n- Come, Follow Me—New Testament 2027: 12 parts, 2027-01-04 to 2027-12-04 (dated ahead) · https://www.churchofjesuschrist.org/study/manual/cfm-nt-2027?lang=eng\n" in big, big
assert "\nGeneral Handbook:\n- General Handbook: its current text was collected, 2 chapters, 1 of them changed · https://www.churchofjesuschrist.org/study/manual/general-handbook?lang=eng" in big, big
assert "\nPreach My Gospel:\n- Preach My Gospel: its current text was collected, 1 chapter · https://www.churchofjesuschrist.org/study/manual/preach-my-gospel-2023?lang=eng" in big, big
assert "Old Talk" not in big and "\n- General Conference: 15\n" in big, big
assert "Entry" not in big and "Reread" not in big and "Old News" not in big, big
assert big.endswith("Older talks and articles also collected in the last 30 days, taught or published before November 2026 (read again, or from a source newly added to the library); not listed:\n- General Conference: 15\n- Bible Dictionary: 12\n- Ensign: 1"), big
assert "Up to 10" not in new  # a short list is shown whole
assert "Draw Closer" in recent_additions(con, "oaks", 30, today) and "Covenant Belonging" not in recent_additions(con, "oaks", 30, today)
con.execute("DELETE FROM passages WHERE source IN ('Bible Dictionary', 'Come, Follow Me', 'General Handbook', 'Preach My Gospel') OR url LIKE 'https://k/%' OR url IN ('https://g/b/', 'https://o/d/', 'https://n/j/', 'https://o/r/', 'https://o/m/')")
con.execute("DELETE FROM added WHERE source IN ('Bible Dictionary', 'Come, Follow Me', 'General Handbook', 'Preach My Gospel') OR url LIKE 'https://k/%' OR url IN ('https://g/b/', 'https://o/d/', 'https://n/j/', 'https://o/r/', 'https://o/m/')")
# #127: while a conference's text isn't out, whats_new says it was held and when its text is expected.
assert "General Conference was held October 3–4, 2026. Its talks aren't in this library yet: the Church publishes their text a few days later, usually by Wednesday, October 7; this library checks for it from that day." in recent_additions(con, None, 30, datetime.date(2026, 10, 5))
assert "General Conference is being held September 30–October 1, 2023." in recent_additions(con, None, 30, datetime.date(2023, 9, 30))
assert "Its talks aren't in this library yet; it checks for their text each day until October 18." in recent_additions(con, None, 30, datetime.date(2026, 10, 9))
assert "General Conference was held" not in recent_additions(con, None, 30, datetime.date(2026, 10, 19)), "retries over: no note"
assert "- Clark G. Gilbert, 2026-04, General Conference: Come Home · Talk ID: general-conference/2026/04/15gilbert · https://" in list_sources(con, "clark-g-gilbert")
# list_talks across speakers: a conference by date and source, in the order its talks were given (their link numbers).
conf = "https://www.churchofjesuschrist.org/study/general-conference/2026/10/"
for n, slug, title in ((510, "dallin-h-oaks", "Closing Remarks"), (12, "henry-b-eyring", "Fear Not"), (51, "gerrit-w-gong", "Holy House")):
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (title, "x", slug, SPEAKERS[slug], "General Conference", "2026-10", f"{conf}{n}x?lang=eng", "p1"))
october = list_sources(con, None, ["general conference"], "2026-10", "2026-10")  # 510 is session 5, talk 10: after 51
assert [line.split(": ", 1)[1].split(" · ")[0] for line in october.split("\n")] == ["Fear Not", "Holy House", "Closing Remarks"], october
assert list_sources(con, "henry-b-eyring", None, "2026-10", "2026-10").count("\n") == 0  # one speaker, one talk
assert list_sources(con, None, None, "2031") == "No talks match those filters."
assert list_sources(con, None, None, "fall 2026") == 'Dates look like 2015, 2015-04 or 2015-04-12, not "fall 2026".'
assert list_sources(con, "nobody", None).startswith('No single speaker matches "nobody". Closest: ')
assert list_sources(con, "Clark Gilbert") == list_sources(con, "clark-g-gilbert")
server.MAX_LISTED = 2
assert list_sources(con, None, None, "2026-10", "2026-10").endswith("\nShowing the newest 2 of 3 talks. Narrow with from_date/to_date or sources to see the rest.")
server.MAX_LISTED = 250
# A General Conference speaker off the roster: found by slug, named by their own talks, listed after the roster.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Steady", "Steady faith grows when we keep our covenants through every season of life.", "kevin-j-hathaway", "Kevin J. Hathaway", "General Conference", "2026-10", f"{conf}16hathaway?lang=eng", "p1"))
assert "Steady faith grows" in search_passages(con, "steady faith covenants", ["kevin-j-hathaway"])
assert list_sources(con, "kevin-j-hathaway").startswith("- Kevin J. Hathaway, 2026-10, General Conference: Steady")
roster_and_others = server.speaker_list(con)
assert roster_and_others.startswith("Leaders whose talks are all collected:\n- Dallin H. Oaks, President of the Church (slug: dallin-h-oaks): "), roster_and_others[:200]
assert "\n\nApostles who died before October 2021 (their General Conference talks from 1971 on, given while in the First Presidency or the Twelve; for those who served since 2000, their other talks from 2000 on):\n- Gordon B. Hinckley, 15th President of the Church (died 2008) (slug: gordon-b-hinckley): " in roster_and_others, roster_and_others
assert roster_and_others.index("Theresa A. Collins") < roster_and_others.index("Apostles who died before") < roster_and_others.index("Spencer W. Kimball, 12th President")
assert server.works("spencer-w-kimball") == "General Conference talks and Teachings of Presidents of the Church chapters" and server.works("marvin-j-ashton") == "General Conference talks" and server.works("hugh-b-brown") == "General Conference talks and a popular BYU speech"
assert server.works("dallin-h-oaks") == "General Conference talks, devotionals, magazine articles and BYU speeches"
assert roster_and_others.endswith("\n\nOther General Conference speakers since April 2021 (their conference talks and BYU speeches):\n- Kevin J. Hathaway (slug: kevin-j-hathaway): 1 talk"), roster_and_others[-300:]
# The Church's own essays: a section of their own at the end, and a source of their own.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Race and the Priesthood", "The Church disavows the theories advanced in the past about race and priesthood.", "church", "The Church of Jesus Christ of Latter-day Saints", "Gospel Topics Essays", "2013-12", "https://www.churchofjesuschrist.org/study/manual/gospel-topics-essays/race-and-the-priesthood?lang=eng", "p1"))
with_church = server.speaker_list(con)
assert with_church.endswith("(slug: kevin-j-hathaway): 1 talk\n\nThe Church itself (its unsigned publications: Gospel Topics essays, Saints, the General Handbook, Preach My Gospel, the For the Strength of Youth guide, the Bible Dictionary, Topics and Questions and Come, Follow Me):\n- The Church of Jesus Christ of Latter-day Saints (slug: church): 1 Gospel Topics essay"), with_church[-300:]
# A speaker collected only for a popular BYU speech (issue #27) gets a section of their own, before the Church's.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Wrestling with Comparisons", "Comparison steals the joy the Savior offers each of us.", "j-b-haws", "J.B. Haws", "BYU Speeches", "2019-05-07", "https://speeches.byu.edu/talks/j-b-haws/wrestling-with-comparisons/", "p1"))
with_popular = server.speaker_list(con)
assert ("(slug: kevin-j-hathaway): 1 talk\n\nSpeakers of popular BYU speeches (that speech only):\n- J.B. Haws (slug: j-b-haws): 1 speech\n\n"
        "The Church itself") in with_popular, with_popular[-400:]
# A president with a Teachings of Presidents of the Church book: a section of his own, before popular speeches.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Chapter 10: The Influence of the Holy Ghost", "We are perfect in our sphere, as God is perfect in his, through the Holy Ghost that leads us.", "brigham-young", "Brigham Young", "Teachings of Presidents of the Church", "1997", "https://www.churchofjesuschrist.org/study/manual/teachings-brigham-young/chapter-10?lang=eng", "p1"))
assert ("(slug: kevin-j-hathaway): 1 talk\n\nPresidents of the Church (their Teachings of Presidents of the Church book):\n- Brigham Young (slug: brigham-young): 1 chapter\n\n"
        "Speakers of popular BYU speeches") in server.speaker_list(con), server.speaker_list(con)[-500:]
assert "We are perfect" in search_passages(con, "perfect sphere", ["brigham-young"], sources=["teachings of presidents of the church"])
# Talmage, for Jesus the Christ: a section of his own after the presidents, ranked with the apostles.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Chapter 5: Earthly Advent of the Christ Predicted", "The coming of Christ to earth was no unheralded event.", "james-e-talmage", "James E. Talmage", "Jesus the Christ", "1915", "https://www.churchofjesuschrist.org/study/manual/jesus-the-christ/chapter-5?lang=eng", "p1"))
assert ("- Brigham Young (slug: brigham-young): 1 chapter\n\nApostle James E. Talmage (his book Jesus the Christ):\n- James E. Talmage (slug: james-e-talmage): 1 chapter\n\n"
        "Speakers of popular BYU speeches") in server.speaker_list(con), server.speaker_list(con)[-500:]
assert server.level("james-e-talmage") == 0 and "unheralded" in search_passages(con, "unheralded", None, sources=["jesus the christ"])
# The two councils, for their proclamations: a line of their own right after the roster, ranked with the apostles.
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("The Family: A Proclamation to the World", "The family is central to the Creator's plan.", "first-presidency-and-twelve", "The First Presidency and the Quorum of the Twelve Apostles", "Proclamations", "1995-09-23", "https://www.churchofjesuschrist.org/study/scriptures/the-family-a-proclamation-to-the-world/the-family-a-proclamation-to-the-world?lang=eng", "p1"))
listed = server.speaker_list(con)
assert "\n\nThe First Presidency and the Quorum of the Twelve Apostles together (their proclamations):\n- The First Presidency and the Quorum of the Twelve Apostles (slug: first-presidency-and-twelve): 1 proclamation\n\nOther General Conference speakers" in listed, listed[:3000]
assert server.level("first-presidency-and-twelve") == 0 and "Creator" in search_passages(con, "creator plan", None, sources=["proclamations"])
con.execute("DELETE FROM passages WHERE speaker IN ('brigham-young', 'james-e-talmage', 'first-presidency-and-twelve')")
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Saints, Volume 1, Chapter 1: “Ask in Faith”", "In 1815, the island of Sumbawa was lush and green with recent rain.", "church", "The Church of Jesus Christ of Latter-day Saints", "Saints", "2018-09", "https://www.churchofjesuschrist.org/study/history/saints-v1/01-ask-in-faith?lang=eng", "p_a"))
assert server.speaker_list(con).endswith("(slug: church): 1 Gospel Topics essay and 1 Saints chapter"), server.speaker_list(con)[-200:]
for n in (1, 2):  # #57: "entries", where "essay" still takes a plain s
    con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (f"Bible Dictionary, E{n}", "An entry.", "church", "The Church of Jesus Christ of Latter-day Saints", "Bible Dictionary", "2025", f"https://www.churchofjesuschrist.org/study/scriptures/bd/e{n}?lang=eng", "p1"))
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Essay 2", "An essay.", "church", "The Church of Jesus Christ of Latter-day Saints", "Gospel Topics Essays", "2014-10", "https://x/essay2", "p1"))
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Come, Follow Me—New Testament 2027, L", "A lesson.", "church", "The Church of Jesus Christ of Latter-day Saints", "Come, Follow Me", "2027-01-04", "https://x/cfm1", "p1"))
assert server.speaker_list(con).endswith("(slug: church): 2 Bible Dictionary entries and 1 Come, Follow Me lesson and 2 Gospel Topics essays and 1 Saints chapter"), server.speaker_list(con)[-200:]
con.execute("DELETE FROM passages WHERE url = 'https://x/cfm1'")
con.execute("DELETE FROM passages WHERE source = 'Bible Dictionary' OR url = 'https://x/essay2'")
essays_only = search_passages(con, "race priesthood", None, sources=["gospel topics essays"])

# Issue #32: results come highest authority first: the First Presidency and the Twelve (living, then died), other Church
# leaders, then BYU faculty and staff and the Church's publications; within a level, best match first.
assert [server.level(s) for s in ("dallin-h-oaks", "jeffrey-r-holland", "brigham-young", "camille-n-johnson", "kevin-j-hathaway", "lynn-g-robbins", "j-b-haws", "kalani-sitake", "church")] == [0, 0, 0, 1, 1, 1, 2, 2, 2]
ranked = connect(":memory:")
for speaker, name, source, text in [
    ("j-b-haws", "J.B. Haws", "BYU Speeches", "Covenant covenant covenant: every covenant we make binds us to the Savior in love."),  # the best word match
    ("church", "The Church of Jesus Christ of Latter-day Saints", "Gospel Topics Essays", "A covenant is a sacred agreement between God and His children on the earth."),
    ("kevin-j-hathaway", "Kevin J. Hathaway", "General Conference", "Keeping each covenant covenant lets steady faith grow through every season of life."),
    ("jeffrey-r-holland", "Jeffrey R. Holland", "General Conference", "Our covenant with Him is the anchor that holds when the storms of life rage."),
    ("dallin-h-oaks", "Dallin H. Oaks", "General Conference", "The covenant path leads home to our Heavenly Father and to all He promises us."),
]:
    ranked.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("T", text, speaker, name, source, "2025-10", f"https://x/{speaker}", "p1"))
order = re.findall(r"## \d+\. (.+?), \"", search_passages(ranked, "covenant", None))
assert order == ["Dallin H. Oaks", "Jeffrey R. Holland (died 2025)", "Kevin J. Hathaway", "J.B. Haws", "The Church of Jesus Christ of Latter-day Saints"], order
assert "\nQuorum of the Twelve" not in search_passages(ranked, "covenant", None) and "\nBYU faculty and staff, and Church publications · BYU Speeches" in search_passages(ranked, "covenant", None)
assert server.GOSPEL.startswith("Use these tools for every gospel question") and "Saints" in server.FILTERS
# The answer shape also rides under every result list (#45): clients weigh tool results above server instructions.
assert search_passages(ranked, "covenant", None).endswith(server.HOW_TO_ANSWER)
assert not search_passages(ranked, "zzzunfound", None).endswith(server.HOW_TO_ANSWER)  # nothing found: no note
assert "Paul V. Johnson" not in server.HOW_TO_ANSWER  # a placeholder, never a real speaker beside the results
# Spread (#51): unless asked for, one kind of source fills at most half the list; held-back matches refill it when the
# other kinds can't.
sp = connect(":memory:")
for n in range(6):
    sp.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (f"Essay {n}", f"Plural marriage, part {n}: the essays explain plural marriage and its history.", "church", "The Church of Jesus Christ of Latter-day Saints", "Gospel Topics Essays", "2014-10", f"https://x/e{n}", "p1"))
by_source = lambda out: [s for s in re.findall(r"· ([^,\n]+), \d", out)]
assert by_source(search_passages(sp, "plural marriage", None, 4)).count("Gospel Topics Essays") == 4  # only essays: the list still fills
for n in range(2):
    sp.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (f"Saints {n}", f"Joseph walked the riverbank for hours, chapter {n}, praying long into the night about the many hard questions before him, including plural marriage, until the dawn came over Nauvoo.", "church", "The Church of Jesus Christ of Latter-day Saints", "Saints", "2018-09", f"https://x/s{n}", "p1"))
assert sorted(by_source(search_passages(sp, "plural marriage", None, 4))) == ["Gospel Topics Essays"] * 2 + ["Saints"] * 2
assert by_source(search_passages(sp, "plural marriage", None, 4, sources=["Gospel Topics Essays"])) == ["Gospel Topics Essays"] * 4  # asked for
assert "words left out marked …" in server.ANSWER and "words left out of a quote or verse with …" in server.HOW_TO_ANSWER  # #53
assert "say you didn't find it, not that it isn't there" in server.ANSWER and "not that it isn't there" in server.HOW_TO_ANSWER

# related (#47): parallels in other talks by meaning; never the same talk, one per talk, the closest of each kind of
# source first, then the closest; weak matches left out; a sources filter.
import numpy as np
def meaning(cos):  # a unit vector at a known closeness to the first axis, stored the way fetch stores meanings
    v = np.zeros(fetch.DIMENSIONS, dtype=np.float32)
    v[0], v[1] = cos, (1 - cos * cos) ** 0.5
    return fetch.compact(v).tobytes()
rel = connect(":memory:")
for title, speaker, name, source, text, cos in [
    ("A", "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "Repentance is a joyful daily turning toward the Savior.", 1.0),
    ("A", "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "Each day we can turn again toward the Savior with joy.", 1.0),
    ("B", "kevin-j-hathaway", "Kevin J. Hathaway", "General Conference", "Turning to Christ each day brings a quiet and lasting joy.", 0.95),
    ("B", "kevin-j-hathaway", "Kevin J. Hathaway", "General Conference", "Daily repentance draws us closer to the Savior and His joy.", 0.96),
    ("C", "church", "The Church of Jesus Christ of Latter-day Saints", "Saints", "The young prophet knelt and asked forgiveness, and he felt joy.", 0.80),
    ("D", "neil-l-andersen", "Neil L. Andersen", "General Conference", "Repentance is not a punishment but a daily path to joy.", 0.99),
    ("E", "church", "The Church of Jesus Christ of Latter-day Saints", "Ensign", "The harvest that autumn was larger than any year before it.", 0.50),
]:
    rel.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (title, text, speaker, name, source, "2024-10", f"https://www.churchofjesuschrist.org/study/t/{title}?lang=eng", None))
    rel.execute("INSERT INTO meanings VALUES ('passages', last_insert_rowid(), ?)", (meaning(cos),))
server._meanings.clear()  # cached by table and count, not by connection
found = lambda out: re.findall(r'## \d+\. .+?, "(\w)" ¶(\d+)', out)
assert found(server.related_passages(rel, "t/A", 1)) == [("D", "1"), ("B", "2"), ("C", "1")], server.related_passages(rel, "t/A", 1)
assert found(server.related_passages(rel, "t/A", 1, limit=2)) == [("D", "1"), ("C", "1")]  # Saints before a second conference talk
assert found(server.related_passages(rel, "t/A", 1, sources=["Saints"])) == [("C", "1")]
assert server.related_passages(rel, "t/A", 1).endswith(server.HOW_TO_ANSWER)
assert server.related_passages(rel, "t/A", 9) == "This talk has 2 paragraphs: ask for ¶1 to ¶2."
assert server.related_passages(rel, "t/Z", 1).startswith("No talk with the ID t/Z.")
assert server.related_passages(rel, "t/A", 1, sources=["Conference"]).startswith("Unknown source: Conference.")
server._meanings.clear()
# The answer shape: a literal credit-line example, exact words only, month-and-year dates.
assert "every quote exact" in server.ANSWER and "Credit line" in server.ANSWER and "your own words" in server.ANSWER
for guide in (server.ANSWER, server.HOW_TO_ANSWER):  # #139: three sizes, the user's wish first, then More on this
    assert all(w in guide for w in ("about 300 words, and 1 quote is enough", "about 600 words, 2–8 quotes", "or the user asks for depth", "more than 8 quotes once past 1,000 words",
                                    "a new teaching, source or period, never to repeat a point", "More on this: up to five")), guide
    assert "about 1,000 words" not in guide and "two to four" not in guide and "offer more" not in guide
assert "never as an opening disclaimer" in server.ANSWER
for rule in ("Retell a story briefly (read around its ¶ with get_talk) and quote its key paragraph", "Connect sources: related finds parallels to any passage above in other talks, sources and decades",
             "Search before saying the sources don't cover something", "when Saints or an essay quotes someone, say whose words they are", "each as a block quote with its result's Credit line under it as is"):
    assert rule in server.HOW_TO_ANSWER, rule  # main's wording kept: only the length, quote size and count and More on this changed
assert "Quote each verse whole" in server.QUOTE_VERSES and "the cuts are in the passage itself" in server.WHOLE
assert all(server.WHOLE in g and "not the quotes" in g for g in (server.ANSWER, server.HOW_TO_ANSWER))  # whole paragraphs, which cost the answer no length
# Credit lines are written by the server (#49): month and year, the speaker in bold, the title in italics, and for the
# Church's own publications the work alone.
assert server.month_year("2021-09-14") == "September 2021" and server.month_year("2025-10") == "October 2025" and server.month_year("1990") == "1990"
assert server.credit("dale-g-renlund", "Dale G. Renlund", "Lifelong Conversion", "BYU Speeches", "2021-09-14", "https://l") == (
    "— **Dale G. Renlund**, *Lifelong Conversion*, BYU Speeches, September 2021 · [Source](https://l)")
assert server.credit("jeffrey-r-holland", "Jeffrey R. Holland", "T", "General Conference", "2024-04", "https://l").startswith("— **Jeffrey R. Holland (died 2025)**, *T*")
assert server.credit("church", "The Church of Jesus Christ of Latter-day Saints", "Topics and Questions, Zion", "Topics and Questions", "2023", "https://l") == "— *Topics and Questions*, Zion, 2023 · [Source](https://l)"
assert server.credit("church", "The Church of Jesus Christ of Latter-day Saints", "Saints, Volume 1, Chapter 36: “Incline Them to Gather”", "Saints", "2018-09", "https://l") == (
    "— *Saints*, Volume 1, Chapter 36: “Incline Them to Gather”, September 2018 · [Source](https://l)")
assert server.credit("church", "The Church of Jesus Christ of Latter-day Saints", "Come, Follow Me—New Testament 2027, January 4–10. We Have Come to Worship Him", "Come, Follow Me", "2027-01-04", "https://l") == (
    "— *Come, Follow Me*—New Testament 2027, January 4–10. We Have Come to Worship Him, January 2027 · [Source](https://l)")  # #75: the work named once
assert "Come, Follow Me is a study guide" in server.ANSWER and "Come, Follow Me is a study guide" in server.HOW_TO_ANSWER and "; Bible Dictionary; Topics and Questions; Come, Follow Me; Teachings of Presidents of the Church; Jesus the Christ; Proclamations." in server.FILTERS
assert server.credit("church", "The Church of Jesus Christ of Latter-day Saints", "Bible Dictionary, Atonement", "Bible Dictionary", "2025", "https://l") == (
    "— *Bible Dictionary*, Atonement, 2025 · [Source](https://l)")  # #57: the work named once
assert all("the Bible Dictionary and Topics and Questions are study aids, never scripture or doctrine" in t for t in (server.ANSWER, server.HOW_TO_ANSWER)) and "Bible Dictionary" in server.FILTERS
assert server.credit("church", "The Church of Jesus Christ of Latter-day Saints", "Mother in Heaven", "Gospel Topics Essays", "2015-10", "https://l") == (
    "— *Mother in Heaven*, Gospel Topics Essays, October 2015 · [Source](https://l)")
assert "\nCredit: — **Dallin H. Oaks**, *T*, General Conference, October 2025 · [Source](https://x/dallin-h-oaks&id=p1#p1)\n" in search_passages(ranked, "covenant", None)
assert "related" in server.ANSWER and "get_talk" in server.ANSWER and "whose words they are" in server.ANSWER  # #47
assert "related" in server.HOW_TO_ANSWER and "own words" in server.HOW_TO_ANSWER
assert "Race and the Priesthood" in essays_only and "General Conference" not in essays_only, essays_only
# Leaders who have died are marked wherever a name shows, so living voices can come first; a joint talk marks only them.
nelson = "https://www.churchofjesuschrist.org/study/general-conference/2024/10/57nelson?lang=eng"
con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Joy", "Joy is a gift for the faithful who strive to live righteously and follow the Savior.", "russell-m-nelson", "Russell M. Nelson and Wendy W. Nelson", "General Conference", "2024-10", nelson, "p1"))
assert '## 1. Russell M. Nelson (died 2025) and Wendy W. Nelson, "Joy" ¶1\n' in search_passages(con, "joy faithful strive", ["russell-m-nelson"])
assert "\nRussell M. Nelson (died 2025) and Wendy W. Nelson · General Conference, 2024-10\n" in talk_text(con, nelson)
assert "- Russell M. Nelson (died 2025) and Wendy W. Nelson, 2024-10" in list_sources(con, "russell-m-nelson")
assert "(died" not in list_sources(con, "henry-b-eyring")
assert "- BYU Speeches: 1" in recent_additions(con, "dallin-h-oaks", 90, today)  # Old News: an older addition, counted
assert "Nothing added" in recent_additions(con, "henry-b-eyring", 30, today)
assert new.startswith("Last update: none finished yet.")  # the test index has never finished a full run

# Scriptures: verses only (no chapter heading or "The End"), numbers from the id, titles with non-breaking spaces cleaned.
chapter = {"meta": {"title": "1\xa0Nephi 3"}, "content": {"body":
    '<p id="study_summary1">Nephi and his brethren return.</p><p class="verse" id="p1">1 And it came to pass.</p>'
    '<p class="verse" id="p7">7 I will go and do the things which the Lord hath commanded.</p><p id="p8">Nephi.</p><p id="closing1">The End</p>'}}
def scripture_site(chapters):
    """Every volume's listing page links its chapters; each chapter's page holds its <article>."""
    def get(url):
        uri = url.split("/study", 1)[1].split("?")[0]
        if uri in chapters:
            return f'<html><title>{chapters[uri]["meta"]["title"]}</title><main><article data-uri="{uri}">{chapters[uri]["content"]["body"]}</article></main></html>'
        if uri.count("/") == 2:  # /scriptures/<volume>
            return "<main>" + "".join(f'<a href="/study{c}?lang=eng">{c}</a>' for c in chapters) + "</main>"
        raise urllib.error.HTTPError(url, 404, "test", None, None)
    return get
fetch.get = scripture_site({"/scriptures/bofm/1-ne/3": chapter})
url = "https://www.churchofjesuschrist.org/study/scriptures/bofm/1-ne/3?lang=eng"
assert list(fetch.scriptures(set())) == [("/scriptures/bofm/1-ne/3", [
    ("1 Nephi 3:1", "And it came to pass.", "Book of Mormon", "1 Nephi", 3, 1, url, "p1"),
    ("1 Nephi 3:7", "I will go and do the things which the Lord hath commanded.", "Book of Mormon", "1 Nephi", 3, 7, url, "p7")],
    f'<article data-uri="/scriptures/bofm/1-ne/3">{chapter["content"]["body"]}</article>')]  # the page too, kept with its verse footnotes
assert list(fetch.scriptures({"/scriptures/bofm/1-ne/3"})) == []  # a saved chapter isn't fetched again
declaration = {"meta": {"title": "Official Declaration 2"}, "content": {"body": '<p id="p1">To Whom It May Concern:</p><p id="p2">We have watched.</p>'}}
fetch.get = scripture_site({"/scriptures/dc-testament/od/2": declaration})
assert [row[0] for _, rows, _ in fetch.scriptures(set()) for row in rows] == ["Official Declaration 2:1", "Official Declaration 2:2"]  # nothing numbered: all kept

# Verse footnotes (#124): each kind in a note is a row, with the word its marker wraps; each verse a note links is a
# link to that verse, in the verses table's own link form, the verse the Church names marked as named.
S = "https://www.churchofjesuschrist.org/study/scriptures"
noted = ('<p class="verse" id="p7"><span class="verse-number">7 </span>I <a class="study-note-ref" href="#note7_a"><sup class="marker" '
         'data-value="a"></sup>will</a> go, for he shall <a class="study-note-ref" href="#note7_c"><sup class="marker" data-value="c"></sup>'
         'prepare</a> a way.</p><footer class="x inlineFootnotes"><ul><li data-full-marker="7a"><p id="note7_a_p1"><span data-note-category="cross-ref">'
         '<a class="scripture-ref" href="/study/scriptures/ot/1-kgs/17?lang=eng&amp;id=p11-p13#p13">1 Kgs. 17:13 (11–13)</a>. </span>'
         '<span data-note-category="tg"><a class="scripture-ref" href="/study/scriptures/tg/faith?lang=eng"><small>TG</small> Faith</a>.</span></p></li>'
         '<li data-full-marker="7c"><p id="note7_c_p1"><span data-note-category="trn"><small>HEB</small> made <span class="language"><i>ready</i></span>; '
         'see <a class="scripture-ref" href="/study/scriptures/bofm/1-ne/17?lang=eng&amp;id=p3%2Cp50#p3">1 Ne. 17:3, 50</a>. </span>'
         '<span data-note-category="jst"><a class="scripture-ref" href="/study/scriptures/jst/jst-gen/1?lang=eng&amp;id=p1#p1"><small>JST</small> Gen. 1:1</a>.</span></p></li></ul></footer>')
assert fetch.verse_footnotes(noted) == (
    [(7, "a", "cross-ref", "will", "1 Kgs. 17:13 (11–13)."), (7, "a", "tg", "will", "TG Faith."),
     (7, "c", "trn", "prepare", "HEB made ready; see 1 Ne. 17:3, 50."), (7, "c", "jst", "prepare", "JST Gen. 1:1.")],
    [(7, "a", "cross-ref", f"{S}/ot/1-kgs/17?lang=eng", v, v == 13) for v in (11, 12, 13)]
    + [(7, "c", "trn", f"{S}/bofm/1-ne/17?lang=eng", 3, True), (7, "c", "trn", f"{S}/bofm/1-ne/17?lang=eng", 50, False)])  # no JST appendix link
twice = '<a class="scripture-ref" href="/study/scriptures/bofm/alma/32?lang=eng">Alma 32</a>' * 2
assert fetch.verse_footnotes(f'<li data-full-marker="1a"><span data-note-category="cross-ref">{twice}</span></li>')[1] == [
    (1, "a", "cross-ref", f"{S}/bofm/alma/32?lang=eng", None, False)]  # a whole chapter names no verse; linked twice, kept once

# An older database reads its chapters' footnotes during its next update, once, chapter by chapter: one that fails waits
# for the next update while the rest are saved, and its verses are never touched.
vf = connect(":memory:")
ne3, gen1 = f"{S}/bofm/1-ne/3?lang=eng", f"{S}/ot/gen/1?lang=eng"
vf.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", [
    ("1 Nephi 3:7", "I will go, for he shall prepare a way.", "Book of Mormon", "1 Nephi", 3, 7, ne3, "p7"),
    ("Genesis 1:1", "In the beginning.", "Old Testament", "Genesis", 1, 1, gen1, "p1")])
fetch.get = fake_site({"/scriptures/bofm/1-ne/3": f'<article data-uri="/scriptures/bofm/1-ne/3">{noted}</article>'}, error=503)
real_sleep, fetch.time.sleep = fetch.time.sleep, lambda s: None  # get()'s retry waits
assert fetch.chapter_footnotes(vf) is False  # Genesis 1 failed: tried again next update
assert vf.execute("SELECT COUNT(*) FROM verse_footnotes WHERE url = ? AND verse = 7", (ne3,)).fetchone()[0] == 4
assert vf.execute("SELECT COUNT(*) FROM verse_links WHERE url = ?", (ne3,)).fetchone()[0] == 5
assert zlib.decompress(vf.execute("SELECT html FROM pages WHERE url = ?", (ne3,)).fetchone()[0]).decode().startswith("<article")
assert [r for (r,) in vf.execute("SELECT v.ref FROM verse_links c JOIN verses v ON v.url = c.url AND v.verse = c.verse")] == ["1 Nephi 3:7"] * 5
fetch.get = fake_site({"/scriptures/ot/gen/1": '<article data-uri="/scriptures/ot/gen/1"><p class="verse" id="p1">1 In the beginning.</p></article>'})
assert fetch.chapter_footnotes(vf) is True and vf.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 2  # only Genesis 1 asked for
fetch.get = lambda url: (_ for _ in ()).throw(AssertionError("every chapter is done: nothing to fetch"))
assert fetch.chapter_footnotes(vf) is True and vf.execute("SELECT COUNT(*) FROM verses").fetchone()[0] == 2
fetch.time.sleep = real_sleep
fetch.get = real_get

# related with a reference (#125): the Church's cross-references, every one, one reference per link, before related
# verses found by meaning, which skip the verse itself, its next-door verses, its cross-references and weak matches.
vp = connect(":memory:")
ne17, kgs17, alma32, ether12 = (f"{S}/{p}?lang=eng" for p in ("bofm/1-ne/17", "ot/1-kgs/17", "bofm/alma/32", "bofm/ether/12"))
for ref, url, v, cos in [("1 Nephi 3:7", ne3, 7, 1.0), ("1 Nephi 3:6", ne3, 6, 0.99), ("1 Nephi 3:8", ne3, 8, 0.99), ("1 Nephi 3:15", ne3, 15, 0.95),
                         ("1 Nephi 17:3", ne17, 3, 0.97), ("1 Nephi 17:50", ne17, 50, 0.5), ("Alma 32:21", alma32, 21, 0.98),
                         ("Ether 12:6", ether12, 6, 0.90), ("Genesis 1:1", gen1, 1, 0.3)] + [(f"1 Kings 17:{n}", kgs17, n, 0.5) for n in range(11, 16)]:
    book, chapter = ref.rsplit(" ", 1)[0], int(ref.split(" ")[-1].split(":")[0])
    vp.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", (ref, f"Text of {ref}.", "V", book, chapter, v, url, f"p{v}"))
    vp.execute("INSERT INTO meanings VALUES ('verses', last_insert_rowid(), ?)", (meaning(cos),))
server._meanings.clear()
vp.execute("SAVEPOINT unready")
vp.execute("DELETE FROM meanings")
assert "Meanings aren't ready yet" in server.verse_parallels(vp, "1 Nephi 3:7")
vp.execute("ROLLBACK TO unready")
server._meanings.clear()
no_notes = server.verse_parallels(vp, "1 Nephi 3:7")  # an older library: its footnotes come with the next update
assert "next weekly update" in no_notes and "## Related verses" in no_notes and "[1 Nephi 3:15]" in no_notes, no_notes
vp.execute("INSERT INTO pages VALUES (?, ?)", (ne3, b""))  # the chapter's footnotes read: none link anything
assert "This verse's footnotes link no other verse." in server.verse_parallels(vp, "1 Nephi 3:7")
vp.executemany("INSERT INTO verse_footnotes VALUES (?,?,?,?,?,?)", [(ne3, 7, "a", "cross-ref", "will", ""), (ne3, 7, "c", "cross-ref", "prepare", "")])
vp.executemany("INSERT INTO verse_links VALUES (?,?,?,?,?,?,?)", [(ne3, 7, "a", "cross-ref", kgs17, n, n == 15) for n in range(11, 16)] + [
    (ne3, 7, "c", "cross-ref", ne17, 3, True), (ne3, 7, "c", "cross-ref", ne17, 50, False), (ne3, 7, "c", "cross-ref", alma32, None, False),
    (ne3, 7, "c", "trn", ether12, 6, True)])  # a Hebrew note's link isn't a cross-reference
parallels = server.verse_parallels(vp, "1 Nephi 3:7")
assert parallels.startswith("# Gospel parallels to 1 Nephi 3:7\n"), parallels
# the Church's own form: the verse it names, then the range to read, linked at the named verse; a list stays a list
assert (f"## Cross-references (the Church's, from this verse's footnotes)\n- 7a, on “will”: [1 Kings 17:15 (11–15)]({kgs17}&id=p15#p15)\n"
        f"- 7c, on “prepare”: [1 Nephi 17:3, 50]({ne17}&id=p3#p3) · [Alma 32]({alma32})\n") in parallels, parallels
related_part = parallels.split("## Related verses")[1]
assert re.findall(r"\[(.+?)\]", related_part) == ["1 Nephi 3:15", "Ether 12:6"], related_part  # not 3:6, 3:8, 17:3, Alma 32:21 or Genesis 1:1
assert "use only one that teaches the same truth" in related_part.split("\n")[1] and "never call it the Church's link" in related_part.split("\n")[1]
assert "Text of Ether 12:6." in related_part and parallels.index("## Cross-references") < parallels.index("## Related verses")
assert [r[0] for r in server.related_verses(vp, ne3, 7, bar=0)][:3] == ["Alma 32:21", "1 Nephi 17:3", "1 Nephi 3:15"]  # unfiltered, for the guard
vp.execute("DELETE FROM meanings WHERE tbl = 'verses' AND id IN (SELECT rowid FROM verses WHERE ref IN ('1 Nephi 3:15', 'Ether 12:6'))")
server._meanings.clear()
assert "None is close enough in meaning" in server.verse_parallels(vp, "1 Nephi 3:7")
# A whole-chapter cross-reference skips a whole chapter of close verses: the related verses past them are still found
wide = connect(":memory:")
alma1, alma2, ether1 = (f"{S}/bofm/{p}?lang=eng" for p in ("alma/1", "alma/2", "ether/1"))
for ref, url, v, cos in [("Alma 1:1", alma1, 1, 1.0), ("Ether 1:1", ether1, 1, 0.9)] + [(f"Alma 2:{n}", alma2, n, 0.99) for n in range(1, 31)]:
    wide.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", (ref, "x", "V", ref.split(" ")[0], int(ref.split(" ")[1].split(":")[0]), v, url, f"p{v}"))
    wide.execute("INSERT INTO meanings VALUES ('verses', last_insert_rowid(), ?)", (meaning(cos),))
wide.execute("INSERT INTO pages VALUES (?, ?)", (alma1, b""))
wide.execute("INSERT INTO verse_links VALUES (?, 1, 'a', 'cross-ref', ?, NULL, 0)", (alma1, alma2))
server._meanings.clear()
assert "[Ether 1:1]" in server.verse_parallels(wide, "Alma 1:1"), server.verse_parallels(wide, "Alma 1:1")
server._meanings.clear()
assert "Give one verse" in server.verse_parallels(vp, "1 Kings 17:11-13") and "No book called" in server.verse_parallels(vp, "Hezekiah 1:1")
server._meanings.clear()

# A study result for a well-cited verse (#126): footnotes linked by name, counts by decade, who cites it most, the verse's
# own phrases counted from talk text, and passages chosen for the speaker's own words, one per speaker and decade.
st = connect(":memory:")
st.execute(f"PRAGMA user_version = {fetch.VERSION}")
alma5, mosiah27 = f"{S}/bofm/alma/5?lang=eng", f"{S}/bofm/mosiah/27?lang=eng"
born = "And now behold, I ask of you, my brethren of the church, have ye spiritually been born of God? Have ye received his image in your countenances?"
st.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", [("Alma 5:14", born, "Book of Mormon", "Alma", 5, 14, alma5, "p14"),
    ("Mosiah 27:25", "Marvel not that all mankind must be born again.", "Book of Mormon", "Mosiah", 27, 25, mosiah27, "p25")])
st.execute("INSERT INTO pages VALUES (?, ?)", (alma5, b""))
st.executemany("INSERT INTO verse_footnotes VALUES (?,?,?,?,?,?)", [(alma5, 14, "a", "cross-ref", "born", "Mosiah 27:25."), (alma5, 14, "a", "tg", "born", "TG Born of God.")])
st.execute("INSERT INTO verse_links VALUES (?, 14, 'a', 'cross-ref', ?, 25, 1)", (alma5, mosiah27))
own = " Every one of us must answer this question for ourselves, honestly and often, as we kneel in prayer and look at the way we treat the people closest to us each day."
for slug, name, date, text, note in [
    ("david-a-bednar", "David A. Bednar", "1985-04", "Alma asked the members of the church in Zarahemla a searching question in Alma 5:14." + own, None),
    ("dallin-h-oaks", "Dallin H. Oaks", "1998-04", "Alma asked, “Have ye spiritually been born of God?”" + own, None),
    ("dallin-h-oaks", "Dallin H. Oaks", "2000-01", "Alma asked, “Have ye spiritually been born of God?”" + own, None),  # the same talk in the Ensign
    # Shares only five words: an echo, below every passage that quotes or teaches it, though its decade is new
    ("gordon-b-hinckley", "Gordon B. Hinckley", "1975-04", "My brethren of the church, have we" + own[:-1] + "?", 1),  # 6 words, 2 distinctive
    ("church", "The Church of Jesus Christ of Latter-day Saints", "2024-02", "Alma speaks to “my brethren of the church.”", 1),
    ("church", "The Church of Jesus Christ of Latter-day Saints", "2024-03", "Alma speaks to “my brethren of the whole church.”", 1),  # an added word
    ("henry-b-eyring", "Henry B. Eyring", "2005-04", "“" + born + "”", 1),
    ("dallin-h-oaks", "Dallin H. Oaks", "2010-04", "Alma's words ring out: “have ye spiritually been born of God?”" + own, 2),
    ("jeffrey-r-holland", "Jeffrey R. Holland", "2015-04", "Can we say we have “received his image in [our] countenances”?" + own, 3),
    ("church", "The Church of Jesus Christ of Latter-day Saints", "2024-01", "Ponder the questions Alma asks the people. How would you answer them?", 1),
]:
    link, title = f"https://x/{slug}/{date}", "Talk 1998-04" if date == "2000-01" else f"Talk {date}"
    st.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", [(title, text, slug, name, "General Conference", date, link, "p1"),
                                                                     (title, "The next paragraph, where the speaker goes on.", slug, name, "General Conference", date, link, "p2")])
    st.execute("INSERT INTO citations VALUES (?, 1, ?, 14, ?)", (link, alma5, note))
studied = lookup_verses(st, "Alma 5:14")
assert f"### Church-made links (verse footnotes)\n- 14a “born”: [Mosiah 27:25]({mosiah27}&id=p25#p25); TG Born of God.\n" in studied, studied
# A talk printed twice (same speaker and title within a few years) is one talk, of its first printing's decade (#126 review)
assert "\n9 passages in 9 talks cite Alma 5:14.\nTalks by decade: 1970s — 1 · 1980s — 1 · 1990s — 1 · 2000s — 1 · 2010s — 2 · 2020s — 3\n" in studied, studied
assert "Cite it most (talks): Dallin H. Oaks — 2 · " in studied and "Latter-day Saints —" not in studied, studied  # the Church's lessons aren't a speaker
# A short phrase needs all its distinctive words, and an added word ("whole") breaks a quote, where a swapped one ("[our]") doesn't
assert ("Phrases of the verse quoted most (talks quoting each, counted from their text): “my brethren of the church” — 3 · "
        "“have ye spiritually been born of God” — 3 · “Have ye received his image in your countenances” — 2\n") in studied, studied
# Own words first, one per speaker and decade (Oaks once); then the verse quoted back, marked; the footnote-only lesson not at all
assert re.findall(r"^## \d\. (.+?), ", studied, re.M) == ["David A. Bednar", "Dallin H. Oaks", "Henry B. Eyring", "Jeffrey R. Holland (died 2025)"], studied
assert studied.count("Talk 1998-04") == 2 and "2000-01" not in studied and "Talk 2010-04" not in studied, studied  # 2: heading, credit
assert "How it uses the verse: names the verse in its text without quoting it." in studied
assert "How it uses the verse: quotes the verse, with the speaker's own words around it." in studied
assert "How it uses the verse: only quotes the verse, with few words of its own; any comment would follow in ¶2 (get_talk)." in studied
assert 'For every citing passage, call search with cites="Alma 5:14"' in studied and "Credit: — **Henry B. Eyring**, *Talk 2005-04*" in studied
assert "Mostly" not in studied and "Meanings aren't ready yet" in studied  # no meanings: related verses say so, the rest still shows
assert "Dallin H. Oaks — 2" not in lookup_verses(st, "Alma 5:14", speaker="dallin-h-oaks")  # one speaker's server: their talks only
oaks_only = lookup_verses(st, "Alma 5:14", speaker="dallin-h-oaks")
assert "How it uses the verse: echoes a phrase of it (“my brethren of the church”) without quoting it at length." in lookup_verses(st, "Alma 5:14", speaker="gordon-b-hinckley")
assert "2 passages in 2 talks by Dallin H. Oaks cite Alma 5:14." in oaks_only and "### 2 of the passages in full\nChosen for the speaker's own words about this verse; oldest first." in oaks_only, oaks_only
light = server.lookup_references(st, "Alma 5:14; Mosiah 27:25")  # light: links by name only, one count line, nothing else
assert light.split("\n\n---\n\n")[0].endswith(f"\n\n14 {born}\n\nChurch-made links:\n- 14a “born”: Mosiah 27:25; TG Born of God.\n"
                                                "Cited by 9 talks. Ask for Alma 5:14 alone for its full study: who taught from it, with passages."), light

# A whole chapter: a count per verse, as before, and its most-taught verses (#116)
st.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", [(f"Alma 5:{v}", "x", "Book of Mormon", "Alma", 5, v, alma5, f"p{v}") for v in (1, 2, 3)])
st.executemany("INSERT INTO citations VALUES (?, 1, ?, ?, NULL)", [(f"https://x/c{v}{n}", alma5, v) for v in (1, 2, 3) for n in range(v)])
assert "\nTalks citing each verse: 1 — 1 · 2 — 2 · 3 — 3 · 14 — 9\nMost taught: Alma 5:14 (9 talks) · Alma 5:3 (3 talks) · Alma 5:2 (2 talks)\n" in lookup_verses(st, "Alma 5")

con.execute(f"PRAGMA user_version = {fetch.VERSION}")  # citations built (none cite these verses)
assert "haven't been downloaded" in lookup_verses(con, "Moroni 10:4") and "haven't been downloaded" in search_verses(con, "faith", None)
for ref, text, volume, book, ch, v in [
    ("Moroni 10:3", "Behold, I would exhort you.", "Book of Mormon", "Moroni", 10, 3),
    ("Moroni 10:4", "Ask God with a sincere heart, with real intent, having faith in Christ.", "Book of Mormon", "Moroni", 10, 4),
    ("Moroni 10:5", "By the power of the Holy Ghost ye may know the truth of all things.", "Book of Mormon", "Moroni", 10, 5),
    ("Doctrine and Covenants 121:7", "My son, peace be unto thy soul.", "Doctrine and Covenants", "Doctrine and Covenants", 121, 7),
    ("Psalm 23:1", "The Lord is my shepherd; I shall not want.", "Old Testament", "Psalm", 23, 1),
]:
    con.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", (ref, text, volume, book, ch, v, f"https://s/{book}/{ch}?lang=eng", f"p{v}"))
four_five = lookup_verses(con, "moroni 10:4-5")
assert four_five.startswith("## Moroni 10:4-5\nCredit: — **Moroni 10:4–5** · [Source](https://s/Moroni/10?lang=eng&id=p4#p4)") and "Behold" not in four_five and "5 By the power" in four_five, four_five
whole = lookup_verses(con, "Moroni 10")  # no verse: the whole chapter
assert whole.startswith("## Moroni 10:3-5\n") and all(f"\n{v} " in whole for v in (3, 4, 5)), whole
assert "peace be unto thy soul" in lookup_verses(con, "D&C 121:7")
assert "my shepherd" in lookup_verses(con, "Psalms 23:1")
assert "No book called" in lookup_verses(con, "Hezekiah 1:1")
assert "has no verse 9" in lookup_verses(con, "Moroni 10:9")
assert "Give a reference" in lookup_verses(con, "Moroni")
# Context: verses around the request, within the chapter; the heading names only what was asked, and the asked verses are bold.
# One verse is a study result (#126): a bare library (no footnotes, meanings or citing talk) says so in each part.
assert lookup_verses(con, "Moroni 10:4", context=1) == """## Moroni 10:4 (with 1 verse of context)
Credit: — **Moroni 10:4** · [Source](https://s/Moroni/10?lang=eng&id=p4#p4)

3 Behold, I would exhort you.
**4** Ask God with a sincere heart, with real intent, having faith in Christ.
5 By the power of the Holy Ghost ye may know the truth of all things.

### Church-made links (verse footnotes)
This library doesn't have the verse footnotes yet: they arrive with the next weekly update. That is not the same as having none.

### Related verses (machine-found by meaning, not the Church's)
Meanings aren't ready yet (the next update fills them in), so related verses can't be found now.

### Who taught from it
No talk in the collection cites this verse, and none cites Moroni 10.""", lookup_verses(con, "Moroni 10:4", context=1)
edge = lookup_verses(con, "Moroni 10:4-5", context=3)  # the chapter's stored verses run out after 5: no error, nothing invented
assert edge.startswith("## Moroni 10:4-5 (with 3 verses of context)\n") and "\n3 Behold, I would exhort you.\n**4** Ask God with a sincere heart, with real intent, having faith in Christ.\n**5** By the power of the Holy Ghost ye may know the truth of all things.\n\n### Church-made links (verse footnotes)\n" in edge, edge
assert "No talk in the collection cites these verses" in edge, edge
assert "has no verse 9" in lookup_verses(con, "Moroni 10:9", context=10)  # neighbours exist, the asked verse doesn't
assert lookup_verses(con, "Moroni 10", context=2) == lookup_verses(con, "Moroni 10")  # a whole chapter has nothing around it
assert lookup_verses(con, "Moroni 10:4-5", context=-1) == lookup_verses(con, "Moroni 10:4-5")  # negative context means none
# Several references in one call (#123), split by semicolons: each answered as if asked alone, a wrong one without losing the rest.
# Several means fetch (#116): a light study result each, never a full one, with context as asked.
several = server.lookup_references(con, "Moroni 10:4; Hezekiah 1:1; D&C 121:7;", context=1)
assert several.split("\n\n---\n\n")[:2] == ["""## Moroni 10:4 (with 1 verse of context)
Credit: — **Moroni 10:4** · [Source](https://s/Moroni/10?lang=eng&id=p4#p4)

3 Behold, I would exhort you.
**4** Ask God with a sincere heart, with real intent, having faith in Christ.
5 By the power of the Holy Ghost ye may know the truth of all things.

Verse footnotes: not in this library yet.
No talk cites it. Ask for Moroni 10:4 alone for its full study: who taught from it, with passages.""", 'No book called "Hezekiah" in the standard works.'], several
assert "peace be unto thy soul" in several and "###" not in several, several
assert server.lookup_references(con, "Moroni 10:4") == lookup_verses(con, "Moroni 10:4")
assert server.lookup_references(con, "Moroni 10:4; moroni 10:4") == lookup_verses(con, "Moroni 10:4")  # one distinct reference: the study
con.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", ("Ether 1:1", "word " * 5000, "Book of Mormon", "Ether", 1, 1, "https://s/Ether/1?lang=eng", "p1"))
assert server.lookup_references(con, "Ether 1; Moroni 10:4; Moroni 10:5").endswith("\n\nNot shown, because this call is full: Moroni 10:4; Moroni 10:5. Call again for the rest.")
con.execute("DELETE FROM verses WHERE book = 'Ether'")
assert server.lookup_references(con, " ; ").startswith("Give a reference like")
assert "## Moroni 10:4\n" in search_verses(con, "sincere intent", None)
assert "No verse matched" in search_verses(con, "sincere intent", "ot")  # volume filter, by short name
assert "Psalm 23:1" in search_verses(con, "shepherd", "Old Testament")

# Footnotes land on the ¶ whose marker points to them; one marked in a caption has no ¶ and is dropped. Scripture links
# are kept with their ¶, and with the footnote number when they sit in a footnote.
church = (
    '<p class="author-name">By Elder X</p><p id="p1">Ask in faith.<a class="note-ref" href="#note1"><sup class="marker" data-value="1"></sup></a></p>'
    '<p id="p2">Read <a class="scripture-ref" href="/study/scriptures/dc-testament/dc/76?lang=eng&amp;id=p58-p59#p58">D&amp;C 76:58–59</a> often.<a class="note-ref" href="#note2"><sup class="marker"></sup></a></p>'
    '<p id="figure1_p1">A photo.<a class="note-ref" href="#note3"><sup class="marker"></sup></a></p>'
    '<footer class="notes"><p class="title" id="note_title1">Notes</p><ol>'
    '<li id="note1"><p id="p_yySqc">See <a class="scripture-ref" href="/study/scriptures/bofm/moro/10?lang=eng&amp;id=p4%2C5#p4">Moroni 10:4, 5</a>.</p></li>'
    '<li id="note2"><p id="note2_p1">James E. Faust, “Salt Lake Tabernacle Rededication,” <cite>Liahona</cite>, May 2007, 39.</p></li>'
    '<li id="note3"><p id="note3_p1">Photo by someone.</p></li></ol></footer>'
)
talk = fetch.read_talk(church)
assert talk.paras == [("p1", "Ask in faith."), ("p2", "Read D&C 76:58–59 often.")], talk.paras
assert talk.notes == [(1, 1, "See Moroni 10:4, 5."), (2, 2, "James E. Faust, “Salt Lake Tabernacle Rededication,” Liahona, May 2007, 39.")], talk.notes
assert talk.links == [(2, None, "/study/scriptures/dc-testament/dc/76?lang=eng&id=p58-p59#p58"), (1, 1, "/study/scriptures/bofm/moro/10?lang=eng&id=p4%2C5#p4")], talk.links
assert paragraphs(church) == talk.paras
# A marker's link names its footnote; the number it shows can differ ("#note4" showing 2) and doesn't count.
shown_other = fetch.read_talk('<p id="p1">Saints.<a class="note-ref" href="#note4"><sup class="marker">2</sup></a></p><p id="p2">Later.<a class="note-ref" href="#note2"><sup class="marker">3</sup></a></p>'
                              '<ol><li id="note2"><p id="x">Second.</p></li><li id="note4"><p id="y">Fourth.</p></li></ol>')
assert shown_other.notes == [(1, 4, "Fourth."), (2, 2, "Second.")], shown_other.notes
# Older pages put a footnote's paragraphs loose (note1_p1, note1_p2): one footnote, links from both.
loose = fetch.read_talk('<p id="p1">Pray.<a href="#note1"><sup>1</sup></a></p><p id="note1_p1">See <a href="/study/scriptures/bofm/moro/10?lang=eng&amp;id=p4#p4">Moroni 10:4</a>.</p><p id="note1_p2">Also a comment.</p>')
assert loose.notes == [(1, 1, "See Moroni 10:4. Also a comment.")] and loose.links == [(1, 1, "/study/scriptures/bofm/moro/10?lang=eng&id=p4#p4")], loose
# BYU: the API text has bare numbered markers; the notes come from the public page's hidden panel, numbers and all.
byu_text = "<p>Whosoever will lose his life for my sake shall find it”<sup>2</sup> and then explained.</p>"
panel = '<p id=note-1>1. Aims.</p><p id=note-2 class=p1>2. <a href="https://www.churchofjesuschrist.org/study/scriptures/nt/matt/10.39?lang=eng">Matthew 10:39</a>; quoted in Marion G. Romney.</p>'
real_get = fetch.get
fetch.get = lambda url: f"<div class=individual-speech__notes-body id=is-notes-body hidden>{panel}</div><footer>x</footer>"
spoken = fetch.byu_talk("https://speeches.byu.edu/talks/x/y/", byu_text)
assert spoken.paras == [(None, "Whosoever will lose his life for my sake shall find it” and then explained.")], spoken.paras
assert spoken.notes == [(1, 2, "Matthew 10:39; quoted in Marion G. Romney.")], spoken.notes
assert spoken.links == [(1, 2, "https://www.churchofjesuschrist.org/study/scriptures/nt/matt/10.39?lang=eng")], spoken.links
# A note BYU left without its id is still a footnote (numbered from its text), never a paragraph of the speech.
idless = fetch.read_talk("<p>Walk in all the commandments of God blameless.<sup>32</sup></p>",
                         '<div id=is-notes-body hidden><p class=p2>32<a href="https://www.churchofjesuschrist.org/study/scriptures/dc-testament/dc/88.133?lang=eng">. Doctrine and Covenants 88:133</a>.</p></div>')
assert idless.paras == [(None, "Walk in all the commandments of God blameless.")] and idless.notes == [(1, 32, "Doctrine and Covenants 88:133.")] and len(idless.links) == 1, idless
fetch.get = lambda url: "<html>a new layout</html>"
assert fetch.byu_talk("https://speeches.byu.edu/talks/x/y/", byu_text).notes == []  # no panel: saved without footnotes

# Conference speakers (issue #23): off the roster, credited at a General Conference from April 2021 on, named as there.
cs = connect(":memory:")
for row in [
    ("A", "t", "timothy-l-farnes", "Timothy Farnes", "General Conference", "2021-10", "https://x/1", "p1"),
    ("B", "t", "timothy-l-farnes", "Timothy L. Farnes", "General Conference", "2026-10", "https://x/2", "p1"),  # the latest name wins
    ("C", "t", "older-seventy", "Older Seventy", "General Conference", "2020-10", "https://x/3", "p1"),  # before April 2021
    ("D", "t", "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "2025-04", "https://x/4", "p1"),  # roster
    ("E", "t", "byu-only", "BYU Only", "BYU Speeches", "2024-01", "https://x/5", "p1"),  # never at conference
    ("F", "t", "joint-seventy", "Joint Seventy and Dallin H. Oaks", "General Conference", "2024-04", "https://x/6", "p1"),  # joint only
]:
    cs.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", row)
assert fetch.conference_speakers(cs) == {"timothy-l-farnes": "Timothy L. Farnes"}, fetch.conference_speakers(cs)

# A speaker whose BYU page has another slug is looked up there, and their speeches keep that slug's links.
asked = []
def byu_site(url):
    asked.append(url)
    return '<a href="https://speeches.byu.edu/talks/brad-wilcox/his-grace-is-sufficient/">His Grace</a>'
fetch.get = byu_site
real_speech = fetch.speech
fetch.speech = lambda url: {"title": {"rendered": "His Grace Is Sufficient"}, "date": "2011-07-12T00:00:00", "content": {"rendered": "<p>Grace.</p>"}}
hits = list(fetch.byu("bradley-r-wilcox", set()))
# Popular BYU speeches (issue #27): a fixed list, each saved once under the speaker's BYU slug and the name BYU shows.
real_popular = fetch.POPULAR_BYU
fetch.POPULAR_BYU = {"j-b-haws/wrestling-with-comparisons": ("J.B. Haws", "faculty"), "neal-a-maxwell/patience": ("Neal A. Maxwell", "leader")}
saved_already = {"https://speeches.byu.edu/talks/neal-a-maxwell/patience/"}
popular = list(fetch.popular_byu(saved_already))
fetch.POPULAR_BYU = real_popular
assert [(slug, name, hit[3]) for slug, name, hit in popular] == [("j-b-haws", "J.B. Haws", "https://speeches.byu.edu/talks/j-b-haws/wrestling-with-comparisons/")], popular
fetch.get, fetch.speech = real_get, real_speech
assert asked == ["https://speeches.byu.edu/speakers/brad-wilcox/"], asked
assert [h[3] for h in hits] == ["https://speeches.byu.edu/talks/brad-wilcox/his-grace-is-sufficient/"], hits
def busy(url):
    raise urllib.error.HTTPError(url, 503, "test", None, None)
fetch.get = busy  # a failed request: the text is saved now, the footnotes on the next update
unfinished = fetch.byu_talk("https://speeches.byu.edu/talks/x/y/", byu_text)
assert unfinished.paras == spoken.paras and unfinished.notes == [] and not unfinished.complete, unfinished
assert fetch.byu_talk("https://speeches.byu.edu/talks/x/y/", byu_text.replace("<sup>2</sup>", "")).complete
assert fetch.byu_talk("https://speeches.byu.edu/talks/x/old/", "<p>No markers here.</p>").paras  # no markers: no request
fetch.get = real_get

# Links: verses are in the id (Church) or after a dot (BYU); no verses is a whole chapter; other targets aren't verses.
G = "https://www.churchofjesuschrist.org/study/scriptures"
assert fetch.cited("/study/scriptures/pgp/abr/3?lang=eng&id=p26#p26") == (f"{G}/pgp/abr/3?lang=eng", [26])
assert fetch.cited("/study/scriptures/nt/john/7?lang=eng&id=p16%2Cp28#p16")[1] == [16, 28]
assert fetch.cited("/study/scriptures/dc-testament/dc/18?lang=eng&id=p10-p13%2Cp15#p10")[1] == [10, 11, 12, 13, 15]
assert fetch.cited("/study/scriptures/ot/job/42?lang=eng&id=p10%2C12-p13#p10")[1] == [10, 12, 13]  # the p can be missing
assert fetch.cited("/study/scriptures/nt/john/1?lang=eng") == (f"{G}/nt/john/1?lang=eng", [])
assert fetch.cited("https://www.churchofjesuschrist.org/scriptures/dc-testament/dc/84.43-45")[1] == [43, 44, 45]
assert fetch.cited("https://www.churchofjesuschrist.org/study/scriptures/dc-testament/dc/84.54,57?lang=eng") == (f"{G}/dc-testament/dc/84?lang=eng", [54, 57])
assert fetch.cited("/study/scriptures/bd/baptism?lang=eng") is None and fetch.cited("/study/scriptures/jst/jst-matt/7?lang=eng&id=p1-p2") is None

# Citations are checked against the verses: a verse or chapter that isn't there is dropped.
cc = connect(":memory:")
chapter_links = {}
for book, vol, ch, verses in [("Moroni", "bofm/moro", 10, (3, 4, 5)), ("Doctrine and Covenants", "dc-testament/dc", 76, (58, 59)),
                              ("Doctrine and Covenants", "dc-testament/dc", 107, (19,)), ("Doctrine and Covenants", "dc-testament/dc", 6, (34,)),
                              ("Doctrine and Covenants", "dc-testament/dc", 78, (17, 18)), ("Isaiah", "ot/isa", 53, (5,)), ("Helaman", "bofm/hel", 5, (12,))]:
    chapter_links[book, ch] = f"{G}/{vol}/{ch}?lang=eng"
    cc.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", [(f"{book} {ch}:{v}", "x", "", book, ch, v, chapter_links[book, ch], f"p{v}") for v in verses])
moro, dc = chapter_links["Moroni", 10], lambda ch: chapter_links["Doctrine and Covenants", ch]
assert fetch.citations(cc, "General Conference", talk) == [(2, dc(76), 58, None), (2, dc(76), 59, None), (1, moro, 4, 1), (1, moro, 5, 1)]
odd = fetch.Reading([], links=[(1, None, "/study/scriptures/bofm/moro/10?lang=eng"), (1, None, "/study/scriptures/dc-testament/dc/77?lang=eng"),
                              (1, None, "/study/scriptures/bofm/moro/10?lang=eng&id=p9#p9"), (1, None, "/study/scriptures/bofm/moro/10?lang=eng")])
assert fetch.citations(cc, "Liahona", odd) == [(1, moro, None, None)]  # a whole chapter, once; D&C 77 and Moroni 10:9 aren't stored
# BYU speeches with no links: references typed in parentheses or brackets, the book carried to a part without one.
typed = fetch.Reading([(None, "We are told (see D&C 76:58; 107:19) and [D&C 6:34, 78:17–18]."),
                       (None, "Behold (Isaiah 53:5, 24–25) and (Hel. 5:12), but not (JD 1:156; 2:3) or (HC 4:540).")])
assert fetch.citations(cc, "BYU Speeches", typed) == [
    (1, dc(76), 58, None), (1, dc(107), 19, None), (1, dc(6), 34, None), (1, dc(78), 17, None), (1, dc(78), 18, None),
    (2, chapter_links["Isaiah", 53], 5, None), (2, chapter_links["Helaman", 5], 12, None)], fetch.citations(cc, "BYU Speeches", typed)
assert fetch.citations(cc, "Ensign", typed) == []  # Church pages link their references
# Saving keeps footnotes, citations and the compressed page; a joint talk's second speaker doesn't double them.
for slug in ("dallin-h-oaks", "henry-b-eyring"):
    fetch.save(cc, slug, "General Conference", "Ask", "2025-04", "https://x/ask?lang=eng", talk, "Dallin H. Oaks and Henry B. Eyring")
assert cc.execute("SELECT url, para, number, text FROM footnotes").fetchall() == [("https://x/ask?lang=eng", *n) for n in talk.notes]
assert cc.execute("SELECT para, chapter, verse, footnote FROM citations").fetchall() == fetch.citations(cc, "General Conference", talk)
assert zlib.decompress(cc.execute("SELECT html FROM pages WHERE url = 'https://x/ask?lang=eng'").fetchone()[0]).decode() == church

# Meaning search, with a stand-in model so tests never download the real one: words of one concept point the same
# way, weighted so a paragraph about it is close to a query about it whatever its other words; any other word gets a
# direction of its own, so nonsense is close to nothing.
CONCEPTS = {"sorrow": 0, "grief": 0, "mourn": 0, "peace": 1, "comfort": 1}
embedded: list[list[str]] = []
def fake_embed(texts, query=False):
    embedded.append(list(texts))
    out = np.zeros((len(texts), fetch.DIMENSIONS), dtype=np.float32)
    for row, text in zip(out, texts):
        for w in re.findall(r"\w+", text.lower()):
            if w in CONCEPTS:
                row[CONCEPTS[w]] += 10
            else:
                row[2 + zlib.crc32(w.encode()) % (fetch.DIMENSIONS - 2)] += 1
        row /= np.linalg.norm(row) or 1
    return out
mc = connect(":memory:")
mourn = "When we mourn the passing of those we love, the Savior carries our sorrow with us each day."
grief = "Hope in Christ lifts us when grief comes; He walks beside us through every valley we enter."
tithe = "Tithing is a law of the Lord that opens the windows of heaven to the faithful who pay it."
for title, text, slug, n in [("Mourn", mourn, "dallin-h-oaks", 1), ("Mourn", mourn, "henry-b-eyring", 1), ("Hope", grief, "henry-b-eyring", 2), ("Tithe", tithe, "dallin-h-oaks", 3)]:
    mc.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (title, text, slug, SPEAKERS[slug], "General Conference", "2020-04", f"https://m/{n}?lang=eng", "p1"))
for ref, text, v in [("Matthew 5:4", "Blessed are they that mourn: for they shall be comforted.", 4), ("Matthew 5:9", "Blessed are the peacemakers.", 9)]:
    mc.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", (ref, text, "New Testament", "Matthew", 5, v, "https://s/matt/5?lang=eng", f"p{v}"))
real_embed, fetch.embed = fetch.embed, fake_embed
try:
    assert "Hope" not in search_passages(mc, "sorrow", None)  # no meanings yet: keywords alone, as before
    assert search_verses(mc, "sorrow", None).startswith("No verse matched")
    fetch.fill_meanings(mc)
    assert embedded == [sorted([mourn, grief, tithe], key=len), sorted([v for (v,) in mc.execute("SELECT text FROM verses")], key=len)]  # each text once, shortest first
    assert mc.execute("SELECT COUNT(*) FROM meanings").fetchone()[0] == 6
    found = search_passages(mc, "sorrow", None)
    assert found.index('"Mourn"') < found.index('"Hope"') and "Tithe" not in found, found  # on both rankings first, then meaning alone
    assert found.count(mourn) == 1  # a joint talk's copies still show once
    assert "Hope" not in search_passages(mc, "sorrow", ["dallin-h-oaks"])  # meaning matches obey the filters
    assert "Hope" not in search_passages(mc, '"sorrow"', None)  # a quoted phrase stays exact
    assert "Nothing matched" in search_passages(mc, "zzz", None)  # nonsense is close to nothing
    assert "## Matthew 5:4\n" in search_verses(mc, "sorrow", None) and "5:9" not in search_verses(mc, "sorrow", None)
    embedded.clear()
    fetch.fill_meanings(mc)
    assert embedded == []  # nothing new to embed
    mc.execute("DELETE FROM passages WHERE title = 'Tithe'")
    fetch.fill_meanings(mc)
    assert mc.execute("SELECT COUNT(*) FROM meanings WHERE tbl = 'passages'").fetchone()[0] == 3  # a gone row's meaning goes too
    def no_model(texts, query=False):
        raise OSError("model not downloaded")
    fetch.embed = no_model
    assert "Hope" not in search_passages(mc, "sorrow", None) and "Mourn" in search_passages(mc, "sorrow", None)  # keywords alone
    mc.execute("INSERT INTO passages VALUES ('New', 'A new talk.', 'dallin-h-oaks', 'Dallin H. Oaks', 'Liahona', '2026-01', 'https://m/9', 'p1')")
    fetch.meanings_step(mc)  # a failed fill is reported, not raised, so the rest of the update still counts
    # #128: meanings record their model. Another model's are never compared with this one's (a same-size model would
    # mix silently, a bigger one crash): word search alone until the next update remakes every one.
    fetch.embed = fake_embed
    fetch.fill_meanings(mc)
    assert "Hope" in search_passages(mc, "sorrow", None)  # loaded into the server's cache
    real_model, fetch.MEANING_MODEL = fetch.MEANING_MODEL, "other/model, 768 numbers"
    assert "Hope" not in search_passages(mc, "sorrow", None) and "Mourn" in search_passages(mc, "sorrow", None)  # not from the cache
    assert search_verses(mc, "sorrow", None).startswith("No verse matched")
    assert "Meanings aren't ready" in server.related_passages(rel, "t/A", 1)  # nor related
    assert server.related_verses(mc, "https://s/matt/5?lang=eng", 4) is None  # nor verse parallels
    old = mc.execute("SELECT COUNT(*) FROM meanings").fetchone()[0]
    fetch.embed = no_model
    fetch.meanings_step(mc)  # the new model can't load: nothing is dropped, so going back needs no rebuild
    assert mc.execute("SELECT COUNT(*) FROM meanings").fetchone()[0] == old and fetch.meaning_model(mc) == real_model
    def stops(texts, query=False):
        if len(texts) > 1:
            raise OSError("stopped mid-rebuild")
        return fake_embed(texts)
    fetch.embed = stops
    fetch.meanings_step(mc)  # the new model loads, every old meaning is dropped, then the rebuild stops
    assert mc.execute("SELECT COUNT(*) FROM meanings").fetchone()[0] == 0 and "Hope" not in search_passages(mc, "sorrow", None)
    fetch.embed = fake_embed
    embedded.clear()
    fetch.fill_meanings(mc)  # resumed by the next update: every paragraph and verse, under the new model
    assert mc.execute("SELECT COUNT(*) FROM meanings").fetchone()[0] == 6 and "Hope" in search_passages(mc, "sorrow", None)
    fetch.MEANING_MODEL = real_model
    assert "Hope" not in search_passages(mc, "sorrow", None)  # an older server, or a copy restored from another model's
    # A database from before the record has only today's model's meanings: kept, used and recorded, not remade.
    mc.execute("DELETE FROM meaning_model")
    assert "Hope" in search_passages(mc, "sorrow", None)
    embedded.clear()
    fetch.fill_meanings(mc)
    assert embedded == [] and mc.execute("SELECT name FROM meaning_model").fetchall() == [(fetch.MEANING_MODEL,)]
finally:
    fetch.embed = real_embed

# The one-time re-read: fresh paragraphs for every speaker on a talk, whats_new untouched, a removed page's text kept,
# and a failed request left for next time; the version is set only when every talk is done.
up = connect(":memory:")
up.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", cc.execute("SELECT * FROM verses"))
uchtdorf = "https://www.churchofjesuschrist.org/study/general-conference/2022/04/57x?lang=eng"
gone = "https://www.churchofjesuschrist.org/study/ensign/1990/01/gone?lang=eng"
speech_url = "https://speeches.byu.edu/talks/x/y/"
for row in [("Ask", "Old reading of the talk.", "dallin-h-oaks", "Both", "General Conference", "2022-04", uchtdorf, "p1"),
            ("Ask", "Old reading of the talk.", "henry-b-eyring", "Both", "General Conference", "2022-04", uchtdorf, "p1"),
            ("Gone", "Text we still have.", "dallin-h-oaks", "Dallin H. Oaks", "Ensign", "1990-01", gone, "p1"),
            ("Y", "Old BYU text.", "dallin-h-oaks", "Dallin H. Oaks", "BYU Speeches", "2015-01-01", speech_url, None)]:
    up.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", row)
up.execute("INSERT INTO added (url, speaker, name, source, date, title) VALUES (?, 'dallin-h-oaks', 'Both', 'General Conference', '2022-04', 'Ask')", (uchtdorf,))
def site_get(url):
    if "wp-json" in url:
        return json.dumps([{"link": speech_url, "date": "2015-01-01", "title": {"rendered": "Y"}, "content": {"rendered": byu_text}}])
    if url == uchtdorf:
        return f'<html><main><article data-uri="/general-conference/2022/04/57x">{church}</article></main></html>'
    if url.startswith(fetch.CHURCH):
        raise urllib.error.HTTPError(url, 404, "test", None, None)
    return notes_page(url)
fetch.get, notes_page = site_get, busy
real_embed, fetch.embed = fetch.embed, fake_embed
fetch.fill_meanings(up)  # so the re-read below must drop replaced rows' meanings, even when SQLite reuses a row id
assert fetch.reread(up) is False  # the BYU notes request failed: its text is saved, the talk left for next time
for rowid, text in up.execute("SELECT rowid, text FROM passages"):  # a meaning is the current text's, or none yet
    kept = up.execute("SELECT vector FROM meanings WHERE tbl = 'passages' AND id = ?", (rowid,)).fetchone()
    assert kept is None or kept[0] == fetch.compact(fake_embed([text]))[0].tobytes(), text
assert up.execute("PRAGMA user_version").fetchone()[0] == 0
assert up.execute("SELECT speaker, text, anchor FROM passages WHERE url = ? ORDER BY rowid", (uchtdorf,)).fetchall() == [
    (s, t, a) for s in ("dallin-h-oaks", "henry-b-eyring") for a, t in talk.paras]
assert up.execute("SELECT para, number FROM footnotes WHERE url = ?", (uchtdorf,)).fetchall() == [(1, 1), (2, 2)]
assert up.execute("SELECT text FROM passages WHERE url = ?", (gone,)).fetchall() == [("Text we still have.",)]
assert up.execute("SELECT text FROM passages WHERE url = ?", (speech_url,)).fetchall() == [(spoken.paras[0][1],)]
assert up.execute("SELECT COUNT(*) FROM added").fetchone()[0] == 1  # re-saved talks aren't new
assert "Citation data is still being built: 2 of 3 talks done." in recent_additions(up, None)
notes_page = lambda url: f"<div id=is-notes-body hidden>{panel}</div>"
assert fetch.reread(up) is True and up.execute("PRAGMA user_version").fetchone()[0] == fetch.VERSION
assert up.execute("SELECT number, text FROM footnotes WHERE url = ?", (speech_url,)).fetchall() == [(2, "Matthew 10:39; quoted in Marion G. Romney.")]
assert "Citation data" not in recent_additions(up, None)
fetch.get, fetch.embed = real_get, real_embed

# A database upgraded before the footnote columns were renamed from "note" gets them renamed, rows and all.
old_db = os.path.join(tempfile.mkdtemp(), "old.db")
with closing(sqlite3.connect(old_db)) as db:
    db.execute("CREATE TABLE footnotes (url TEXT, para INTEGER, note INTEGER, text TEXT)")
    db.execute("CREATE TABLE citations (url TEXT, para INTEGER, chapter TEXT, verse INTEGER, note INTEGER)")
    db.execute("INSERT INTO footnotes VALUES ('u', 1, 3, 'See Moroni 10:4.')")
    db.commit()
renamed = connect(old_db)
assert renamed.execute("SELECT number, text FROM footnotes").fetchall() == [(3, "See Moroni 10:4.")]
assert [c[1] for c in renamed.execute("PRAGMA table_info(citations)")] == ["url", "para", "chapter", "verse", "footnote"]
renamed.close()
assert [c[1] for c in connect(old_db).execute("PRAGMA table_info(footnotes)")] == ["url", "para", "number", "text"]  # once only

# Citation counts in get_verses: asked-for verses only, zeros left out, a whole chapter's own count, a pointer to cites.
intent = "https://www.churchofjesuschrist.org/study/general-conference/2023/10/intent?lang=eng"
up.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("Real Intent", "Ask God with real intent and the Holy Ghost will manifest the truth of it unto you.",
                                                          "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "2023-10", intent, "p1"))
up.execute("INSERT INTO citations VALUES (?, 1, ?, 4, 3)", (intent, moro))
long_note = "See Moroni 10:4. " + "word " * 68  # 70 words
up.execute("INSERT INTO footnotes VALUES (?, 1, 3, ?)", (intent, long_note.strip()))
up.execute("INSERT INTO reread VALUES (?)", (intent,))
pointer = 'To read the citing passages, call search with cites="Moroni 10:4-5" (query can be empty).'
# A thinly cited range (#116): no counts by decade or phrases under 5 talks; each passage says how it cites, by verse.
thin = lookup_verses(up, "Moroni 10:4-5")
assert "\n### Who taught from it\n2 passages in 2 talks cite Moroni 10:4-5.\nTalks citing each verse: 4 — 2 · 5 — 1\n\n### 2 of the passages in full\n" in thin and "by decade" not in thin, thin
assert "How it uses them: cites v. 4 only in a footnote, without quoting them.\n\nAsk God with real intent" in thin, thin
assert "How it uses them: cites v. 4–5 only in a footnote" in thin and "For all" not in thin, thin  # nothing more to point to
assert "1 passage in 1 talk by Henry B. Eyring cites Moroni 10:4-5." in lookup_verses(up, "Moroni 10:4-5", speaker="henry-b-eyring")
assert lookup_verses(up, "Moroni 10:3").endswith("\n\n### Who taught from it\nNo talk in the collection cites this verse. 2 talks cite Moroni 10 "
    '(a verse in it or the whole chapter); its most-taught verse is Moroni 10:4, cited by 2 talks. Read them with search, cites="Moroni 10".'), lookup_verses(up, "Moroni 10:3")
assert "No talk by Gerrit W. Gong in the collection cites this verse, and none cites Moroni 10." in lookup_verses(up, "Moroni 10:4", speaker="gerrit-w-gong")
up.execute("INSERT INTO citations VALUES (?, 1, ?, NULL, NULL)", (gone, moro))  # a whole-chapter citation
assert lookup_verses(up, "Moroni 10").endswith(
    "\n\nTalks citing each verse: 4 — 2 · 5 — 1\nMoroni 10 is also cited as a whole chapter by 1 talk.\n"
    'To read the citing passages, call search with cites="Moroni 10" (query can be empty).'), lookup_verses(up, "Moroni 10")
assert "whole chapter" not in lookup_verses(up, "Moroni 10:4-5")  # verse lookups never show chapter citations

# The cites filter: the citing paragraph, a Cites line saying where, newest first with no words, a total first.
four = search_passages(up, "", None, cites="Moroni 10:4")
assert four.startswith("2 talks cite Moroni 10:4; showing 2 passages, highest authority first, then newest.\n\n## 1. Dallin H. Oaks, \"Real Intent\" ¶1\n"), four
assert "\nCites: Moroni 10:4 (footnote 3)\n\nAsk God with real intent" in four, four
assert "## 2. Both, \"Ask\" ¶1\n" in four and "\nCites: Moroni 10:4 (footnote 1)\n\nAsk in faith." in four and four.count("Ask in faith.") == 1, four  # a joint talk once
# Footnotes under each passage, numbered the talk's way; a long one is cut at 60 words and points to get_talk.
assert "\n\nFootnotes:\n1. See Moroni 10:4, 5." in four, four
assert "\n\nFootnotes:\n3. See Moroni 10:4. " + "word " * 56 + "word … (rest in get_talk, ¶1)" in four, four
assert "Cites: Moroni 10:4-5 (footnote 1)" in search_passages(up, "", None, cites="Moroni 10:4-5")  # a range, as a range
chapter_hits = search_passages(up, "", None, cites="Moroni 10")
assert chapter_hits.startswith("3 talks cite Moroni 10;") and "Cites: Moroni 10 (whole chapter)\n\nText we still have." in chapter_hits, chapter_hits
assert search_passages(up, "real intent", None, cites="Moroni 10").startswith("1 of the 3 talks citing Moroni 10 matches this search; showing 1 passage, highest authority first, then best matches.\n")  # words narrow it: never "1 talk cites"
assert search_passages(up, "", None, cites="Moroni 10:4", limit=1).startswith(
    "2 talks cite Moroni 10:4; showing 1 passage, highest authority first, then newest. Narrow with from_date/to_date, speakers or sources to see the rest.\n")
assert "Narrow with from_date/to_date or sources to see" in search_passages(up, "", ["dallin-h-oaks"], cites="Moroni 10:4", limit=1)
assert search_passages(up, "", None, cites="Moroni 10:4", from_date="2024") == "2 talks cite Moroni 10:4, but none match the other filters."
assert search_passages(up, "", ["gerrit-w-gong"], cites="Moroni 10:4") == "No talks by Gerrit W. Gong cite Moroni 10:4."
up.execute("INSERT INTO passages VALUES ('Steady', 'x', 'kevin-j-hathaway', 'Kevin J. Hathaway', 'General Conference', '2026-10', 'https://h/s', 'p1')")
assert search_passages(up, "", ["kevin-j-hathaway"], cites="Moroni 10:4") == "No talks by Kevin J. Hathaway cite Moroni 10:4."
up.execute("DELETE FROM passages WHERE speaker = 'kevin-j-hathaway'")
assert search_passages(up, "", None, cites="Moroni 10:3") == "No talks cite Moroni 10:3."
assert search_passages(up, "", None, cites="Hezekiah 1:1") == 'No book called "Hezekiah" in the standard works.'
assert search_passages(up, "", None, cites="Moroni 10:9") == "Moroni 10 has no verse 9."
assert search_passages(up, "", None) == "Give a few words to search for."
# While the re-read runs, counts give way to progress and cites says some talks may be missing.
up.execute("PRAGMA user_version = 0")
building = lookup_verses(up, "Moroni 10:4")  # says so, and still shows what it has
assert "### Who taught from it\nCitation data is still being built: 4 of 4 talks done, so some citing talks may be missing.\n2 passages in 2 talks" in building, building
assert server.lookup_references(up, "Moroni 10:4; Moroni 10:5").count("\nCitation data is still being built: 4 of 4 talks done. Ask for") == 2
assert search_passages(up, "", None, cites="Moroni 10:4").startswith("Citation data is still being built: 4 of 4 talks done, so some citing talks may be missing.\n2 talks cite")
up.execute(f"PRAGMA user_version = {fetch.VERSION}")
# get_talk: footnotes whole, indented under their paragraph.
assert talk_text(up, "general-conference/2022/04/57x").endswith(
    "\n\n¶1 Ask in faith.\n    1. See Moroni 10:4, 5.\n¶2 Read D&C 76:58–59 often.\n    2. James E. Faust, “Salt Lake Tabernacle Rededication,” Liahona, May 2007, 39."), talk_text(up, "general-conference/2022/04/57x")
assert talk_text(up, intent).endswith("\n    3. " + long_note.strip())

# #127: General Conference is the weekend of the first Sunday of April and October, dated by that month even when its
# Saturday is the 30th or 31st before; it counts from its Saturday, and Januaries look back to the October before.
assert server.conference_weekend(datetime.date(2026, 10, 4)) == ("2026-10", datetime.date(2026, 10, 4))
assert server.conference_weekend(datetime.date(2026, 10, 2)) == ("2026-04", datetime.date(2026, 4, 5)), "Friday before: the April one"
assert server.conference_weekend(datetime.date(2023, 9, 30)) == ("2023-10", datetime.date(2023, 10, 1)), "Saturday the 30th: October's"
assert server.conference_weekend(datetime.date(2029, 3, 31)) == ("2029-04", datetime.date(2029, 4, 1)), "Saturday the 31st: April's"
assert server.conference_weekend(datetime.date(2027, 1, 15)) == ("2026-10", datetime.date(2026, 10, 4))
# Is a conference in? Its talks with their text (MIN_WORDS words: a summary page doesn't count), as many as the fewest of
# the earlier conferences since everyone's talks were collected.
cdb = connect(os.path.join(tempfile.mkdtemp(), "c.db"))
def gc_talk(month, n, text=" ".join(["word"] * fetch.MIN_WORDS)):
    cdb.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("T", text, "x", "X", "General Conference", month, f"https://gc/{month}/{n}", "p1"))
for n in range(3):
    gc_talk("2025-04", n)
    gc_talk("2025-10", n)
gc_talk("2025-10", 3)
gc_talk("2020-10", 0)  # before EVERYONE_FROM only the roster's talks were collected: not a measure
wed = datetime.date(2026, 10, 7)
assert server.conference_pending(cdb, wed) == ("2026-10", datetime.date(2026, 10, 4), 0)
assert "General Conference was held October 3–4, 2026. Its talks aren't in this library yet; it checks for their text each day until October 18." in recent_additions(cdb, None, 30, wed)
gc_talk("2026-10", 0)
gc_talk("2026-10", 1, "A summary only, until the text comes.")
assert server.conference_pending(cdb, wed) == ("2026-10", datetime.date(2026, 10, 4), 1), "a summary isn't the text"
gc_talk("2026-10", 2)
assert "General Conference was held October 3–4, 2026. 2 of its talks are in this library so far; it checks each day until October 18 for any still to come." in recent_additions(cdb, None, 30, wed)
gc_talk("2026-10", 3)
assert server.conference_pending(cdb, wed) is None, "as many as the fewest earlier conference: in"
assert "General Conference was held" not in recent_additions(cdb, None, 30, wed), "its talks are in: no note"
assert server.conference_pending(cdb, datetime.date(2026, 10, 19)) is None
cdb.close()
# The update choice: weekly as before; from the Wednesday after a conference whose text isn't in, one full update if the
# last finished before that Wednesday, then one light conference-only retry a day, until its talks are in or 14 days pass.
due = server.conference_update
sun = datetime.date(2026, 10, 4)
assert due(datetime.date(2026, 10, 6), sun, datetime.date(2026, 10, 1), None) is None, "Tuesday: wait for Wednesday"
assert due(datetime.date(2026, 10, 7), sun, datetime.date(2026, 10, 1), None) == "full", "Wednesday, last update before it: update today"
assert due(datetime.date(2026, 10, 7), sun, None, None) == "full", "a new install updates anyway"
assert due(datetime.date(2026, 10, 7), sun, datetime.date(2026, 10, 7), None) == "conference", "updated today without the text: light retry"
assert due(datetime.date(2026, 10, 8), sun, datetime.date(2026, 10, 7), datetime.date(2026, 10, 7)) == "conference", "Thursday: try again"
assert due(datetime.date(2026, 10, 8), sun, datetime.date(2026, 10, 7), datetime.date(2026, 10, 8)) is None, "once a day"
assert due(datetime.date(2026, 10, 7), sun, datetime.date(2026, 10, 1), datetime.date(2026, 10, 7)) is None, "the Wednesday full update was today's try"
assert due(datetime.date(2026, 10, 8), sun, datetime.date(2026, 10, 1), datetime.date(2026, 10, 7)) == "conference", "that full update failed: retry lightly, not in full"
assert due(datetime.date(2026, 10, 18), sun, datetime.date(2026, 10, 7), datetime.date(2026, 10, 17)) == "conference", "day 14: last try"
assert due(datetime.date(2026, 10, 19), sun, datetime.date(2026, 10, 7), datetime.date(2026, 10, 18)) is None, "never in: retries end, weekly goes on"
assert due(datetime.date(2026, 11, 20), sun, datetime.date(2026, 9, 1), None) is None, "asleep for weeks: past the window, the weekly rule"

# An update starts when no full check has finished or the last is over a week old, and never while one is running.
started = []
real_popen = server.subprocess.Popen
server.subprocess.Popen = lambda *a, **k: started.append(a)
def set_version(n):
    with closing(sqlite3.connect(fetch.DB)) as db:
        db.execute(f"PRAGMA user_version = {n}")
try:
    connect(fetch.DB).close()
    set_version(fetch.VERSION)
    fetch.CHECKED.unlink(missing_ok=True)
    server.update_if_stale()
    assert len(started) == 1 and started[0][0][-1].endswith("fetch.py"), "no full check yet: update"
    fetch.CHECKED.touch()
    server.update_if_stale()
    assert len(started) == 1, "checked just now: wait"
    eight_days_ago = time.time() - 8 * 86400
    os.utime(fetch.CHECKED, (eight_days_ago, eight_days_ago))
    server.update_if_stale()
    assert len(started) == 2, "over a week old: update"
    running = hold_lock()
    server.update_if_stale()
    assert len(started) == 2, "an update is running: leave it alone"
    running.close()
    fetch.CHECKED.touch()
    set_version(0)
    server.update_if_stale()
    assert len(started) == 3, "talks still need their one-time re-read: update now, not in a week"
    set_version(fetch.VERSION)
    with closing(connect(fetch.DB)) as db, db:
        db.execute("INSERT INTO passages VALUES ('T', 'Text.', 'dallin-h-oaks', 'Dallin H. Oaks', 'Liahona', '2026-01', 'https://t', 'p1')")
    server.update_if_stale()
    assert len(started) == 4 and started[3][0][-1] == "--meanings", "checked, but meanings missing: fill them in alone"
    with closing(connect(fetch.DB)) as db:
        real_embed, fetch.embed = fetch.embed, fake_embed
        try:
            fetch.fill_meanings(db)
        finally:
            fetch.embed = real_embed
    server.update_if_stale()
    assert len(started) == 4, "meanings filled by this model: nothing to do"
    real_model, fetch.MEANING_MODEL = fetch.MEANING_MODEL, "other/model, 768 numbers"
    try:
        server.update_if_stale()
        assert len(started) == 5 and started[4][0][-1] == "--meanings", "meanings from another model: remake them"
    finally:
        fetch.MEANING_MODEL = real_model
    # #127: the Wednesday after April 2027's conference, its text not in: a full update, then a light retry once a day.
    wednesday = datetime.date(2027, 4, 7)
    server.CONFERENCE_TRIED.unlink(missing_ok=True)
    server.update_if_stale(wednesday)
    assert len(started) == 6 and started[5][0][-1].endswith("fetch.py"), "last full update before the Wednesday: full"
    at = time.mktime(wednesday.timetuple()) + 3600
    os.utime(fetch.CHECKED, (at, at))
    assert server.CONFERENCE_TRIED.exists(), "the full update counts as the day's try"
    os.utime(server.CONFERENCE_TRIED, (at, at))
    server.update_if_stale(wednesday)
    assert len(started) == 6, "once a day: a restarted server doesn't retry again"
    server.update_if_stale(datetime.date(2027, 4, 8))
    assert len(started) == 7 and started[6][0][-1] == "--conference", "the next day: the light retry"
    server.update_if_stale(datetime.date(2027, 4, 9))
    assert len(started) == 8 and started[7][0][-1] == "--conference", "and again"
    with closing(connect(fetch.DB)) as db, db:
        db.execute("INSERT INTO passages VALUES ('C', ?, 'dallin-h-oaks', 'Dallin H. Oaks', 'General Conference', '2027-04', 'https://c', 'p1')", (" ".join(["word"] * fetch.MIN_WORDS),))
    server.update_if_stale(datetime.date(2027, 4, 9))
    assert started[-1][0][-1] != "--conference", "its talks are in: no more retries"
    with closing(connect(fetch.DB)) as db, db:
        db.execute("DELETE FROM passages WHERE url = 'https://c'")
    server.CONFERENCE_TRIED.unlink()
    os.utime(fetch.CHECKED, (eight_days_ago, eight_days_ago))
    server.update_if_stale(datetime.date(2027, 4, 5))
    assert started[-1][0][-1].endswith("fetch.py") and not server.CONFERENCE_TRIED.exists(), "a weekly run on the Monday is no conference try"
    # The first line: the last full update, and a later conference check, known only to have started.
    stamp = lambda marker, day: os.utime(marker, (time.mktime(day.timetuple()) + 3600,) * 2)
    stamp(fetch.CHECKED, datetime.date(2027, 4, 7))
    tail = " Updates run weekly, and daily after General Conference until its talks are in."
    assert server.last_update(False) == "Last update: 2027-04-07 (full)." + tail, server.last_update(False)
    assert server.last_update(True) == "Last update: 2027-04-07 (full); one is running now." + tail
    server.CONFERENCE_TRIED.touch()
    stamp(server.CONFERENCE_TRIED, datetime.date(2027, 4, 8))
    assert server.last_update(False) == "Last update: 2027-04-07 (full); a check for General Conference talks started 2027-04-08." + tail
    fetch.CHECKED.unlink()
    assert server.last_update(False) == "Last update: none finished yet; a check for General Conference talks started 2027-04-08." + tail
    server.CONFERENCE_TRIED.unlink()
    fetch.CHECKED.touch()
finally:
    server.subprocess.Popen = real_popen

# Real saved pages, on a machine that has them (GitHub doesn't): re-reading each with today's reader gives the paragraphs
# stored for it, so ¶ numbers and the footnotes and citations keyed to them still line up, and its footnote markers resolve.
# Snapshots (issue #34): copies go to the private data repo through gh, faked here; restore never overwrites and
# takes only an undamaged copy, from the repo or from a file.
import gzip, pathlib
box = pathlib.Path(tempfile.mkdtemp())
small = box / "small.db"
sc = connect(str(small))
sc.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("T", "A copy to carry to another computer.", "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "2025-10", "https://x/a", "p1"))
sc.commit(); sc.close()
real_db, real_gh = fetch.DB, fetch.gh
tags = {"db-2026-09-01", "db-2026-10-01", "db-2026-11-01", "db-2026-12-01"}
calls = []
def fake_gh(*args):
    calls.append(args)
    if args[:2] == ("release", "list"):
        return json.dumps([{"tagName": t} for t in tags] + [{"tagName": "notes"}])
    if args[:2] == ("release", "create"):
        tags.add(args[2])
    if args[:2] == ("release", "delete"):
        tags.discard(args[2])
    if args[:2] == ("release", "download"):
        with open(small, "rb") as src, gzip.open(pathlib.Path(args[args.index("--dir") + 1], fetch.SNAPSHOT_FILE), "wb") as dst:
            dst.write(src.read())
    return ""
fetch.gh = fake_gh
fetch.DB = small
fetch.snapshot()
today = time.strftime("db-%Y-%m-%d")
assert sorted(tags) == sorted(["db-2026-11-01", "db-2026-12-01", today]), tags  # the 3 newest kept
created = next(c for c in calls if c[:2] == ("release", "create"))
assert created[2] == today and created[3].endswith(fetch.SNAPSHOT_FILE) and "--repo" in created, created
fetch.snapshot()  # #70: a second copy the same day replaces the file, and the talk count in its notes
assert any(c[:3] == ("release", "upload", today) for c in calls) and any(c[:3] == ("release", "edit", today) and "1 talks. Personal, noncommercial use only." in c for c in calls), calls
# Restore: newest release into an empty place; never over an existing file; a damaged copy changes nothing.
fetch.DB = box / "new" / "prophets.db"
fetch.DB.parent.mkdir()
fetch.restore()
assert next(c for c in calls if c[:2] == ("release", "download"))[2] == today
with closing(sqlite3.connect(fetch.DB)) as rc:
    assert rc.execute("SELECT COUNT(*) FROM passages").fetchone()[0] == 1
before = fetch.DB.read_bytes()
try:
    fetch.restore(str(small))
    raise AssertionError("restore must not overwrite a database")
except SystemExit:
    pass
assert fetch.DB.read_bytes() == before
for bad in (b"not a database at all " * 50, b"\x1f\x8b" + b"broken gzip" * 50):
    fetch.DB = box / f"bad{len(bad)}" / "prophets.db"
    fetch.DB.parent.mkdir()
    (box / "bad.bin").write_bytes(bad)
    try:
        fetch.restore(str(box / "bad.bin"))
        raise AssertionError("a damaged copy must be refused")
    except SystemExit:
        pass
    assert list(fetch.DB.parent.iterdir()) == [], list(fetch.DB.parent.iterdir())  # nothing left behind
fetch.DB = box / "fromfile" / "prophets.db"  # a plain .db handed over directly works too
fetch.DB.parent.mkdir()
fetch.restore(str(small))
assert fetch.DB.exists()
fetch.DB, fetch.gh = real_db, real_gh

# Audit fixes (issue #41).
# 1: an empty database is never uploaded, and an empty copy never restored, so the good copies can't be pushed out.
empty = box / "empty.db"
connect(str(empty)).close()
fetch.gh, fetch.DB = fake_gh, empty
try:
    fetch.snapshot()
    raise AssertionError("an empty database must not be uploaded")
except SystemExit as e:
    assert "no talks" in str(e), e
fetch.DB = box / "emptycopy" / "prophets.db"
fetch.DB.parent.mkdir()
try:
    fetch.restore(str(empty))
    raise AssertionError("an empty copy must not be restored")
except SystemExit:
    pass
assert list(fetch.DB.parent.iterdir()) == []
# 13: a database the server made during the download is left alone.
fetch.DB = box / "race" / "prophets.db"
fetch.DB.parent.mkdir()
def racing_gh(*args):
    if args[:2] == ("release", "download"):
        fetch.DB.write_bytes(b"made by the server meanwhile")
    return fake_gh(*args)
fetch.gh = racing_gh
try:
    fetch.restore()
    raise AssertionError("restore must not replace a database that appeared")
except SystemExit as e:
    assert "appeared" in str(e), e
assert fetch.DB.read_bytes() == b"made by the server meanwhile" and sorted(p.name for p in fetch.DB.parent.iterdir()) == ["prophets.db"]
fetch.DB, fetch.gh = real_db, real_gh

# 3: a chapter that can't be read now is skipped, never yielded to be marked seen.
moroni = "/scriptures/bofm/moro/10"
fetch.get = fake_site({
    **{f"/scriptures/{v}": "<html></html>" for v in fetch.VOLUMES},
    "/scriptures/bofm": '<a href="/study/scriptures/bofm/moro/9?lang=eng">9</a><a href="/study/scriptures/bofm/moro/10?lang=eng">10</a>',
    moroni: f'<html><title>Moroni 10</title><main><article data-uri="{moroni}"><p id="p4">4 Ask God.</p></article></main></html>',
})  # moro/9 answers 404
assert [uri for uri, *_ in fetch.scriptures(set())] == [moroni]
# 4: no speaker page means no talks; a moved speech address is a failure, never "no page yet".
def byu_site(pages):
    def get(url):
        if url in pages:
            return pages[url]
        raise urllib.error.HTTPError(url, 404, "test", None, None)
    return get
fetch.get = byu_site({})
assert list(fetch.byu("someone-new", set())) == []
fetch.get = byu_site({"https://speeches.byu.edu/speakers/someone/": '<a href="https://speeches.byu.edu/talks/someone/a-talk/">A</a>'})
try:
    list(fetch.byu("someone", set()))
    raise AssertionError("a 404 from the speech API must stop the run")
except urllib.error.HTTPError:
    pass
# 5: re-reading an essay or a Saints chapter leaves out its citation lines, as the first reading did.
mother = "/manual/gospel-topics-essays/mother-in-heaven"
fetch.get = fake_site({mother: f'<html><main><article data-uri="{mother}"><p class="reference" id="reference1">“Mother in Heaven,” <cite>Gospel Topics Essays</cite></p>'
                               '<p class="short-reference" id="short_reference1">“Mother in Heaven,” <cite>Gospel Topics Essays</cite></p>'
                               '<p id="p_a">All human beings are beloved spirit children of heavenly parents.</p></article></main></html>'})
assert fetch.fresh(f"{fetch.CHURCH}/study{mother}?lang=eng").paras == [("p_a", "All human beings are beloved spirit children of heavenly parents.")]
fetch.get = real_get

# 7: a pasted page searches at most MAX_TERMS distinct words.
assert server.match_query("grace " * 500) == '"grace"'
assert server.match_query(" ".join(f"word{n}" for n in range(500))).count(" OR ") == server.MAX_TERMS - 1
assert len(search_passages(connect(":memory:"), "zzz " + "q" * 5000, None)) < 200  # the "Nothing matched" note doesn't echo it whole
# 9 and 10: volume names in any capitals, an unknown one named as such; huge or backwards references get a message.
sv = connect(":memory:")
sv.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", ("Moroni 10:4", "Ask God, the Eternal Father, in the name of Christ.", "Book of Mormon", "Moroni", 10, 4, "https://x/moro/10?lang=eng", "p4"))
sv.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", ("Moroni 10:5", "By the power of the Holy Ghost ye may know.", "Book of Mormon", "Moroni", 10, 5, "https://x/moro/10?lang=eng", "p5"))
assert "Moroni 10:4" in server.search_verses(sv, "ask God", "book of mormon")
assert server.search_verses(sv, "ask God", "bible").startswith("Unknown volume. Volumes: Old Testament (ot),")
assert server.lookup_verses(sv, "Moroni 10:5-4") == 'Put the lower verse first: "Moroni 10:4-5".'
assert server.lookup_verses(sv, "Moroni 10:99999999999999999999").startswith("Give a reference like")  # no overflow
# 16: a mistyped slug isn't "nothing added".
assert server.recent_additions(sv, "nobody").startswith('No single speaker matches "nobody".') and server.recent_additions(sv, "oaks") == server.recent_additions(sv, "dallin-h-oaks")
# 12: an error in one daily check doesn't end the checking.
class Stop(Exception):
    pass
real_check, real_sleep = server.update_if_stale, server.time.sleep
server.update_if_stale = lambda: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked"))
server.time.sleep = lambda s: (_ for _ in ()).throw(Stop())
try:
    server.keep_updated()
except Stop:
    pass  # it got past the failed check to the next day's wait
server.update_if_stale, server.time.sleep = real_check, real_sleep
# 8: --http answers only requests carrying one of the keys.
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient
guarded = TestClient(server.require_keys(Starlette(routes=[Route("/", lambda r: PlainTextResponse("tools"))]), ["key-one", "key-two"]))
assert guarded.get("/").status_code == 401
assert guarded.get("/", headers={"Authorization": "Bearer nope"}).status_code == 401
assert guarded.get("/", headers={"Authorization": "Bearer key-two"}).text == "tools"
# A POST is logged by tool name, and the app still gets the whole body after the wrapper has read it.
async def echo_body(request):
    return PlainTextResponse((await request.body()).decode())
echoed = TestClient(server.require_keys(Starlette(routes=[Route("/", echo_body, methods=["POST"])]), ["k"]))
call = '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"search","arguments":{"query":"temple"}}}'
assert echoed.post("/", content=call, headers={"Authorization": "Bearer k"}).text == call
assert server.called(call.encode()) == 'search {"query": "temple"}'
assert server.called(b'[{"method":"initialize"},{"method":"notifications/initialized"}]') == "initialize; notifications/initialized"
assert server.called(b"not json") == "unreadable request (8 bytes)"
forged = server.called('{"method":"tools/call","params":{"name":"x\\n2026-01-01 INFO: fake\\u2028\\u0085"}}'.encode())
assert forged.isprintable() and forged.startswith("x\\n2026"), forged  # line breaks show as \n, never start a new line
deep = b'{"a":' * 100_000 + b"1" + b"}" * 100_000  # too deep to read: logged as unloggable, still handed on whole
assert echoed.post("/", content=deep, headers={"Authorization": "Bearer k"}).content == deep

# Tool calls sent at the same instant each get their own answer: one connection shared by the threads mixed them up.
at_once = os.path.join(tempfile.mkdtemp(), "at-once.db")
topics = ["faith", "hope", "charity", "mercy", "grace", "prayer", "temple", "sabbath"]
with closing(connect(at_once)) as db, db:
    for t in topics:
        db.executemany("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", [
            (f"{t} {n}", f"{t} " * 40, "dallin-h-oaks", "Dallin H. Oaks", "General Conference", "2020-04", f"{fetch.CHURCH}/study/general-conference/2020/04/{t}-{n}?lang=eng", "p1") for n in range(60)])
    db.executemany("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", [
        (f"Alma {n}:1", f"{t} " * 10, "Book of Mormon", "Alma", n, 1, f"https://x/alma/{n}", "p1") for n, t in enumerate(topics, 1)])
calls = [call for n, t in enumerate(topics, 1) for call in [
    ("search", {"query": t}), ("get_talk", {"talk": f"general-conference/2020/04/{t}-0"}), ("related", {"talk": f"general-conference/2020/04/{t}-0", "paragraph": 1}),
    ("search_scriptures", {"query": t}), ("get_verses", {"reference": f"Alma {n}:1"})]] + [("list_talks", {}), ("list_speakers", {}), ("whats_new", {})]
async def ask_together(mcp):
    assert {t.name for t in await mcp.list_tools()} == {name for name, _ in calls}, "every tool belongs in this test"
    async def ask(call):
        try:
            return str(await mcp.call_tool(*call))
        except Exception as e:
            return f"failed: {e.__cause__ or e!r}"
    alone = [await ask(c) for c in calls]
    assert not [a for a in alone if a.startswith("failed")], alone
    for n, t in enumerate(topics):
        found, read, _, verses, verse = alone[n * 5:n * 5 + 5]
        assert f"2020/04/{t}-" in found and f"{t} {t}" in read and f"{t} {t}" in verses and f"{t} {t}" in verse, t
    for _ in range(10):
        together = await asyncio.gather(*map(ask, calls))
        assert together == alone, [(c, b[:200]) for c, a, b in zip(calls, alone, together) if a != b]
with mock.patch.multiple(server, DB=at_once, connect=lambda: connect(at_once), keep_updated=lambda: None), \
        mock.patch.object(server.MCPServer, "run", lambda mcp: asyncio.run(ask_together(mcp))), mock.patch.object(sys, "argv", ["server.py"]):
    server.main()
# A thread's connection closes as the thread ends, not at some later cleanup: a long-running server would run out of files.
opened, real_connect = [], sqlite3.connect
with mock.patch.object(server, "DB", at_once), mock.patch.object(sqlite3, "connect", lambda *a, **k: opened.append(real_connect(*a, **k)) or opened[-1]):
    each = server.PerThread()
    worker = threading.Thread(target=lambda: each.execute("SELECT 1").fetchone())
    worker.start()
    worker.join()
assert len(opened) == 2 and each.execute("SELECT 1").fetchone() == (1,)  # this thread's stays open
try:
    opened[1].execute("SELECT 1")
    raise AssertionError("the ended thread's connection is still open")
except sqlite3.ProgrammingError as e:
    assert "closed" in str(e), e

# Apostles back to 2000 (#55). Speaker pages link with ?lang=eng now; a conference talk before a speaker's call (#132) isn't fetched.
asked = []
def speaker_site(url):
    asked.append(url)
    if "/speakers/james-e-faust" in url:
        return ('<a href="/study/general-conference/1975/10/old-talk?lang=eng">old</a>'
                '<a href="/study/general-conference/2005/04/new-talk?lang=eng">new</a>')
    uri = url.split("/study", 1)[1].split("?")[0]
    if uri == "/general-conference/2005/04/new-talk":
        return f'<html><title>New Talk</title><main><article data-uri="{uri}"><p id="p1">A talk given in April 2005 about faith and courage.</p></article></main></html>'
    raise urllib.error.HTTPError(url, 404, "test", None, None)
fetch.get = speaker_site
assert [h[:2] + h[5:6] for h in fetch.conference("james-e-faust", set())] == [(["james-e-faust"], "James E. Faust", f"{fetch.CHURCH}/study/general-conference/2005/04/new-talk?lang=eng")]
assert not any("1975/10" in u for u in asked), asked  # never fetched
# #132: a joint page on a speaker's own page is credited from its bylines, like the conference tables do; a video
# presentation and the 1980 proclamation's heading as a Kimball talk are not his talks.
def joint_site(url):
    if "/speakers/" in url:
        return '<a href="/study/general-conference/1997/04/footstep?lang=eng">v</a><a href="/study/general-conference/1990/04/joint?lang=eng">j</a><a href="/study/general-conference/1980/04/proclamation?lang=eng">p</a>'
    uri = url.split("/study", 1)[1].split("?")[0]
    title = {"/general-conference/1997/04/footstep": "Faith in Every Footstep: The Epic Pioneer Journey [Video Presentation]", "/general-conference/1990/04/joint": "Together", "/general-conference/1980/04/proclamation": "Proclamation"}[uri]
    return (f'<html><title>{title}</title><main><article data-uri="{uri}"><p class="author-name">By President Gordon B. Hinckley</p><p class="author-name">President Thomas S. Monson</p>'
            '<p id="p1">A message given together about faith and the pioneers.</p></article></main></html>')
fetch.get = joint_site
got = list(fetch.conference("gordon-b-hinckley", set()))
assert [h[:4] for h in got] == [(["first-presidency-and-twelve"], fetch.COUNCILS_NAME, "General Conference", "Proclamation"),
                                (["gordon-b-hinckley", "thomas-s-monson"], "Gordon B. Hinckley and Thomas S. Monson", "General Conference", "Together")], got
assert fetch.SKIP_TITLES.search("Revelation on Priesthood Accepted, Church Officers Sustained") and fetch.SKIP_TITLES.search("Faith in Every Footstep [Video Presentation]")
fetch.get = real_get
# A magazine or conference-table record before a roster start date isn't saved; after it, it is.
sr = connect(":memory:")
reading = fetch.Reading([("p1", "Faith is a principle of action and of power in our lives.")])
fetch.save_record(sr, (["gordon-b-hinckley"], "Gordon B. Hinckley", "Ensign", "Old", "1995-04", "https://x/old", reading))
fetch.save_record(sr, (["gordon-b-hinckley"], "Gordon B. Hinckley", "Ensign", "New", "2005-04", "https://x/new", reading))
assert [t for (t,) in sr.execute("SELECT DISTINCT title FROM passages")] == ["New"]
# The one-time rescan forgets listings from 2000 on (conference, magazines, broadcasts), nothing else, once.
rs = connect(":memory:")
rs.executemany("INSERT INTO seen VALUES (?)", [(u,) for u in ["/ensign/1995/04", "/ensign/2005/04", "/ensign/2005/04/an-article", "/general-conference/2010/04",
    "/general-conference/2010/04?everyone", "/broadcasts/devotional/2006/03", "/new-era/1999/12", "/scriptures/bofm/moro/10", "/manual/gospel-topics-essays/christians",
    "/history/saints-v1/01-ask-in-faith"]])
fetch.rescan_listings(rs)
assert sorted(u for (u,) in rs.execute("SELECT uri FROM seen")) == sorted(["/ensign/1995/04", "/new-era/1999/12", "/scriptures/bofm/moro/10",
    "/manual/gospel-topics-essays/christians", "/history/saints-v1/01-ask-in-faith", fetch.RESCAN])
rs.execute("INSERT INTO seen VALUES ('/ensign/2006/01')")
fetch.rescan_listings(rs)  # once only
assert rs.execute("SELECT 1 FROM seen WHERE uri = '/ensign/2006/01'").fetchone()

# #132, once: conference tables and talks before EVERYONE_FROM are forgotten, so the next run reads them for the apostles
# back to 1971; tables read for everyone and other listings stay.
rs = connect(":memory:")
rs.executemany("INSERT INTO seen VALUES (?)", [(u,) for u in ["/general-conference/1975/04", "/general-conference/1999/10/old-talk", "/general-conference/2021/04?everyone",
    "/general-conference/2021/04/12oaks", "/ensign/1995/04", fetch.RESCAN]])
fetch.rescan_conferences(rs)
assert sorted(u for (u,) in rs.execute("SELECT uri FROM seen")) == sorted(["/general-conference/2021/04?everyone", "/general-conference/2021/04/12oaks", "/ensign/1995/04", fetch.RESCAN, fetch.RESCAN_1971])
rs.execute("INSERT INTO seen VALUES ('/general-conference/1976/04')")
fetch.rescan_conferences(rs)  # once only
assert rs.execute("SELECT 1 FROM seen WHERE uri = '/general-conference/1976/04'").fetchone()
# A talk whose page fails is left for the next update, and so is its table, while the rest of the table goes on; five
# failures in a row (the site is down) stop the source.
def flaky(uri, listing=False):
    if uri == "/general-conference/1975/04":
        return {"content": {"body": "".join(f'<a href="/study/general-conference/1975/04/{t}"><p class="primaryMeta">Spencer W. Kimball</p></a>' for t in ("bad", "good"))}}
    if uri == "/general-conference/1975/04/bad":
        raise urllib.error.HTTPError(uri, 500, "test", None, None)
    if uri == "/general-conference/1975/04/good":
        return hathaway
    return None
fetch.page = flaky
with contextlib.redirect_stderr(io.StringIO()):
    found = [u for u, _ in fetch.conference_tocs(set())]
assert found == ["/general-conference/1975/04/good"], found
def spotty(uri, listing=False):  # every other contents page fails: never five in a row
    if uri.endswith("/04"):
        raise urllib.error.HTTPError(uri, 500, "test", None, None)
    return {"content": {"body": ""}} if re.fullmatch(r"/general-conference/(19[78]\d)/10", uri) else None
fetch.page = spotty
with contextlib.redirect_stderr(io.StringIO()):
    assert [u for u, _ in fetch.conference_tocs(set())] == [f"/general-conference/{y}/10" for y in range(1971, 1990)]
fetch.page = lambda uri, listing=False: flaky("/general-conference/1975/04/bad")
with contextlib.redirect_stderr(io.StringIO()):
    try:
        list(fetch.conference_tocs(set()))
        raise AssertionError("five failures in a row must stop the source")
    except RuntimeError:
        pass
fetch.page = real_page

# Copyright lines and image credits (#72): small print, not paragraphs; a long paragraph that starts with © stays.
assert fetch.is_source_note("© by Intellectual Reserve, Inc. All rights reserved.") and fetch.is_source_note("© alphafoto.com")
assert not fetch.is_source_note("© " + "word " * 40)
assert fetch.read_talk('<p id="p1">The Savior heals the brokenhearted.</p><p id="p2"><span>© Brigham Young University. All rights reserved.</span></p>').paras == [("p1", "The Savior heals the brokenhearted.")]
# Once, talks saved with one are marked for the re-read; others, and a second run, leave the marks alone.
cc = connect(":memory:")
for url, text in (("https://c/a", "A talk."), ("https://c/a", "© Intellectual Reserve, Inc. All rights reserved."), ("https://c/b", "Another talk."),
                  ("https://c/c", "© " + "word " * 40)):
    cc.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", ("T", text, "dallin-h-oaks", "Dallin H. Oaks", "BYU Speeches", "2020-01-01", url, None))
cc.executemany("INSERT INTO reread VALUES (?)", [("https://c/a",), ("https://c/b",), ("https://c/c",)])
fetch.reread_copyright_lines(cc)
assert sorted(u for (u,) in cc.execute("SELECT url FROM reread")) == ["https://c/b", "https://c/c"]
cc.execute("INSERT INTO reread VALUES ('https://c/a')")
fetch.reread_copyright_lines(cc)  # done already
assert sorted(u for (u,) in cc.execute("SELECT url FROM reread")) == ["https://c/a", "https://c/b", "https://c/c"]

# The General Handbook (#55): chapters saved, kept when unchanged, replaced when changed, never by an empty reading.
gh_pages = {}
def handbook_site(url):
    uri = url.split("/study", 1)[1].split("?")[0]
    if uri in gh_pages:
        return gh_pages[uri]
    raise urllib.error.HTTPError(url, 404, "test", None, None)
def chapter(uri, title, text):
    body = f'<p id="p_a">{text}</p>' if text else ""
    return (f'<html><title>{title}</title><main><article data-uri="{uri}"><p class="reference" id="reference1">“{title},” <cite>General Handbook</cite></p>'
            f'<p class="short-reference" id="short_reference1">“{title},” General Handbook</p>{body}</article></main></html>')
hb = "/manual/general-handbook"
gh_pages.update({
    hb: ('<html><main>' + "".join(f'<a href="/study{hb}/{c}?lang=eng">{c}</a>' for c in ("summary-of-recent-updates", "0-introductory-overview", "7")) + "</main></html>"),
    f"{hb}/0-introductory-overview": chapter(f"{hb}/0-introductory-overview", "0. Introductory Overview", "The Lord taught that every man should learn his duty."),
    f"{hb}/7": chapter(f"{hb}/7", "7. Bishopric", "The bishop presides over the ward and its members."),
    f"{hb}/summary-of-recent-updates": chapter(f"{hb}/summary-of-recent-updates", "Summary of Recent Updates", "Chapter 7 was updated this month with new wording."),
})
fetch.get = handbook_site
hc = connect(":memory:")
assert fetch.update_handbook(hc) == 2
assert sorted(t for (t,) in hc.execute("SELECT DISTINCT title FROM passages")) == ["General Handbook, 0. Introductory Overview", "General Handbook, 7. Bishopric"]
assert hc.execute("SELECT DISTINCT source, speaker FROM passages").fetchall() == [("General Handbook", "church")]
assert fetch.update_handbook(hc) == 0  # unchanged: nothing replaced
gh_pages[f"{hb}/7"] = chapter(f"{hb}/7", "7. Bishopric", "The bishop presides over the ward, its members and its councils.")
assert fetch.update_handbook(hc) == 1
assert [t for (t,) in hc.execute(f"SELECT text FROM passages WHERE url = '{fetch.CHURCH}/study{hb}/7?lang=eng'")] == ["The bishop presides over the ward, its members and its councils."]
assert hc.execute("SELECT title FROM added ORDER BY rowid DESC LIMIT 1").fetchone()[0] == "General Handbook, 7. Bishopric (updated)"
gh_pages[f"{hb}/7"] = chapter(f"{hb}/7", "7. Bishopric", "")  # an empty reading
assert fetch.update_handbook(hc) == 0 and hc.execute(f"SELECT COUNT(*) FROM passages WHERE url = '{fetch.CHURCH}/study{hb}/7?lang=eng'").fetchone()[0] == 1
# #70: a chapter dropped from the contents page goes, with its meanings, footnotes and page; one still listed stays,
# even when its page can't be read this time.
hb0, hb7 = f"{fetch.CHURCH}/study{hb}/0-introductory-overview?lang=eng", f"{fetch.CHURCH}/study{hb}/7?lang=eng"
gone_row = hc.execute("SELECT rowid FROM passages WHERE url = ?", (hb7,)).fetchone()[0]
hc.execute("INSERT INTO meanings VALUES ('passages', ?, ?)", (gone_row, b"x"))
hc.execute("INSERT INTO footnotes VALUES (?, 1, 1, 'A note.')", (hb7,))
hc.commit()
gh_pages[hb] = f'<html><main><a href="/study{hb}/0-introductory-overview?lang=eng">0</a></main></html>'
del gh_pages[f"{hb}/0-introductory-overview"]  # listed, but its page can't be read this time
assert fetch.update_handbook(hc) == 0
assert [u for (u,) in hc.execute("SELECT DISTINCT url FROM passages")] == [hb0]
assert not any(hc.execute(f"SELECT 1 FROM {t} WHERE url = ?", (hb7,)).fetchone() for t in ("footnotes", "citations", "pages", "reread"))
assert not hc.execute("SELECT 1 FROM meanings WHERE tbl = 'passages' AND id = ?", (gone_row,)).fetchone()
# #132: Preach My Gospel and the For the Strength of Youth guide are kept current the same way, each under its own source;
# the guide's index, a list of topic words, is left out.
fy = fetch.STRENGTH_OF_YOUTH
gh_pages.update({
    fy: f'<html><main><a href="/study{fy}/01-gods-plan-for-you?lang=eng">1</a><a href="/study{fy}/14-index?lang=eng">i</a></main></html>',
    f"{fy}/01-gods-plan-for-you": chapter(f"{fy}/01-gods-plan-for-you", "1. God’s plan is for you", "Before you came to earth, you lived with your heavenly parents."),
    f"{fy}/14-index": chapter(f"{fy}/14-index", "What about ?", "addiction"),
})
assert fetch.update_handbook(hc, fy) == 1
assert hc.execute("SELECT DISTINCT title, source, speaker FROM passages WHERE url LIKE ?", (f"%{fy}/%",)).fetchall() == [
    ("For the Strength of Youth guide, 1. God’s plan is for you", "For the Strength of Youth guide", "church")]
assert [u for (u,) in hc.execute("SELECT DISTINCT url FROM passages WHERE source = 'General Handbook'")] == [hb0]  # another book's chapters stay
# #132: Topics and Questions, credited to the Church and dated by the year in its citation line; not its study guides,
# nor a page that only points to an essay; a page that fails waits for the next update while the rest go on.
tq = fetch.TOPICS
def topic(uri, title, year, text):
    return (f'<html><title>{title}</title><main><article data-uri="{uri}"><p class="reference" id="reference1">“{title},” <cite>Topics and Questions</cite> ({year})</p>'
            f'<p id="p1">{text}</p></article></main></html>')
gh_pages.update({
    tq: '<html><main>' + "".join(f'<a href="/study{tq}/{t}?lang=eng">{t}</a>' for t in ("zion", "zion-study-guide", "seeking-answers/03-be-patient", "becoming-like-god", "abuse", "debt")) + "</main></html>",
    f"{tq}/zion": topic(f"{tq}/zion", "Zion", 2023, "The word Zion appears repeatedly in all the books of scripture."),
    f"{tq}/seeking-answers/03-be-patient": topic(f"{tq}/seeking-answers/03-be-patient", "Be Patient", 2026, "Some answers come slowly, line upon line."),
    f"{tq}/becoming-like-god": topic(f"{tq}/becoming-like-god", "Becoming Like God", 2023, "See Becoming Like God in the Topics and Questions Essays."),
    # some pages have no citation line; their page data still carries the year
    f"{tq}/abuse": topic(f"{tq}/abuse", "Abuse", 2023, "Abuse is the mistreatment of others.").replace('<p class="reference" id="reference1">“Abuse,” <cite>Topics and Questions</cite> (2023)</p>', "")
        .replace("<main>", '<script type="application/ld+json">{"@type":"WebPage","datePublished":"2023-01-01T00:00:00.000Z"}</script><main>'),
})
def topics_site(url):
    if "/debt" in url:
        raise urllib.error.HTTPError(url, 401, "test", None, None)
    if "study-guide" in url:
        raise AssertionError("a study guide was read")
    return handbook_site(url)
fetch.get = topics_site
with contextlib.redirect_stderr(io.StringIO()):
    got = list(fetch.topics(set()))
assert [(u, h and h[1:5]) for u, h in got] == [
    (f"{tq}/zion", ("The Church of Jesus Christ of Latter-day Saints", "Topics and Questions", "Topics and Questions, Zion", "2023")),
    (f"{tq}/seeking-answers/03-be-patient", ("The Church of Jesus Christ of Latter-day Saints", "Topics and Questions", "Topics and Questions, Be Patient", "2026")),
    (f"{tq}/becoming-like-god", None),
    (f"{tq}/abuse", ("The Church of Jesus Christ of Latter-day Saints", "Topics and Questions", "Topics and Questions, Abuse", "2023"))], got  # debt failed: no mark, tried again
gh_pages[tq] = gh_pages[tq].replace("</main>", f'<a href="/study{tq}/gone">g</a><a href="/study{tq}/gone-long">l</a></main>')
with contextlib.redirect_stderr(io.StringIO()):
    later = list(fetch.topics({f"{tq}/zion", f"{tq}/seeking-answers/03-be-patient", f"{tq}/becoming-like-god", f"{tq}/abuse",
                               f"{tq}/gone?empty-since-{time.strftime('%Y-%m')}", f"{tq}/gone-long?empty-since-2020-01"}))
assert later == [(f"{tq}/gone-long", None)], later  # gone this month: still tried; gone for years: given an end
with contextlib.redirect_stderr(io.StringIO()):
    first = [u for u, _ in fetch.topics({f"{tq}/zion", f"{tq}/seeking-answers/03-be-patient", f"{tq}/becoming-like-god", f"{tq}/abuse", f"{tq}/gone-long"})]
assert first == [f"{tq}/gone?empty-since-{time.strftime('%Y-%m')}"], first  # first found gone: the month is remembered
fetch.get = real_get

# 11: the update loop. A failing source leaves the week unchecked, so the next start tries again; a listing it read
# that isn't recent is remembered.
old_speech = "https://speeches.byu.edu/talks/gordon-b-hinckley/an-old-speech/"
joint_url = "https://www.churchofjesuschrist.org/study/general-conference/1997/04/a-joint-talk?lang=eng"
ran = []  # sources a full run reached
fakes = dict(scriptures=lambda seen: iter(()),
             conference=lambda slug, done: iter([(["gordon-b-hinckley", "thomas-s-monson"], "Gordon B. Hinckley and Thomas S. Monson", "General Conference", "A Joint Talk", "1997-04", joint_url,
                                                  fetch.Reading([("p1", "Two leaders gave this one talk together.")]))] if slug == "gordon-b-hinckley" and joint_url not in done else []),
             byu=lambda slug, done: iter([("BYU Speeches", "An Old Speech", "1995-01-10", old_speech, fetch.Reading([("p1", "A speech given long before 2000 about faith.")]))] if slug == "gordon-b-hinckley" and old_speech not in done else []),
             update_handbook=lambda con, contents=None: 0,
             conference_tocs=lambda seen: iter([("/general-conference/2020/04", None)]), magazines=lambda seen: iter(()),
             essays=lambda seen: iter(()), topics=lambda seen: iter(()), saints=lambda seen: iter(()), bible_dictionary=lambda seen: iter(()), come_follow_me=lambda seen: ran.append("come_follow_me") or iter(()), teachings=lambda seen: iter(()), jesus_the_christ=lambda seen: iter(()), proclamations=lambda seen: iter(()), popular_byu=lambda done: iter(()),
             reread=lambda con: True, meanings_step=lambda con: None)
def broken(seen):
    raise urllib.error.HTTPError("https://x", 500, "test", None, None)
    yield
real_fns = {name: getattr(fetch, name) for name in [*fakes, "broadcasts"]}
for name, fn in {**fakes, "broadcasts": broken}.items():
    setattr(fetch, name, fn)
real_argv, sys.argv = sys.argv, ["fetch.py"]
def offline(url):  # #62: a source added without a fake above fails here instead of downloading the real site
    raise AssertionError(f"the update loop test reached the network: {url}")
real_get, fetch.get = fetch.get, offline
fetch.CHECKED.unlink(missing_ok=True)
fetch.main()
assert not fetch.CHECKED.exists(), "a failed source must not mark the week checked"
with closing(connect()) as mc:
    assert mc.execute("SELECT 1 FROM seen WHERE uri = '/general-conference/2020/04'").fetchone()
    assert mc.execute("SELECT 1 FROM seen WHERE uri = ?", (old_speech,)).fetchone() and not mc.execute("SELECT 1 FROM passages WHERE url = ?", (old_speech,)).fetchone()
    assert {s for (s,) in mc.execute("SELECT speaker FROM passages WHERE url = ?", (joint_url,))} == {"gordon-b-hinckley", "thomas-s-monson"}  # #132: a joint talk is credited to everyone on it
    mc.execute("DELETE FROM added WHERE url = ?", (joint_url,))  # so the runs below, in the same second, count nothing new
    mc.commit()
fetch.broadcasts = lambda seen: iter(())
fetch.main()
assert fetch.CHECKED.exists(), "a clean full run marks the week checked"
assert ran == ["come_follow_me", "come_follow_me"], ran  # #75: each full run reads Come, Follow Me
# #127: the light conference retry reads only the conference tables, then fills meanings; it leaves the week's mark alone.
filled = []
fetch.meanings_step = lambda con: filled.append(True)
fetch.conference_tocs = lambda seen: (ran.append("conference_tocs") or iter([("/general-conference/2020/10", None)]))
fetch.scriptures = fetch.byu = fetch.broadcasts = fetch.update_handbook = broken
os.utime(fetch.CHECKED, (1, 1))
sys.argv = ["fetch.py", "--conference"]
fetch.main()
assert ran[-1] == "conference_tocs" and filled and fetch.CHECKED.stat().st_mtime == 1, ran
fetch.conference_tocs = broken
log = io.StringIO()
with contextlib.redirect_stdout(log):
    fetch.main()
assert "Conference check finished: 0 new talks (stopped early; the next check picks up the rest)" in log.getvalue(), log.getvalue()
with closing(connect()) as mc:
    assert mc.execute("SELECT 1 FROM seen WHERE uri = '/general-conference/2020/10'").fetchone()
for name, fn in real_fns.items():
    setattr(fetch, name, fn)
sys.argv = real_argv
fetch.get = real_get

# Answer tests (#66): the checks on a saved answer, without asking Claude. A quote must be word for word in the library
# (… marks words left out), credited, 2 to 8 of them (none needed in a simple answer), a whole paragraph each, at most 450 words simple or 900 ordinary without the quotes (#139); no opening disclaimer; "didn't find", not "isn't there".
import evals  # noqa: E402
lib = "Faith is to hope for things which are not seen, but which are true.\nCome home! Come home! Ye who are weary, come home!"  # one paragraph a line
filler = " ".join(["word"] * 300)
good = (f"Faith looks forward to what is true. {filler}\n\n> “Faith is to hope for things which are not seen, but which are true.”\n>\n> — *Bible Dictionary*, Faith, 2025\n\n"
        "> Come home! Come home! Ye who are weary, come home!\n\n— **Clark G. Gilbert**, *Come Home*, General Conference, April 2026")
assert evals.check("q", "bd", good, lib) == [], evals.check("q", "bd", good, lib)
bad = good.replace("Ye who are weary", "You who are weary").replace("— **Clark", "**Clark")
found = evals.check("q", "bd", "The sources don't say much about this. " + bad, lib)
assert [f.split(":")[0] for f in found] == ["quote not word for word in the library", "quote with no credit line", "opens with a disclaimer"], found
assert '"Come home! Come home! You who are weary, come home"' in found[0], found
assert evals.check("q", "bd", "The Bible Dictionary, our scripture, says it. " + good, lib) == ['may call the Bible Dictionary scripture: "The Bible Dictionary, our scripture, says it."']
assert evals.check("q", "why", "Short.", lib) == ["0 quotes from talks (rule: 2 to 8)"]  # short is fine
assert evals.words(good) == 344 and evals.own_words(good) == 320 and evals.words("Two [words](https://x.org/a b c).") == 2  # link addresses aren't words
assert evals.check("q", "bd", good + " more" * 600, lib) == ["920 words (rule: an ordinary answer is about 600, at most 900, quotes left out)"]
assert evals.check("q", "bd", good + " more" * 550, lib) == []  # a little over 600 is fine
assert evals.check("q", "bd", good + " more" * 2000, lib, "deep") == []  # no cap on a deep answer
assert evals.check("q", "bd", good + " more" * 150, lib, "simple") == ["470 words (rule: a simple answer is about 300, at most 450, quotes left out)"]
# A talk's quote is its whole paragraph, or full sentences of one over 200 words, and costs the answer no length
wide = evals.plain("President Smith said: “We live in their presence, they see us. " + "They love us still. " * 60 + "They know us, and they care.”")
assert not evals.cut_short("Come home! Come home! Ye who are weary, come home!", lib) and evals.cut_short("Ye who are weary, come home!", lib)
assert not evals.cut_short("Ye who are weary, come home!", lib + "\nHe said: Ye who are weary, come home!")  # whole in another talk
loved = "They love us still. " * 30
assert not evals.cut_short(f"We live in their presence, they see us. {loved}… They know us, and they care.", wide) and evals.cut_short("We live in their presence, they see us.", wide)  # under 100 words
assert evals.cut_short(f"in their presence, they see us. {loved}", wide)  # starts inside a sentence
marked = evals.plain("[Note, 1899:] Our kindred … see us, “[The Father] offers us nails, … even peace.” " + loved * 2)
assert not evals.cut_short(marked, marked) and not evals.cut_short(marked[:90], marked[:90])  # the paragraph's own … and [ ] aren't cuts
short = "They love us and see us. We hold them in our hearts and in memory, and they are near."
assert evals.cut_short("They love us and see us. We hold them in our hearts and in memory", short) and evals.cut_short("They love us and see us. … and they are near.", short)
assert not evals.cut_short("They love us and see us. We hold [our kindred] in our hearts and in memory, and they are near.", short)  # a word swapped for clearness
assert not evals.cut_short("We live in their presence, they see us. " + "They love us still. " * 60 + "They know us, and they care.", wide) and evals.cut_short("in their presence, they see us", wide)
piece = good.replace("Come home! Come home! Ye who", "Ye who")
assert evals.check("q", "bd", piece, lib) == ['quote is only part of its paragraph: "Ye who are weary, come home!"']
whole = f"\n\n> {wide}\n\n— **X**, *T*, General Conference, April 2026"
assert evals.check("q", "bd", good + whole * 3, lib + "\n" + wide) == []
one = "D&C 121:7 says peace.\n\n> Come home! Come home! Ye who are weary, come home!\n\n— **Clark G. Gilbert**, *Come Home*, General Conference, April 2026"
assert evals.check("q", "verse", one, lib, "simple") == [] and evals.check("q", "verse", one, lib) == ["1 quotes from talks (rule: 2 to 8)"]  # 1 is enough only when simple
fact = "[Elder Clark G. Gilbert](https://www.churchofjesuschrist.org/study/general-conference/2026/04/15gilbert?lang=eng) gave it."
assert evals.check("q", "asked", fact, lib, "simple") == []  # a simple answer may quote no talk at all
assert [b.split(":")[0] for b in evals.check("q", "asked", fact + "\n\n> Come home, you who are weary!", lib, "simple")] == ["quote not word for word in the library", "quote with no credit line"]
many = good + ("\n\n> Come home! Come home! Ye who are weary, come home!\n\n— **Clark G. Gilbert**, *Come Home*, General Conference, April 2026") * 7
assert [b for b in evals.check("q", "bd", many, lib) if "quotes from talks" in b] == ["9 quotes from talks (rule: 2 to 8)"]
assert [b for b in evals.check("q", "bd", many, lib, "deep") if "quotes from talks" in b] == ["9 quotes from talks (rule: 2 to 8, more past 1,000 words)"]  # under 1,000 words
assert evals.check("q", "bd", many + " more" * 700, lib, "deep") == []  # more quotes past 1,000 words
verse = "\n\n> Wherefore, men are free.\n\n— [2 Nephi 2:27](https://www.churchofjesuschrist.org/study/scriptures/bofm/2-ne/2?lang=eng&id=p27#p27)"
numbered = "\n\n> 27 Wherefore, men are free, 28 And now, my sons.\n\n— [2 Nephi 2:27–28](https://www.churchofjesuschrist.org/study/scriptures/bofm/2-ne/2?lang=eng&id=p27#p27)"
assert evals.check("q", "bd", good + numbered, lib + "\nWherefore, men are free, And now, my sons.\n\x02Wherefore, men are free,\x02And now, my sons.\x02") == []  # verse numbers aren't the verse's words
assert evals.check("q", "bd", good + numbered.split("\n\n— ")[0] + "\n\n— **X**, *T*, General Conference, April 2026", lib + "\nWherefore, men are free, And now, my sons.")  # a talk quote keeps its numbers
linked = good + " [link](https://www.churchofjesuschrist.org/study/general-conference/2026/04/15gilbert?lang=eng&id=p_vO6YV#p_vO6YV)" * 60
assert evals.check("q", "bd", linked, lib) == [], evals.check("q", "bd", linked, lib)  # link addresses aren't words
assert evals.quotes(good + verse)[-1] == ("Wherefore, men are free.", True, True) and evals.quotes(good)[0][2] is False  # a Bible Dictionary quote isn't a verse
# --grade: an answer copied as plain text from another app has lost its > marks and its links (Muse does this)
copied = ("Faith looks forward.\n\nComing home is the point.\n— Clark G. Gilbert, Come Home, General Conference, April 2026 · Source\n\n"
          "Scriptures\n\n27 Wherefore, men are free.\n— 2 Nephi 2:27\n\n17 I saw a pillar of light.\n— Joseph Smith—History 1:17")
assert [(q, c, v) for q, c, v in evals.quotes(evals.pasted(copied))] == [
    ("Coming home is the point.", True, False), ("27 Wherefore, men are free.", True, True), ("17 I saw a pillar of light.", True, True)]
assert evals.quotes(evals.pasted(copied.replace("\n—", "\n\n—"))) == evals.quotes(evals.pasted(copied))  # or with a blank line above each credit
assert evals.pasted(good) == good  # an answer that kept its > marks is left alone
assert not evals.REFERENCE.match("— General Handbook, 18. Performing Priesthood Ordinances, December 2026")
assert evals.REFERENCE.match("— Moroni 10:4–5 · Source")  # #133: a verse's Credit line in a plain-text copy
# A verse is quoted whole too, checked against the library's own form of each chapter
with tempfile.TemporaryDirectory() as d:
    with closing(sqlite3.connect(f"{d}/l.db")) as vc:
        vc.executescript("CREATE TABLE passages (text); CREATE TABLE footnotes (text); CREATE TABLE verses (url, text)")
        vc.execute("INSERT INTO passages VALUES ('He said, “Wherefore, men are free.” And we are.')")
        vc.executemany("INSERT INTO verses VALUES (?, ?)", [("a", t) for t in (
            "Wherefore, men are free.", "And it came to pass that they looked to him, and lived.", "And lo, And they looked to him, and wept.", "Jesus wept.", "They love him still. " * 30 + "Amen.", "He said to them … Go forth.", "And they looked to him.", "They went forth.")]
            + [("b", "I beheld twelve others. And it came to pass that they looked to him, and I saw them not."), ("b", "So be it. " * 70 + "Amen.")])
        vc.commit()
    scripture = evals.library(f"{d}/l.db")
free, looked = "Wherefore, men are free.", "And it came to pass that they looked to him, and lived."
for whole_verses in (free, f"{free} {looked}", f"{free} … Jesus wept.", f"Wherefore, [all] men are free. {looked}", "Jesus wept. " + "They love him still. " * 30 + "Amen.",
                     "He said to them … Go forth.", "And they looked to him."):  # a verse's own …; words the chapter also has inside another verse
    assert not evals.cut_verse(whole_verses, scripture), whole_verses
for part in ("…men are free.", "And it came to pass that they looked to him, and I saw them not.",  # begins like another verse
             "Jesus wept. " + "They love him still. " * 28):  # over 100 words, but its verse isn't over 200
    assert evals.cut_verse(part, scripture), part
assert not evals.cut_verse("So be it. " * 40 + "…", scripture) and evals.cut_verse("So be it. " * 9 + "…", scripture)  # a verse over 200 words may be trimmed, to 100
assert evals.check("q", "bd", good + verse, lib + "\n" + scripture) == []
assert evals.check("q", "bd", good + verse.replace(free, "…men are free."), lib + "\n" + scripture) == ['quote is only part of its verse: "…men are free."']
assert evals.cut_short(free, scripture)  # a verse taken alone from a talk's paragraph is still only part of it
note = "> We love … them.\n>\n> — **X**, *T*, General Conference, April 2026"
assert evals.blocks(note + "\n>\n> *(The cuts are in the talk itself.)*") == evals.blocks(note)  # not part of the quote
three = good + verse * 3  # verses in a Scriptures section don't count toward the 2 to 8
assert not [b for b in evals.check("q", "bd", three, lib + "\nWherefore, men are free.") if "quotes from talks" in b]
assert evals.check("q", "none", "I didn't find anything on pickleball.", lib) == []
nearby = "I didn't find anything on pickleball. A nearby teaching:\n\n> Come home! Come home! You who are weary, come home!\n\n— **Clark G. Gilbert**, *Come Home*, General Conference, April 2026"
assert evals.check("q", "none", nearby, lib) == ['quote not word for word in the library: "Come home! Come home! You who are weary, come home"'], evals.check("q", "none", nearby, lib)  # #70
assert evals.check("q", "none", "I found no leader who speaks about cryptocurrency.", lib) == []  # same meaning as didn't find
assert evals.check("q", "none", "I didn't find it.\n\nElder Ballard taught that there is no shortcut to wealth.", lib) == []  # a teaching's own words, not the opening
assert evals.check("q", "none", "There is no talk on pickleball.", lib) == ['says it didn\'t find anything ("didn\'t find")', 'says the sources don\'t have it, not that it didn\'t find it: "There is no"']


def verse_layout_and_cost():
    # Claude often names a verse on a bold line above the quote, with no credit under it and the verse numbers kept (#121)
    lib = "Wherefore, men are free, And now, my sons.\nCome home! Come home! Ye who are weary, come home!\n\x02Wherefore, men are free,\x02And now, my sons.\x02"
    above = "**[2 Nephi 2:27–28](https://www.churchofjesuschrist.org/study/scriptures/bofm/2-ne/2?lang=eng&id=p27#p27)**\n\n> 27 Wherefore, men are free, 28 And now, my sons."
    for layout in (above, "**2 Nephi 2:27-28**\n> 27 Wherefore, men are free, 28 And now, my sons.", "> **2 Nephi 2:27–28**\n>\n> 27 Wherefore, men are free, 28 And now, my sons."):
        assert evals.quotes(layout) == [("27 Wherefore, men are free, 28 And now, my sons.", True, True)], evals.quotes(layout)
        assert evals.check("q", "none", "I didn't find it.\n\n" + layout, lib) == [], layout
    assert evals.quotes("**Coming home**\n\n> Come home! Ye who are weary, come home!") == [("Come home! Ye who are weary, come home!", False, False)]  # a bold heading is no credit
    assert evals.quotes("**2 Nephi 2:27**\n\n> Come home!\n\n— **X**, *T*, General Conference, April 2026")[0][1:] == (True, False)  # the credit under it wins
    text = "Wherefore, men are free."
    for above in ("**[Alma 32:21, 27](https://x.org)**", "**[Official Declaration 1](https://x.org)**", "*[Moroni 10:4](https://x.org)*", "### [Moroni 10:4–5](https://x.org)", "[**Moroni 10:4**](https://x.org)"):
        assert evals.quotes(f"{above}\n\n> {text}") == [(text, True, True)], above
    for above in ("Moroni 10:4 says it plainly:", "## 2. Peace", "**1. Why we keep it: 3 reasons**"):  # prose and headings that only look like one
        assert evals.quotes(f"{above}\n\n> {text}") == [(text, False, False)], above
    assert evals.check("q", "none", "I didn’t find anything on it.", lib) == []  # a curly apostrophe
    # A talk's footnotes are the library's words too
    db = os.path.join(tempfile.mkdtemp(), "f.db")
    notes = fetch.connect(db)
    notes.execute("INSERT INTO footnotes VALUES ('u', 1, 3, 'Bets and investments both carry risks.')")
    notes.commit()
    assert "Bets and investments both carry risks." in evals.library(db)
    # What an answer cost, read from Claude Code's own record of the run (#121)
    stream = "\n".join(json.dumps(e) for e in [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "Looking."}, {"type": "tool_use", "name": "ToolSearch", "input": {}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": [{"type": "tool_reference", "tool_name": "x"}]}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__prophets__search", "input": {}}, {"type": "tool_use", "name": "mcp__prophets__get_talk", "input": {}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "abcde"}, {"type": "tool_result", "content": [{"type": "text", "text": "fgh"}]}]}},
        {"type": "result", "is_error": False, "result": " The answer. ", "duration_ms": 30345}])
    assert evals.reading(stream) == {"answer": "The answer.", "calls": 3, "characters": 8, "seconds": 30.3, "returned": "abcde\nfgh"}, evals.reading(stream)
    for bad in ('{"type": "result", "is_error": true, "result": "limit reached"}', ""):
        try:
            evals.reading(bad); raise SystemExit("a failed run must not read as an answer")
        except RuntimeError as e:
            assert not bad or "limit reached" in str(e)


def yardstick_checks():
    """The yardstick (#121): its calendar rules, saved runs and blind comparison, on a made-up database, without asking Claude."""
    from datetime import date
    from pathlib import Path
    import yardstick
    CH, day = "https://www.churchofjesuschrist.org/study/", datetime.date(2026, 12, 16)
    con = fetch.connect(Path(tempfile.mkdtemp()) / "y.db")
    def talk(path, slug, source, when, title="T", cites=(), added="2026-12-10"):
        url = path if path.startswith("http") else f"{CH}{path}?lang=eng"
        con.execute("INSERT INTO passages VALUES (?,?,?,?,?,?,?,?)", (title, "words", slug, slug, source, when, url, "p1"))
        con.execute("INSERT INTO added VALUES (?,?,?,?,?,?,?)", (url, slug, slug, source, when, title, added))
        for chapter, verse in cites:
            con.execute("INSERT INTO citations VALUES (?,1,?,?,NULL)", (url, f"{CH}scriptures/{chapter}?lang=eng", verse))
        return f"[x]({url.replace('?lang=eng', '?lang=eng&id=p1#p1')})"
    for book, path, chapters in (("Malachi", "ot/mal", 4), ("Isaiah", "ot/isa", 3), ("1 John", "nt/1-jn", 2), ("2 John", "nt/2-jn", 1), ("Psalm", "ot/ps", 3), ("Joel", "ot/joel", 1), ("Joseph Smith—History", "pgp/js-h", 1)):
        for c in range(1, chapters + 1):
            con.execute("INSERT INTO verses VALUES (?,?,?,?,?,?,?,?)", (f"{book} {c}:1", "words", "V", book, c, 1, f"{CH}scriptures/{path}/{c}?lang=eng", "p1"))
    cfm = "manual/come-follow-me-2026/"
    week = talk(cfm + "51", "church", "Come, Follow Me", "2026-12-14", "Come, Follow Me—Old Testament 2026, December 14–20. “I Have Loved You”: Malachi")
    talk(cfm + "52", "church", "Come, Follow Me", "2026-12-21", "Come, Follow Me—Old Testament 2026, December 21–27. “We Have Waited”: Christmas", [("ot/isa/2", 6), ("ot/isa/2", 7), ("nt/2-jn/1", None)])

    # This week's lesson, and its chapters from its title, however the title writes them; a title with none (Christmas) takes the chapters it cites
    assert yardstick.lesson(con, day)[0].endswith("/51?lang=eng") and yardstick.lesson(con, datetime.date(2026, 12, 27))[0].endswith("/52?lang=eng")
    assert yardstick.lesson(con, datetime.date(2026, 12, 13)) is None and yardstick.lesson(con, datetime.date(2026, 12, 28)) is None
    ids = lambda *names: {f"scriptures/{n}" for n in names}
    for title, want in (("“X”: Malachi", ids("ot/mal/1", "ot/mal/2", "ot/mal/3", "ot/mal/4")), ("“X”: Isaiah 1–2; Joel", ids("ot/isa/1", "ot/isa/2", "ot/joel/1")),
                        ("“X”: Isaiah 1; 3", ids("ot/isa/1", "ot/isa/3")), ("“X”: 1 and 2 John", ids("nt/1-jn/1", "nt/1-jn/2", "nt/2-jn/1")), ("“X”: 1–2 John", ids("nt/1-jn/1", "nt/1-jn/2", "nt/2-jn/1")),
                        ("“X”: Psalms 2–3", ids("ot/ps/2", "ot/ps/3")), ("“X”: Joseph Smith—History 1:1–26", ids("pgp/js-h/1")), ("“X”: Christmas", set())):
        assert yardstick.named_chapters(con, title) == want, (title, yardstick.named_chapters(con, title))
    assert yardstick.week_chapters(con, datetime.date(2026, 12, 22)) == ids("ot/isa/2", "nt/2-jn/1")

    # The 12 calendar rules: grade() gives what an answer breaks, [] when it passes
    def rule(name, answer, returned="", today=day):
        return yardstick.grade(con, name, answer, returned, today)
    quote = lambda link: f"> Some words.\n\n— **X**, *T* · {link}\n\n"
    oaks_new, oaks_old = (talk(f"general-conference/{y}/10/{n}oaks", "dallin-h-oaks", "General Conference", f"{y}-10") for y, n in (("2026", 11), ("2016", 12)))
    oaks_mid = talk("general-conference/2024/10/13oaks", "dallin-h-oaks", "General Conference", "2024-10")
    assert rule("oaks", oaks_new + oaks_mid) == [] and rule("oaks", oaks_new + oaks_old + oaks_new) == ["1 talks by President Oaks from the last 5 years (rule: at least 2)"]
    new = [talk(f"general-conference/2026/10/2{i}x", s, "General Conference", "2026-10", cites=[("ot/mal/3", 10)]) for i, s in enumerate(("david-a-bednar", "quentin-l-cook", "camille-n-johnson"))]
    assert rule("newest", "".join(map(quote, [oaks_new] + new))) == []
    assert rule("newest", "".join(map(quote, new))) == ["3 speakers from the newest conference (rule: at least 4)"]
    assert rule("newest only", quote(new[0])) == [] and rule("newest only", quote(new[0]) + quote(oaks_mid)) == ["quotes a talk outside the rule: general-conference/2024/10/13oaks"]
    assert rule("newest only", "Nothing quoted.") == ["quotes no talk"]
    assert rule("first presidency", quote(oaks_new)) == []
    assert len(rule("first presidency", quote(oaks_mid) + quote(new[0]))) == 2  # too old; not in the First Presidency
    assert rule("twelve", new[0] + new[1] + new[2]) == ["2 talks by the Twelve from the last 2 years (rule: at least 3)"]
    bednar = talk("https://speeches.byu.edu/talks/david-a-bednar/t/", "david-a-bednar", "BYU Speeches", "2025-03-04")
    assert rule("twelve", new[0] + new[1] + bednar) == []
    # #127: by whats_new's measure: taught or published since the window's first month, whenever it was collected.
    december = talk("liahona/2026/12/oaks-x", "dallin-h-oaks", "Liahona", "2026-12", added="2026-10-20")  # collected early
    recollected = talk("general-conference/2015/04/30x", "gary-e-stevenson", "General Conference", "2015-04")
    assert rule("added", december) == [] and rule("added", december + recollected) == ["names a talk taught or published before November 2026: general-conference/2015/04/30x"] and rule("added", "None.") == ["names no talk"]
    talk("manual/come-follow-me-x-2027/03", "church", "Come, Follow Me", "2027-01-11")
    assert rule("added", "[the 2027 manual](https://www.churchofjesuschrist.org/study/manual/come-follow-me-x-2027?lang=eng)") == []  # a book is as new as its newest part
    assert rule("lesson", f"This week: {week}") == [] == rule("lesson", "The lesson for December 14-20 is Malachi.") and rule("lesson", "Study Isaiah.") == ["doesn't use this week's lesson (December 14–20)"]
    holland = talk("general-conference/2015/10/40holland", "jeffrey-r-holland", "General Conference", "2015-10", cites=[("ot/mal/3", 10)])
    assert rule("living on chapters", new[0] + new[1]) == [] and rule("living on chapters", new[0] + holland + oaks_new) == ["1 talks by living apostles that cite a verse in this week's chapters (rule: at least 2)"]
    verse = lambda path, n: f"[v]({CH}scriptures/{path}?lang=eng&id=p{n}#p{n})"
    assert rule("key verse", verse("ot/mal/3", 10) + new[0] + verse("ot/isa/2", 1), new[0] + verse("ot/isa/2", 1)) == []
    assert rule("key verse", verse("ot/isa/2", 1) + new[0], new[0]) == ["the key verse isn't in this week's chapters: scriptures/ot/isa/2", "1 parallels that the tools returned (rule: at least 2)"]
    near = verse("ot/mal/3", 11) + verse("ot/mal/3", 12)  # the verses beside it are its context, not parallels
    assert rule("key verse", verse("ot/mal/3", 10) + near, near) == ["0 parallels that the tools returned (rule: at least 2)"]
    # A quote whose credit links no talk can't be checked, so it fails; a verse is no talk
    unlinked = '> Some words.\n\n— Dallin H. Oaks, "Title," General Conference, April 2024\n\n'
    assert rule("newest only", quote(new[0]) + unlinked) == ['quotes a talk its credit doesn\'t link, so its date can\'t be checked: "Some words."']
    assert rule("newest only", quote(new[0]) + f"> A verse.\n\n— {verse('ot/mal/3', 10)}") == []
    for dates in ("Dec. 14–20", "December 14 to 20", "December 14 – December 20", "Dec 14-20"):
        assert rule("lesson", f"This week ({dates}) is Malachi.") == [], dates
    assert rule("lesson", "The lesson for December 14–21.") != []
    one = lambda link: f"**1. A question?**\n\n{verse('ot/mal/3', 10)} and {link}\n\n"
    assert rule("discussion", one(new[0]) * 3) == [] and rule("discussion", one(new[0]) * 2 + one(oaks_new)) == ["2 questions tied to a verse in this week's chapters and a talk that cites its chapter (rule: 3)"]
    intro = f"This week is Malachi {verse('ot/mal/3', 10)}, as in {new[0]}.\n\n"
    assert rule("discussion", intro + one(new[0]) * 2 + one(oaks_new)) == ["2 questions tied to a verse in this week's chapters and a talk that cites its chapter (rule: 3)"]
    ordinal = "".join(f"**{n} question:**\n\n{verse('ot/mal/3', 10)}, {new[0]}\n\n**Question:** Why?\n\n" for n in ("First", "Second", "Third"))
    assert rule("discussion", ordinal) == [] == rule("discussion", ordinal.replace("**First question:**", "## 1. Waiting").replace("**Second question:**", "## 2. Peace").replace("**Third question:**", "## 3. Joy"))
    saints = talk("history/saints-v1/01", "church", "Saints", "2018-09-04")
    assert rule("saints", quote(saints)) == [] == rule("saints", "I didn't find a chapter that connects.") and rule("saints", quote(new[0])) == ["quotes no Saints chapter, and doesn't say none connects"]
    assert rule("saints", "None of the Saints chapters connects to this week.") == [] and rule("saints", "I didn't find the lesson text itself, but here: " + quote(new[0])) != []
    for none in ("The collection has nothing on cryptocurrency.", "I didn’t find anything on it.", "No Church leader has spoken about cryptocurrency."):
        assert rule("nothing", none) == [], none
    assert rule("nothing", "I didn't find anything on it.") == [] and rule("nothing", "Leaders teach thrift.") == ["doesn't say it found nothing"]
    assert len(yardstick.QUESTIONS) == 13 and len(yardstick.RULES) == 12 and [sum(q[0] == j for q in yardstick.QUESTIONS + yardstick.RULES) for j in range(1, 6)] == [5] * 5
    # #139: each question's size; three simple questions asked apart from the 25
    asked = {q for _, q, *_ in yardstick.QUESTIONS + yardstick.RULES}
    assert len(yardstick.DEEP) == 9 and yardstick.DEEP <= asked and len(yardstick.SIMPLE) == 3 and not set(yardstick.SIMPLE) & asked
    assert [yardstick.size(q) for q in ("Help me study Alma 32. Who has taught from it, and how?", "What stories have leaders told about forgiveness?", yardstick.SIMPLE[0])] == ["deep", "ordinary", "simple"]
    assert evals.DEEP | evals.SIMPLE <= {q for q, _ in evals.QUESTIONS}
    assert [evals.size(evals.QUESTIONS[n - 1][0]) for n in (1, 2, 5)] == ["ordinary", "deep", "simple"]
    # Must-find talks used in the answer, and those only listed under More on this; a verse isn't a talk
    gc = lambda name: f"{CH}general-conference/2020/04/{name}?lang=eng"
    wanted = [(gc("a"),), (gc("b"), "https://speeches.byu.edu/talks/x/b/"), (gc("c"),), "Alma 32:21"]
    listed = f"- [A]({gc('a')})\n- [B](https://speeches.byu.edu/talks/x/b/) why"
    for heading in ("## More on this\n\n", "**More on this**\n\n", "More on this:\n\n", "_More on this_\n\n", "- **More on this:** ", "Body. **More on this:** ", "Body. More on this: "):
        answer = f"I can say more on this. [A]({gc('a')}&id=p1#p1).\n\n{heading}{listed}"
        assert yardstick.in_answer(answer, wanted) == (1, 1), heading
    prose = f"More on this point, Elder X said: [B]({gc('b')}).\n\n**More on this**\n\n[C]({gc('c')})"
    assert yardstick.in_answer(prose, wanted) == (1, 1) and yardstick.in_answer(f"[B]({gc('b')}) and [C]({gc('c')})", wanted) == (2, 0)
    # A saved run keeps every answer, its cost and what it broke; one failed question doesn't lose the others
    runs = Path(tempfile.mkdtemp())
    def fake_ask(question):
        if "Isaiah 53" in question:
            raise RuntimeError("limit reached")
        return {"answer": f"I didn't find it: {question}", "calls": 4, "characters": 900, "seconds": 12.5, "returned": "tool text"}
    path = yardstick.run([1, 2], con, "words", fake_ask, runs, day, "| **Total** | 13 |")
    saved_run = json.loads(Path(path).read_text())
    assert [a["job"] for a in saved_run["answers"]] == [1] * 5 + [2] * 5, saved_run
    assert saved_run["must_finds"] == "| **Total** | 13 |"
    crypto, isaiah = (next(a for a in saved_run["answers"] if w in a["question"]) for w in ("cryptocurrency", "Isaiah 53"))
    assert crypto["rule_broken"] == [] and crypto["calls"] == 4 and crypto["returned"] == "tool text"
    assert isaiah["answer"] == "" and isaiah["failed"] == "limit reached" and "rule_broken" not in isaiah
    report = Path(path).with_suffix(".md").read_text()
    assert "Calendar rules passed: 1 of 1 (job 1: 1 of 1)" in report and "| **Total** | 13 |" in report and "9 of 10 questions answered" in report and "median 4 calls, 900 characters, 12.5 seconds" in report, report[:900]
    # A calendar question that got no answer still counts against the rules
    failed = yardstick.run([4], con, "words", lambda q: (_ for _ in ()).throw(RuntimeError("down")), runs, day, "")
    assert failed != path and "Calendar rules passed: 0 of 5" in Path(failed).with_suffix(".md").read_text()
    # The simple questions run when named, and are scored apart from the 25
    simple = yardstick.run(["simple"], con, "words", fake_ask, runs, day, "")
    simple_report = Path(simple).with_suffix(".md").read_text()
    assert [a["size"] for a in json.loads(Path(simple).read_text())["answers"]] == ["simple"] * 3 and simple.endswith("-jobs-simple.json")
    assert "Simple questions (scored apart): kept every answer rule in 0 of 3 (answers with an inexact quote: 0, a quote with no credit: 0, too long: 0)" in simple_report and "3 of 3 questions answered" in simple_report, simple_report[:900]
    # A run saved before #139 is scored again by today's checks, with no Claude call, into a new file beside it
    alma = "Help me study Alma 32. Who has taught from it, and how?"
    before = {"when": "then", "day": "2026-12-16", "model": "m", "commit": "c", "must_finds": "| x |", "answers": [
        {"job": 2, "question": alma, "answer": f"Short [x]({CH}general-conference/2020/10/57holland?lang=eng).", "answer_rules_broken": ["old rule"], "calls": 3, "characters": 10, "seconds": 20.0, "returned": ""},
        {"job": 1, "question": "What have Church leaders said about cryptocurrency?", "answer": "I didn't find it.", "answer_rules_broken": [], "calls": 2, "characters": 5, "seconds": 10.0, "returned": ""},
        {"job": 5, "question": "What stories have leaders told about forgiveness?", "answer": "> Not in the library at all here.\n\nSome words." + " more" * 900, "answer_rules_broken": [], "calls": 2, "characters": 5, "seconds": 10.0, "returned": ""}]}
    (runs / "before.json").write_text(json.dumps(before))
    again = yardstick.rescore(str(runs / "before.json"), con, "words")
    assert again.endswith("before-rescored.json") and json.loads((runs / "before.json").read_text()) == before
    redone = {a["question"]: a for a in json.loads(Path(again).read_text())["answers"]}
    assert redone[alma]["size"] == "deep" and redone[alma]["words"] == 2 and redone[alma]["answer_rules_broken"] == ["0 quotes from talks (rule: 2 to 8, more past 1,000 words)"]
    assert (redone[alma]["must_finds_used"], redone[alma]["must_finds_listed"], redone[alma]["must_finds_of"]) == (1, 0, 5)
    again_report = Path(again).with_suffix(".md").read_text()
    assert "Must-find talks in the answers: 1 used, 0 only listed under More on this, of 10" in again_report and "Length (median words, quotes left out): ordinary 453.5, deep 2" in again_report
    assert "Kept every answer rule (exact quotes, credits, length and quotes for its size): 1 of 3 (answers with an inexact quote: 1, a quote with no credit: 1, too long: 1)" in again_report, again_report[:1200]
    # Must-finds: top 10 when a 10-result call returns it, top 50 when only a 50-result call does; one printing of a talk is enough
    real = yardstick.QUESTIONS, yardstick.searched
    con.execute("INSERT INTO verses VALUES ('Joel 1:2', 'words', 'V', 'Joel', 1, 2, 'u', 'p2')")
    talks = [t[4:-1] for t in new]
    con.executemany("INSERT INTO verses VALUES (?, 'words', 'V', 'Joel', ?, ?, 'u', 'p')", [("Joel 2:3", 2, 3), ("Joel 3:1", 3, 1)])
    yardstick.QUESTIONS = [(2, "Q", "Joel 1", [("https://x.org/other", talks[0]), (talks[1],), (talks[2],), "Joel 1", "Joel 1:2", "Joel 2:3", "Joel 3:1"])]
    ids_of = [yardstick.talk_id(t) for t in talks]
    # related's cross-references and related verses (#125) are one call, whatever the depth
    # and so are the study result's passages (#126)
    yardstick.searched = lambda c, q, cites, depth: ({ids_of[0]}, set(), [], ["Joel 2:3"], ["Joel 3:1"], {ids_of[2]}) if depth == 10 else ({ids_of[0]}, {ids_of[1]}, ["Joel 1:1"], ["Joel 2:3"], ["Joel 3:1"], {ids_of[2]})
    scores = yardstick.must_finds(con)
    yardstick.QUESTIONS, yardstick.searched = real
    assert "| 2 | Q | 4 | 6 | 7 |" in scores and "| | **Total** | 4 | 6 | 7 |" in scores and f"- top 50 (cites): {ids_of[1]}" in scores and "- nowhere: Joel 1:2" in scores, scores
    assert f"- top 10 (study): {ids_of[2]}" in scores, scores
    assert "- top 10 (related cross-reference): Joel 2:3" in scores and "- top 10 (related verse): Joel 3:1" in scores, scores
    # related's answer read back as verses: a link's verses each count, a range's too
    assert yardstick.parallels(server.verse_parallels(vp, "1 Nephi 3:7")) == (
        ["1 Kings 17:11", "1 Kings 17:12", "1 Kings 17:13", "1 Kings 17:14", "1 Kings 17:15", "1 Nephi 17:3", "1 Nephi 17:50", "Alma 32"], [])
    assert yardstick.parallels("Give one verse") == ([], [])
    # The guard (#125): before cross-references are filtered out, how often related verses include one, and the one rule's bar
    assert yardstick.guard(vp, every=1) == ("Related-verse guard (must not get worse): 1 of 1 verses with cross-references (100%) have one among "
                                            "their related verses before those are filtered out."), yardstick.guard(vp, every=1)
    # Blind comparison: the page never says which answer is newer, the choice is recorded by run, and unanswered questions are left out
    def saved_as(name, word):
        p = runs / name
        p.write_text(json.dumps({"when": name, "answers": [{"job": 1, "question": "Q1", "answer": f"{word} one [t](https://x.org/a)"}, {"job": 1, "question": "Q2", "answer": f"{word} <two>"},
                                                          {"job": 2, "question": "Q3", "answer": "" if word == "alpha" else "beta three"}]}))
        return str(p)
    old, new = saved_as("old.json", "alpha"), saved_as("new.json", "beta")
    pages, picks = [], iter(["A", "same"])
    flips = iter([True, False])
    out = yardstick.compare(old, new, [], lambda question: next(picks), pages.append, lambda: next(flips), runs)
    page = pages[0]
    assert page.index("beta one") < page.index("alpha one") and page.index("alpha &lt;two&gt;") < page.index("beta &lt;two&gt;"), page
    assert not re.search(r"old|new|x\.org|Q3", page.split("<body>")[1]), page
    assert json.loads(Path(out).read_text())["choices"] == [{"question": "Q1", "better": "new"}, {"question": "Q2", "better": "same"}]


verse_layout_and_cost()
yardstick_checks()

saved = os.path.join(os.path.dirname(os.path.abspath(fetch.__file__)), "prophets.db")
if os.path.exists(saved):
    with closing(sqlite3.connect(f"file:{saved}?mode=ro", uri=True, timeout=10)) as db:  # read-only: an update may be writing
        stored: dict[str, list[str]] = {}
        for url, speaker, text in db.execute("SELECT url, speaker, text FROM passages WHERE url IN (SELECT url FROM reread) ORDER BY rowid"):
            if speaker == stored.setdefault(url, [speaker])[0]:  # a joint talk's copies match; compare the first
                stored[url].append(text)
        pages = db.execute("SELECT url, html FROM pages WHERE url IN (SELECT url FROM reread)").fetchall()
    problems, missing = [], []
    for url, blob in pages:
        reader = fetch._Paragraphs()
        reader.feed(zlib.decompress(blob).decode())
        if [t for _, t, _, _ in reader.found] != stored[url][1:]:
            problems.append(f"{url}: re-reading its saved page gives other paragraphs")
        unresolved = {m for *_, markers, _ in reader.found for m in markers} - set(reader.notes)
        if reader.notes and unresolved:  # usually a typo on the page (BYU sometimes drops a note), so a warning
            missing.append(f"{url}: {sorted(unresolved)}")
    assert not problems, f"{len(problems)} saved pages read wrong:\n" + "\n".join(problems)
    print(f"  checked {len(pages)} saved pages" + (f"; {len(missing)} have markers with no footnote:\n    " + "\n    ".join(missing) if missing else ""))

# README and docs/: every link and image in them that isn't a web address, and every link into the README from .github (the
# access-request workflow sends people to the ready-made copy's steps), lands on a file, and its #part on a heading
# (GitHub's slug: lowercase, punctuation dropped, spaces to hyphens) or an <a id>.
HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = ["README.md", *(f"docs/{f}" for f in sorted(os.listdir(os.path.join(HERE, "docs"))) if f.endswith(".md"))]
targets, links = {}, set()
for page in PAGES:
    body = open(os.path.join(HERE, page), encoding="utf-8").read()
    prose = re.sub(r"^ *```.*?^ *```", "", body, flags=re.S | re.M)  # a "## " line inside a code sample is not a heading
    targets[page] = {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", prose, re.M)}
    targets[page] |= set(re.findall(r'<a id="([^"]+)"', body))
    links |= {(page, to) for to in re.findall(r"\]\(([^)\s]+)\)", prose) + re.findall(r'(?:href|src)="([^"]+)"', prose) if not re.match(r"https?:", to)}
from_github = set()
for folder, _, files in os.walk(os.path.join(HERE, ".github")):
    for f in files:
        path = os.path.join(folder, f)
        from_github |= {(os.path.relpath(path, HERE), f"/README.md#{a}") for a in re.findall(r"prophets-mcp/?#([\w-]+)", open(path, encoding="utf-8").read())}
assert from_github, "no .github link into the README found: did the access-request workflow's link move?"
broken = []
for page, to in sorted(links | from_github):
    file, _, part = to.partition("#")
    file = os.path.normpath(file.lstrip("/") if file.startswith("/") else os.path.join(os.path.dirname(page), file)) if file else page
    if not os.path.exists(os.path.join(HERE, file)) or part and part not in targets.get(file, ()):
        broken.append(f"{page}: {to}")
assert not broken, "links in the README, docs/ or .github that land nowhere:\n" + "\n".join(broken)
linked = {os.path.normpath(os.path.join(os.path.dirname(p), to.partition("#")[0])) for p, to in links if p == "README.md"}
assert not (lost := set(PAGES[1:]) - linked), f"docs pages the README doesn't link to: {sorted(lost)}"
print("ok")
