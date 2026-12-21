# Which Church-made links can be collected?

Research for issue #103 (map #98). Question: what links has the Church itself made between verses, topics and talks,
where do they live, what shape are they, how many are there, can `fetch.py` read them, and what do the site's terms say?

**Short answer:** the biggest and best source is the **footnotes on the verse pages themselves**: about two notes per
verse, each tagged by kind (`cross-ref`, `tg`, `jst`, `trn` …), with roughly 60,000–100,000 verse-to-verse links. They
sit in the same `<article>` that `fetch.page()` already downloads for every chapter, but `fetch.py` throws them away and
does not keep scripture pages in the `pages` table, so collecting them means downloading the 1,584 chapters once more.
The **Guide to the Scriptures** (957 entries) and the **JST appendix** (108 chapter pages) read the same way. The
**Topical Guide** (3,512 topics) and the **Triple Combination index** (3,059 entries) are complete on their pages but
not in the `<article>`: their text is in the Next.js page data (`self.__next_f.push`), so they need a small new reader.
The **Bible Dictionary's** scripture references are already collected as citations (22,669 rows from 1,120 entries).
For talks, the Church has a **General Conference by topic** index (312 topics, each listing talks back to 1971). The
site's terms forbid robots and copying "without our prior written permission", which applies to everything `fetch.py`
already does, not only to this.

## Method and sources

All evidence is first-party: pages on `www.churchofjesuschrist.org`, fetched with `curl`, a generic user agent and one
second between requests (39 requests in all), plus read-only queries on `prophets.db`
(`sqlite3 -readonly` and `file:…?mode=ro`). No crawl: every count of entries comes from one listing page, and every count
of links is from the samples below, scaled up where marked "estimate".

- **Verse pages (8 chapters, 362 verses):** Genesis 1, Isaiah 53, Matthew 5, John 3, 1 Nephi 3, Alma 32, D&C 76, Moses 1.
  These are well-known chapters, so they probably carry more notes than an average chapter: treat the estimates as an
  upper half.
- **Study helps:** the listing pages `/study/scriptures/{tg,gs,triple-index,jst}` and the study-helps index; entries
  `tg/faith`, `tg/aaron`, `tg/nature-earth`, `tg/introduction`, `gs/faith`, `gs/adversity`, `gs/introduction`,
  `triple-index/faith`, `triple-index/aaron-1`, `triple-index/introduction`, `jst/introduction`, `jst/jst-matt/7`,
  `bd/faith`, `bd/abraham-covenant-of`.
- **Talk indexes:** `/study/general-conference`, `/study/general-conference/topics` and three topic pages (`faith`,
  `abortion`, `accountability`); the May 2025 Liahona and November 2010 Ensign tables of contents and that Ensign's
  "Conference Story Index"; `/study/manual/gospel-topics` and `gospel-topics/faith-in-jesus-christ`.
- **Terms:** `/legal/terms-of-use` ("Updated 2021-04-13") and `/robots.txt`.
- **Database:** `pages`, `seen`, `verses`, `passages` and `citations`, and `fetch.cited()` run over the stored Bible
  Dictionary HTML (section 6).

## Summary table

| Source | Where | Entries | Links (sample → estimate) | `fetch.py` today | In `pages` now? |
|---|---|---|---|---|---|
| Verse footnotes | `/study/scriptures/{vol}/{book}/{ch}` | ~86,000 notes (estimate, 2.0 per verse) | ~100,000 verse links + ~61,000 TG links (estimate) | `page()` gets them; `scriptures()` drops them | **No** (0 chapters stored) |
| Topical Guide | `/study/scriptures/tg/{slug}` | 3,512 topics | 9–165 links per topic in 3 samples; not estimated | **No**: article body is empty; text is in page data | No |
| Guide to the Scriptures | `/study/scriptures/gs/{slug}` | 957 entries | 12–67 per entry in 2 samples | Yes, as `page()` + `read_talk()` | No |
| Triple Combination index | `/study/scriptures/triple-index/{slug}` | 3,059 entries | 9–165 per entry in 2 samples | **No**: same as TG | No |
| JST notes on verse pages | footnote kind `jst` | ~230 notes (estimate) | some link to the appendix | as verse footnotes | No |
| JST appendix | `/study/scriptures/jst/jst-{book}/{ch}` | 108 chapter pages | one "Compare" link per section (4 in Matt 7) | Yes, as `page()` | No |
| Bible Dictionary | `/study/scriptures/bd/{slug}` | 1,275 entries | 9,503 verse links → **22,669 citation rows, already collected** | Yes, done | **Yes** (1,275) |
| GC by topic | `/study/general-conference/topics/{slug}` | 312 topics | 11, 23 and 569 talks in 3 samples | Yes, as a listing (`page(uri, listing=True)`) | No |

## 1. Verse footnotes and cross-references

**Where:** every chapter page, `/study/scriptures/ot/gen/1?lang=eng`, the same URL `scriptures()` already reads.

**Shape.** A marker wraps the footnoted word in the verse; the note sits in a `<footer>` inside the same `<article>`:

```html
<p class="verse" data-aid="128421304" data-eng-ref="1:1" id="p1"><span class="verse-number">1 </span>In the
  <a class="study-note-ref" href="#note1_a"><sup class="marker" data-value="a" aria-label="a"></sup>beginning</a> …
…
<footer class="oXBNMG_wrapper inlineFootnotes"><ul class="oXBNMG_footnotes">
 <li data-full-marker="1b"><p data-aid="128421336" id="note1_b_p1"><span data-note-category="cross-ref">
   <a class="scripture-ref" href="/study/scriptures/bofm/mosiah/4?lang=eng&amp;id=p2#p2">Mosiah 4:2</a>; …
   <a class="scripture-ref" href="/study/scriptures/dc-testament/dc/76?lang=eng&amp;id=p20-p24#p24">76:24 (20–24)</a>; …</span></p></li>
 <li data-full-marker="1c"><p … id="note1_c_p1"><span data-note-category="trn"><small>HEB</small> shaped, fashioned, created; …</span>
   <span data-note-category="tg"><a class="scripture-ref" href="/study/scriptures/tg/creation?lang=eng"><small>TG</small> Creation</a>; …</span></p></li>
```
(Genesis 1)

- **Each note says what kind of link it is.** `data-note-category` values seen: `cross-ref` (other verses), `tg`
  (Topical Guide topics), `trn` (Hebrew/Greek, "HEB", "GR"), `or` (an alternate wording), `ie` (an explanation), `jst`
  (a JST change). One note can hold several kinds, one `<span>` each. This is exactly the "labelled by kind" the map's
  standing rules ask for.
- **Every marker has one note:** 740 markers and 740 notes in the 8 chapters; the note's `data-full-marker` ("1b") is the
  verse number plus the letter.
- **The verse range and the focus verse differ.** `76:24 (20–24)` links `id=p20-p24#p24`: the `id` holds the range to
  read, the `#fragment` the verse the note points at. Talk citations ignore the fragment (see
  [footnote-citation-markup](footnote-citation-markup.md)); here it carries meaning.
- The marker wraps a word (`beginning`), so a link can record which word of the verse it hangs on.

| Chapter | Verses | Notes | Verse links | TG links | Kinds |
|---|---|---|---|---|---|
| Genesis 1 | 31 | 56 | 84 | 37 | tg 29, cross-ref 36, trn 7 |
| Isaiah 53 | 12 | 41 | 33 | 37 | cross-ref 20, tg 26, trn 1, or 1 |
| Matthew 5 | 48 | 98 | 54 | 105 | tg 67, cross-ref 34, trn 13, ie 3, jst 4 |
| John 3 | 36 | 63 | 28 | 48 | tg 39, cross-ref 19, trn 4, jst 4, or 1 |
| 1 Nephi 3 | 31 | 34 | 50 | 19 | cross-ref 24, tg 14 |
| Alma 32 | 43 | 65 | 52 | 42 | cross-ref 34, tg 33 |
| D&C 76 | 119 | 262 | 370 | 164 | cross-ref 166, tg 132, ie 3 |
| Moses 1 | 42 | 121 | 194 | 77 | cross-ref 98, tg 60 |
| **All** | **362** | **740** | **865** | **529** | |

**Count (estimate):** 2.04 notes, 2.39 verse links and 1.46 TG links per verse; times 42,033 verses gives about 86,000
notes, 100,000 verse-to-verse links and 61,000 verse-to-TG links. The sample leans to famous chapters, so the true
numbers are likely lower; a range of 60,000–100,000 verse links is safer.

**Can `fetch.py` read it?** Half-way. `page()` returns the whole `<article>`, footer included (checked on Genesis 1), so
the download is already right. But `scriptures()` keeps only `<p id="pN">` verses, and the talk reader would not pick
these notes up either: `SKIP_P_IDS` skips ids starting with `note`, and `NOTE_ID` / `NOTE_REF` expect a number only
(`note3`), not `note1_a`. A new reader (or a widened one) is needed. Links match the `verses` table the same way talk
citations do (`fetch.cited()` already parses these hrefs).

**Already in `prophets.db`?** **No.** `pages` holds 5,297 rows: 1,275 Bible Dictionary entries, 3 proclamations, and
**no** standard-works chapter. The chapters are only marked in `seen`. Collecting the footnotes means downloading the
1,584 chapters again (929 OT, 260 NT, 239 BoM, 140 D&C, 16 PGP); keeping their HTML in `pages` per
[ADR 0001](../docs/adr/0001-keep-page-html-and-reread-talks.md) would avoid a second time. The sample pages weigh
190–550 KB each as served; the `<article>` alone is much smaller (Genesis 1: about 37 KB), but its compressed total was not measured.

## 2. Topical Guide

**Where:** `/study/scriptures/tg/{slug}`; the listing `/study/scriptures/tg` has **3,512** topics (plus an introduction).

**Shape.** The page's `<article data-uri="/scriptures/tg/faith">` has an **empty** `body-block`. The full entry is in the
Next.js page data as JSON-escaped HTML (`self.__next_f.push([1, "…"])`); decoded, it is:

```html
<nav class="index"><ul class="reference"><li><p class="title" … id="title2"><em>See also</em>
  <a class="scripture-ref" href="/scriptures/tg/assurance?lang=eng">Assurance</a>; …
  <a class="scripture-ref" href="/scriptures/bd/faith?lang=eng"><small>BD</small>&#xa0;Faith</a></p></li></ul></nav>
<nav class="index"><ul><li>
  <p class="entry" data-aid="128465442" id="p2">the just shall live by his <span class="key-word">faith</span>,
    <a class="scripture-ref" href="/scriptures/ot/hab/2?lang=eng&amp;id=p4#p4">Hab. 2:4</a>
    (<a class="scripture-ref" href="/scriptures/nt/rom/1?lang=eng&amp;id=p17#p17">Rom. 1:17</a>; …</p></li>
```
(TG "Faith")

- Each `p.entry` is one line: a short phrase from the verse with the keyword marked, then the verse link, sometimes with
  parallel verses in parentheses. A "See also" line links other topics and the Bible Dictionary.
- Hrefs lack the `/study` prefix (`/scriptures/ot/hab/2`); `fetch.SCRIPTURE_LINK` matches them anyway.
- Samples: Faith 137 entries, 165 links (TG 9, BD 1, verses 155); Nature, Earth 20 entries, 39 links; Aaron 0 entries
  (only "See also BD Aaron"). No estimate of the total: sizes vary too much for three samples.
- The introduction: "This Topical Guide, with selected concordance and index entries, is intended to help the reader
  find scriptures most often used in gospel classes and study … not intended to be comprehensive." © 2013, 2025.

**Can `fetch.py` read it?** **Not as is.** `page()` finds the article but it has no text, so `read_talk()` would find
nothing. A reader that decodes the `self.__next_f.push` strings and then applies the usual link parsing works (done this
way for this research). The page data also holds the body twice (330 `scripture-ref` occurrences for 165 links), so
take one copy. This page-data format is a Next.js internal, not a published API, and could change without notice.

## 3. Guide to the Scriptures

**Where:** `/study/scriptures/gs/{slug}`; the listing has **957** entries (plus an introduction).

**Shape.** Ordinary prose in the `<article>`, the same as the Bible Dictionary:

```html
<p data-aid="128375921" id="p2">Faith includes a hope for things which are not seen, but which are true
  (<a class="scripture-ref" href="/study/scriptures/nt/heb/11?lang=eng&amp;id=p1#p1">Heb. 11:1</a>;
   <a class="scripture-ref" href="/study/scriptures/bofm/alma/32?lang=eng&amp;id=p21#p21">Alma 32:21</a>; …).</p>
```
(GS "Faith": 50 paragraphs, 67 links: 63 verse, 4 GS "See also"; "Adversity": 10 paragraphs, 12 links.)

The introduction: it "defines selected doctrines, principles, people, and places … It also provides key scriptural
references for you to study for each topic."

**Can `fetch.py` read it?** **Yes**, exactly as `bible_dictionary()` does: listing → `page(uri)` → `read_talk()` →
`citations()`. Checked that the `<article>` holds the whole entry (50 of 50 paragraphs). Not in `pages` today.

## 4. Index to the Triple Combination

**Where:** `/study/scriptures/triple-index/{slug}`; the listing has **3,059** entries. Some names are split by person
(`aaron-1`, `aaron-2`).

**Shape:** the same as the Topical Guide (empty article body, entries in page data, `p.entry` lines, "See also" to other
index entries). It covers only the Book of Mormon, D&C and Pearl of Great Price ("This index of entries from the Book of
Mormon, the Doctrine and Covenants, and the Pearl of Great Price …"). Samples: Faith 123 entries, 165 links (80 BoM,
57 D&C, 4 PGP, 21 index "See also"); Aaron 1, 6 entries, 9 links.

**Can `fetch.py` read it?** **Not as is**; the same page-data reader as the Topical Guide would.

## 5. Joseph Smith Translation

Two places:

- **Notes on verse pages**, kind `jst`. Some quote the change as text; some link to the appendix:
  ```html
  <span data-note-category="jst"><a class="scripture-ref" href="/study/scriptures/jst/jst-matt/5?lang=eng&amp;id=p21#p21">
    <small>JST</small> Matt. 5:21 (Appendix)</a>.</span>
  <span data-note-category="jst"><small>JST</small> John 3:18 … Son of God, <em>which before was preached …</em></span>
  ```
  8 `jst` notes in the 8 chapters (all in Matthew 5 and John 3); about 230 across the Bible by that rate (a guess:
  they cluster in the Gospels and Genesis).
- **The appendix**, `/study/scriptures/jst/jst-{book}/{chapter}` (108 chapter pages, plus book pages and an
  introduction). Each section starts with a header that links the KJV verses it revises, then the JST verses:
  ```html
  <h2 … id="title1"><strong>JST, Matthew 7:1–2.</strong> Compare
    <a class="scripture-ref" href="/study/scriptures/nt/matt/7?lang=eng&amp;id=p1-p2#p1">Matthew 7:1–2</a></h2>
  <p class="study-intro" …>Judge not unrighteously.</p>
  <p class="verse" … id="p1"><span class="verse-number">1 </span><em>Now these are the words …</em></p>
  ```
  Matthew 7 has 4 sections. JST verses use the same `p.verse` / `id="pN"` markup as the standard works, so
  `scriptures()` would read them; `fetch.cited()` returns None for `/jst/` links on purpose today.

**Can `fetch.py` read it?** Yes for the appendix (it is in the `<article>`); the verse-page notes come with section 1.
There are no `verses` rows for JST text, so a JST → KJV link has no verse to land on unless JST verses are collected too.

## 6. Bible Dictionary: already collected

The Bible Dictionary is already a source (1,275 entries in `passages`, HTML in `pages`). Its scripture references are
already citations:

- Stored HTML (navigation removed) has 9,896 `scripture-ref` links: 9,503 into the standard works, 352 to other BD
  entries, 30 to the JST, 11 to the Bible chronology and harmony.
- `citations` holds **22,669 rows** from **1,120 entries** (704 of them whole-chapter). Running `fetch.cited()` over every
  link in the stored HTML gives 22,374 distinct (entry, chapter, verse) triples; 22,368 are in `citations`. The 6 missing
  are all in `bd/herod` (Matthew 2:3, 2:22, Luke 3:1 …), probably a link outside a paragraph the reader keeps; not checked
  further.
- Stored HTML equals the live page for the two entries compared (`faith`: 5 paragraphs, 18 links; `abraham-covenant-of`:
  4, 17).
- **Not captured:** the 352 BD → BD "see" links and the 30 BD → JST links. They are in the stored HTML, so they can be
  read without downloading anything.

Note: in the database these are *citations* (an entry pointing at verses), the same kind as a talk citing a verse, not
verse-to-verse links.

## 7. Topic and scripture indexes for General Conference

- **General Conference by topic**, Church-made and current. Listing `/study/general-conference/topics` (title "By
  Topic") links **312** topics. Each topic page lists talks as tiles:
  ```html
  <a href="/study/general-conference/2026/10/55lebethoa?lang=eng"><div class="eden-horizontal-tiles-media">…
   <span class="eden-text … eden-horizontal-tiles-body__meta--primary">Oct 2026</span>…
  ```
  `faith` lists 569 talks from 1971-04 to 2026-10, `accountability` 23, `abortion` 11. No paging markers ("page=",
  "Load more") were found on the faith page. Talk URLs are the same ones `passages` stores (1,447 conference talks in the
  collection; the 2026-10 talk above is one), so a topic → talk link joins directly. The Gospel Topics pages
  (`/study/manual/gospel-topics/…`, 296 links on the listing) point to these topic pages ("Messages from Church leaders")
  and to the Guide to the Scriptures, so the two share topic names in places.
  **Can `fetch.py` read it?** Yes: the tiles are in the server HTML, like the conference listings `conference()` reads.
- **Scripture index for conference: none found on the Church's site.** Nothing on `/study/general-conference` or the
  May 2025 Liahona contents is an index of verses or topics. The talks' own scripture links are what the `citations`
  table already collects. (The Scripture Citation Index at BYU is not the Church's site and was not looked at.)
- **Conference Story Index** in older Ensign conference issues (`/study/ensign/2010/11/they-spoke-to-us/conference-story-index`):
  a table of speaker → one-line story summary → link to the talk. 23 links in that issue. It is an index of stories, not
  of topics or verses; only one issue was checked.

## 8. Terms of use and robots.txt

From [Terms of Use](https://www.churchofjesuschrist.org/legal/terms-of-use?lang=eng) ("Updated 2021-04-13"):

- "All material found at this site (including all content, visuals, audio, text, icons, displays, **databases**, …) is
  owned or licensed by us."
- You may "view, download, and print materials from this site for your own personal, noncommercial use".
- "You further agree not to: (i) use any robot, spider, or other automatic device, process, or means to access this site
  for any purpose, including, without limitation, for monitoring or copying any of the material on this site; (ii) use
  any manual process to monitor or copy any material on this site, or for any other purpose not expressly authorized in
  this Agreement, without our prior written permission."
- "Any other use … including any use by organizations or legal entities, is not permitted without our prior written
  permission." No commercial use.

[robots.txt](https://www.churchofjesuschrist.org/robots.txt) (`User-agent: *`) disallows `/scriptures/search`,
`/search`, one handbook and some query parameters (`&query=`, `&start=` …), but **none** of the paths above; no
`Crawl-delay`.

So: every source here is under the same terms as the talks and scriptures `fetch.py` already downloads. Personal,
noncommercial use is allowed; automated copying is, by the letter of the terms, not allowed without written permission.
Collecting these links does not change that position, but it adds about 9,000 requests once (1,584 chapters, 3,512 TG,
3,059 index, 957 GS, ~110 JST, 312 topics), so it is a larger version of the same question. This is a reading of the
text, not legal advice.

## Not verified

- **All link counts except the Bible Dictionary are samples or estimates.** Verse footnote totals are scaled from 8
  well-known chapters; Topical Guide, index and topic totals were not estimated at all. Exact numbers need the full read.
- **Other footnote kinds.** Only `cross-ref`, `tg`, `trn`, `or`, `ie`, `jst` were seen. Whether Bible pages also link
  the Bible Dictionary or the Guide to the Scriptures from footnotes, or use other kinds, was not checked.
- **Whether a Topical Guide page always holds the whole topic** (Faith's 137 entries were not compared with print).
- **Whether conference topic pages are complete.** No paging was seen and Faith reaches back to 1971, but a server cap
  was not ruled out, and who assigns talks to topics (and how often) is not stated on the pages.
- **The Next.js page data** is not a documented interface; its shape could change at any release.
- **Compressed size** of 1,584 chapter `<article>`s in `pages` was not measured.
- **The 6 missing Bible Dictionary citations** in `bd/herod` were not traced.
- **Older conference issues' indexes** (e.g. a topic index in some Ensign issues) beyond the one Story Index.
- Other Church data channels (the Gospel Library app's downloads, any API) were not looked at.

## Sample

| Page | Path | Notes / entries | Links |
|---|---|---|---|
| Verse page | `/scriptures/ot/gen/1` | 56 notes | 121 |
| Verse page | `/scriptures/ot/isa/53` | 41 | 70 |
| Verse page | `/scriptures/nt/matt/5` | 98 | 160 |
| Verse page | `/scriptures/nt/john/3` | 63 | 77 |
| Verse page | `/scriptures/bofm/1-ne/3` | 34 | 69 |
| Verse page | `/scriptures/bofm/alma/32` | 65 | 94 |
| Verse page | `/scriptures/dc-testament/dc/76` | 262 | 534 |
| Verse page | `/scriptures/pgp/moses/1` | 121 | 271 |
| Topical Guide | `/scriptures/tg/faith` | 137 | 165 |
| Topical Guide | `/scriptures/tg/nature-earth` | 20 | 39 |
| Topical Guide | `/scriptures/tg/aaron` | 0 | 1 |
| Guide to the Scriptures | `/scriptures/gs/faith` | 50 ¶ | 67 |
| Guide to the Scriptures | `/scriptures/gs/adversity` | 10 ¶ | 12 |
| Triple index | `/scriptures/triple-index/faith` | 123 | 165 |
| Triple index | `/scriptures/triple-index/aaron-1` | 6 | 9 |
| JST appendix | `/scriptures/jst/jst-matt/7` | 4 sections | 4 |
| Bible Dictionary | `/scriptures/bd/faith` | 5 ¶ | 18 |
| GC topic | `/general-conference/topics/faith` | 569 talks | 569 |
| GC topic | `/general-conference/topics/accountability` | 23 talks | 23 |
| GC topic | `/general-conference/topics/abortion` | 11 talks | 11 |
