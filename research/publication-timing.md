# Where and how soon the Church publishes new content

Research for [#102](https://github.com/kcferguson1/prophets-mcp/issues/102) (map [#98](https://github.com/kcferguson1/prophets-mcp/issues/98)).
Question: for each kind of new content the collection takes in, where does the text first appear, how soon after it is
given, and is there a feed, index or date stamp that shows something is new or changed without reading every page?
Sources read 2026-12-21.

**Short answer:** nothing on churchofjesuschrist.org tells you cheaply that a page is new or changed: no RSS feed for
Gospel Library, no `Last-Modified` or `ETag` on its pages, the old content API is gone (404), and the sitemaps are huge
(about 14.6 MB per file, 7 English files) with `lastmod` dates rewritten in bulk. What *does* work is that every kind
of content has **one small listing page that shows new items as links**, and `fetch.py` already reads most of them. A
daily check that reads only those listings (plus one BYU API call and the Handbook's "Summary of Recent Updates") is
**about 15 requests and under half a minute**, against today's weekly run of **about 400 requests and 6–9 minutes**.
Most of today's requests (about 200 speaker pages, 40 Handbook chapters, about 80 magazine year listings) re-read pages
that almost never change. **General Conference text does not exist during conference weekend**: the Church posts each
session as video (with an English caption file) during the weekend, and the text of each talk two to four days later
(Tuesday 6 October for the 3–4 October 2026 conference). "Within hours" on conference weekend is possible only from the
session caption files, whose timing I could not observe.

## Method and sources

- **Code:** `fetch.py` on `main` (0c23ffc): `get`, `page`, `walk`, `recent`, `conference`, `conference_tocs`,
  `broadcasts`, `magazines`, `byu`, `speech`, `come_follow_me`, `update_handbook`, `main`; `server.py` lines 831–856
  (when the update runs).
- **Database** (read-only, `sqlite3 -readonly`): `added` (3,330 rows; first row 2026-11-08), `seen` and `passages`.
  `added.at` is `CURRENT_TIMESTAMP`, so UTC.
- **Logs** in the main checkout: `prophets-update.log` (runs 2026-11-08 to 2026-12-16) and `fetch-2026-12-*.log`.
- **Web, about 28 requests in all**, with `curl`, a generic user agent ("research-client"), 1–2 s between requests, plus
  WebFetch for four Newsroom pages and the terms:
  - churchofjesuschrist.org: `robots.txt`; the English sitemap index and `sitemap_1.xml`; `/study/general-conference`,
    the October 2026 table of contents, its Saturday morning session page and that video's caption file; one talk
    (`2026/10/15sikahema`); the old content API for that talk; `/study/magazines/liahona`;
    `/study/videos-and-images/broadcasts-and-devotionals`; the Handbook's `summary-of-recent-updates`;
    `/legal/terms-of-use`; `/learn/mobile-applications/gospel-library-faq`.
  - newsroom.churchofjesuschrist.org: `/rss`; "English Text of October 2026 General Conference Talks Now in Gospel
    Library" (6 Oct 2026); "April 2026 General Conference Talks Now in Gospel Library" (7 Apr 2026); "English Text of
    October 2025 …" (8 Oct 2025); "2027 Curriculum for Latter-day Saints Is the New Testament" (31 Jul 2026); search
    results for the 2026 Christmas devotional (aired 6 Dec 2026).
  - speeches.byu.edu: `robots.txt`, `/feed/`, the home page footer, and two calls to `/wp-json/wp/v2/speech`.

## Summary table

| Kind | Where the text first appears | How soon after it is given | Cheapest "is there something new?" signal | Daily cost |
|---|---|---|---|---|
| General Conference | Gospel Library: `/study/general-conference/{yyyy}/{mm}` table of contents, then one page per talk | **Weekend:** session pages with video and an English caption file (`.vtt`), no talk text. **Text:** Tue–Wed after (6 Oct for 3–4 Oct 2026; 7 Apr for 4–5 Apr 2026; 8 Oct for 4–5 Oct 2025). Spanish, Portuguese, French on the Friday | Talk links appearing on that conference's table of contents (1 page, ~40 KB) | 1 request; hourly on conference weekend if captions are wanted |
| Liahona, For the Strength of Youth | Gospel Library issue pages `/study/liahona/{yyyy}/{mm}`, `/study/ftsoy/{yyyy}/{mm}` | Issues are online **about two months before their cover month** (Feb 2027 issue collected 8 Dec 2026). Digital-only articles can join an issue later | A new issue link on `/study/magazines/liahona` (lists this year and next year's issues directly) and the FSY root; then the 2–4 newest issue tables of contents | ~6 requests |
| Broadcasts and devotionals | Gospel Library `/study/broadcasts/{series}/{yyyy}/{mm}/…`, listed under `/study/videos-and-images/broadcasts-and-devotionals` (7 categories) | Christmas devotional aired 6 Dec 2026 (evening, MT); its text was collected 8 Dec 18:21 UTC, so up within ~44 h. The real first-appearance time is unknown | New event link under the 7 category listings; the Newsroom RSS (25 latest news articles) announces broadcasts but does not link the text | ~8 requests |
| BYU speeches | speeches.byu.edu (WordPress) | API `date` is the day of the speech at about noon (Gong, 8 Dec 2026, `12:07:23`; Farnes, 1 Dec, `12:54:30`), `modified` days later. Whether the full text was there at noon is not shown | **One call** to `/wp-json/wp/v2/speech?modified_after=…` (or newest by `date`); the speaker's slug is in each `link` | 1 request |
| General Handbook | Gospel Library `/study/manual/general-handbook/{chapter}` | In batches; the summary page shows one batch, headed "October 2026" | `/study/manual/general-handbook/summary-of-recent-updates` (one page, ~40 KB): a new month heading means a new batch | 1 request; the 39 chapters only when it changed |
| Come, Follow Me | Gospel Library `/study/manual/come-follow-me-for-home-and-church-…-{year}` | A whole year's manual at once, months ahead: 2027 announced 31 Jul 2026, print orders from 15 Nov 2026 | None needed daily: the manual does not change through the year, and a new year's manual needs a code change (`COME_FOLLOW_ME`) anyway | 0 (a monthly look at `/study/come-follow-me` would spot 2028) |

## 1. How `fetch.py` finds new content today

- **When it runs.** `server.py` checks at startup and once a day; it starts a full update only when the last finished
  full run (`prophets.checked`) is more than a week old (lines 831–856). So new content lands **up to 7 days** after it
  appears, and only while a client has the server open.
- **`seen`** holds every listing and item URI already handled (3,138 magazine URIs, 226 conference keys, 223 broadcast
  URIs, 148 BYU URLs, plus manuals and scripture chapters). A listing or item is skipped once in `seen`.
- **`recent()`** keeps anything dated in the last two months out of `seen` until something is saved from it, because
  "a devotional posted as video gets its transcript later; digital-only articles join an issue late". Recent conference
  tables, broadcast events and magazine issues are therefore read again every run.
- **`added`** records each saved item with its own `date` and the time it was saved (`at`, UTC).
- **`reread`** marks talks re-read once for footnotes and citations; it is not part of finding new content.
- **Requests per weekly run (estimate from the code, not counted):**

  | Step | Requests | Why |
  |---|---|---|
  | Scripture tables of contents | 5 | one per volume, every run |
  | 37 roster speakers × (conference page + BYU page) | 74 | every run |
  | Conference tables 1971–2026 | 0–3 | only the recent or unread ones |
  | Broadcasts `walk()` | ~10–20 | root, categories, recent events |
  | Magazines `walk()` | ~80 | every year listing under 3 roots (Ensign alone has 50), plus recent issues |
  | Essays, Saints, Bible Dictionary, Come, Follow Me, Teachings | 27 | their listing pages, every run |
  | General Handbook | 40 | contents page and all 39 chapters, every run |
  | BYU pages of other conference speakers | ~160 | conference speakers since April 2021 not on the 37-name roster |
  | **Total** | **~400** | at ~0.3 s pause + ~0.7–1.5 s per page |

- **Time.** The 21 Dec run started 12:36:42 UTC and its log was last written at 12:43 UTC: about **6½ minutes** with 3
  new items and 31 meanings. The run before it (43 new items, 1,634 meanings) took about 9 minutes.

## 2. What the `added` table shows about lag

The table starts on 2026-11-08 (the first logged run) and 3,165 of its 3,330 rows are dated before September 2026 (back-fill of old content), so it
holds **few real arrival times**. The ones that are real:

| Item | Its date | Saved (UTC) | What it shows |
|---|---|---|---|
| Liahona and FSY, January 2027 issue | 2027-01 | 2026-11-08 13:09 | online ≥ 8 weeks before the cover month (first run, so maybe earlier) |
| Liahona and FSY, February 2027 issue | 2027-02 | 2026-12-08 18:21 | same: about 8 weeks early |
| Worldwide devotional for young adults, "Be a Light" (Cook) | 2026-11 | 2026-11-15 17:50 | the delivery date is not stored, so lag unknown |
| First Presidency Christmas devotional (3 talks) | 2026-11 | 2026-12-08 18:21 | aired 6 Dec 2026 6 p.m. MST; text up within ~44 h. **Its date is wrong**: `record()` takes the month from the URI (`/christmas-devotional/2026/11/…`), but it aired in December |
| BYU, Gong, "Covenant Belonging" | 2026-12-08 | 2026-12-15 22:04 | 7 days: the weekly cadence, not the site |
| October 2026 General Conference (37 talks) | 2026-10 | 2026-11-08 | first run only; the Newsroom says the text was up on 6 Oct |

So today's lag is set by the weekly schedule, not by the Church: the sites are ahead of the collection by days.

## 3. General Conference

- **Weekend: video only.** The October 2026 table of contents lists a page per session (`saturday-morning-session`, …)
  between the talks. The Saturday morning session page holds a 1:56:24 video and 118 characters of text; no talk text.
  Its video comes with an **English WebVTT caption file** (`binary-lookup.churchofjesuschrist.org/v1/assets/{id}/default/default.vtt`,
  redirecting to `assets.churchofjesuschrist.org`), 158 KB and 1,577 cues of the spoken words:
  ```
  00:00:11.675 --> 00:00:18.048 align:center line:79%
  this is the Saturday morning session
  of the 196th Semiannual General Conference
  ```
- **Text: two to four days later.** The Gospel Library FAQ: "individual general conference talks become available a few
  days after the full sessions". The Newsroom's own notices: "The English text and video of each talk delivered during
  the October 2026 general conference" are "now available in Gospel Library, both online and in the app" (6 Oct 2026;
  talks given 3–4 Oct); "Spanish, Portuguese and French versions will be available on Friday, October 9". April 2026:
  notice dated 7 Apr (talks 4–5 Apr), other languages 10 Apr. October 2025: notice dated 8 Oct (talks 4–5 Oct).
- **Liahona:** the talks are also printed in the conference issue ("Read the talks in November issue of the Liahona").
  `magazine_articles()` already skips those reprints.
- **Date stamps:** the talk page's JSON-LD has `"datePublished":"2026-10-03T00:00:00.000Z"`: the session day, not when the
  text went up. No `dateModified`, no `Last-Modified`, no `ETag`.
- **Cheapest check:** the current conference's table of contents (1 request, ~40 KB). Before the text is posted it
  shows session pages; afterwards it shows the talk links. `conference_tocs()` already reads it and saves every
  speaker's talk from April 2021 on, so the 37 per-speaker conference pages add nothing for a *new* conference.

## 4. Liahona and For the Strength of Youth

- `/study/magazines/liahona` lists the year listings up to 2025, then this year's and next year's issues directly; on
  21 Dec 2026 it listed every 2026 issue, `2027/01` and `2027/02`. A new issue is a new link on that one page.
- `recent()` re-reads the issue tables of contents of the last two months because digital-only articles are added
  late; that remains needed (2–4 issues per magazine).
- **Cheapest check:** 2 root listings + the 2–4 newest issue tables per magazine, about 6 requests. Daily is more than
  needed: issues arrive about two months early.

## 5. Broadcasts and devotionals

- `/study/videos-and-images/broadcasts-and-devotionals` links 7 categories: BYU Women's Conference, Christmas
  devotionals, devotionals for young adults, messages from President Oaks, Relief Society devotionals, RootsTech and
  youth events. Talks themselves sit under `/study/broadcasts/{series}/{yyyy}/{mm}/…`.
- The Newsroom RSS feed (`newsroom.churchofjesuschrist.org/rss`, "the 25 latest news articles", newest 20 Dec 2026)
  announces broadcasts before and after, so it tells *when* to look, but it does not link the Gospel Library text.
- **Cheapest check:** the root and its 7 categories, about 8 requests (more if a category has year sub-listings; not
  checked).

## 6. BYU speeches

- `robots.txt`: `User-agent: *` / `Disallow:` (nothing disallowed for pages; PDFs and one speaker are). The footer says
  "© 2026 All rights reserved."; I found no terms of use page linked from the home page.
- `/feed/` is valid RSS but **has no items** (755 bytes).
- **The WordPress API is the signal.** `GET /wp-json/wp/v2/speech?per_page=5&_fields=date,modified,link,title` returned
  the five newest (header `x-wp-total: 2553`), e.g.
  `{"date":"2026-12-08T12:07:23","modified":"2026-12-11T12:44:12","link":"https://speeches.byu.edu/talks/gerrit-w-gong/…"}`.
  `?modified_after=2026-12-10T00:00:00&orderby=modified` worked and returned 20 records, including old speeches
  edited recently (1965, 1974, 2005), so it also catches corrections.
- The speaker's slug is the first part of each `link`, so one call can be matched against all ~200 speakers that
  `fetch.py` follows, replacing ~200 speaker-page requests.
- **Cheapest check:** 1 request per day.

## 7. General Handbook

- `/study/manual/general-handbook/summary-of-recent-updates` holds one batch, headed **"October 2026"**, listing the
  changed sections chapter by chapter (e.g. "5.2.4. Coordinating Council (section deleted …)"). Its JSON-LD says
  `"datePublished":"2026-08-01…"`, so the date stamp lags the content and cannot be trusted.
- The 39 chapters entered the collection on 18 Dec 2026, so `added` has no evidence of how soon a batch appears after
  it is announced.
- **Cheapest check:** read that page daily (1 request) and compare its text with the last copy; re-read the 39
  chapters only when it changes. Keep an occasional full read (say monthly) as a backstop, since I could not confirm
  that every wording change is listed there.

## 8. Come, Follow Me

- The 2027 manual (New Testament) was announced on 31 Jul 2026 and was already online; print copies could be ordered
  from 15 Nov 2026 (Newsroom). Lessons are published as a whole manual, not week by week.
- `fetch.py` reads a fixed list of four manuals (`COME_FOLLOW_ME`, 2024–2027), so a 2028 manual needs a code change.
- **Cheapest check:** none daily. A monthly look at `/study/come-follow-me` would show a new manual.

## 9. Feeds, sitemaps and APIs that do *not* help

- **Content API:** `/study/api/v3/language-pages/type/content?lang=eng&uri=/general-conference/2026/10/15sikahema`
  returns **404** (a Next.js error page), matching `fetch.py`'s note that the page API was retired (#21). The pages are
  now server-rendered by Next.js; I found no other API that the page calls for its text.
- **Sitemaps:** `robots.txt` lists one sitemap index per language. The English index is 1.3 KB with 7 files whose
  `lastmod` was minutes old (regenerated through the day). `sitemap_1.xml` alone is **14.6 MB and took 69 s**, holding
  8,811 URLs in no order (each with ~10 language alternates). Of 8,776 `lastmod` values, 4,916 fall on 18–19 Dec 2026,
  including a 1986 conference talk: dates were rewritten in bulk (the December 2026 redesign), so `lastmod` does not
  mean "the text changed". It did not contain any 2026 conference talk. Reading all 7 daily would be ~100 MB.
- **HTTP headers:** Church pages send no `Last-Modified` or `ETag`, so a conditional request cannot save anything.
  They do send `cache-control: public, max-age=3600, s-maxage=86300…` and were served "Hit from cloudfront".
- **RSS:** no feed for Gospel Library; the Newsroom feed covers news only; the BYU feed is empty.

## 10. Terms of use and robots.txt

- **churchofjesuschrist.org** `robots.txt` (`User-agent: *`) disallows only search, feedback, a retired handbook and some
  query parameters; `/study/` pages are allowed for crawlers.
- The **terms of use** ("Updated 2021-04-13") say you may not "use any robot, spider, or other automatic device,
  process, or means to access this site for any purpose", including monitoring or copying, and that any use beyond
  viewing, downloading and printing "for your own personal, noncommercial use" is "not permitted without our prior
  written permission". This applies to the weekly run already (as noted in map #98); a daily check of ~15 pages is
  fewer automated requests per week (~105) than today's weekly run (~400), but it is still automatic access.
- **speeches.byu.edu** `robots.txt` allows everything but PDFs; no terms page found.

## 11. Cheapest reliable daily check, compared with today

| Kind | Daily check | Requests | Today (weekly) |
|---|---|---|---|
| General Conference | current conference table of contents | 1 | 37 speaker pages + 0–3 tables |
| Liahona, FSY | 2 roots + newest 2–4 issue tables | ~6 | ~80 (every year listing) |
| Broadcasts | root + 7 categories | ~8 | ~10–20 |
| BYU | `wp-json/wp/v2/speech?modified_after=…` | 1 | ~200 speaker pages |
| General Handbook | summary of recent updates | 1 | 40 |
| Come, Follow Me | none (monthly listing) | 0 | 4 |
| **Total** | | **~17, about 20–30 s** | **~400, 6–9 min** |

Items found new are then read as today (one page each, plus one BYU footnote page when a speech has notes). The
static sources (scriptures, Saints, Bible Dictionary, Teachings, Jesus the Christ, proclamations, essays) need no daily
check at all.

**Conference weekend:** the text cannot land within hours, because the Church does not publish it until Tuesday or
Wednesday. Two options: (a) poll the conference table of contents every hour or two from Saturday morning to Wednesday
(1 request each, ~50 requests) and save the talks within an hour or two of the text going up; (b) also read each
session's caption file as it appears (1 page + 1 `.vtt` per session, 5 sessions) for searchable spoken words during the
weekend, to be replaced by the published text. Option (b) raises questions this research does not settle: captions are
the spoken words, not the edited text, and they come per session, not per talk.

## Could not verify

- **When session pages and caption files appear during conference weekend** (during the session, or hours after),
  and whether a talk's text is ever posted before Tuesday. Only observable at the April 2027 conference.
- **Whether CloudFront serves listing pages up to a day stale.** The pages allow edge caching for ~24 h
  (`s-maxage=86300`); the Church may purge the cache on publishing. If it does not, an hourly or daily check could
  see a listing up to a day late.
- **When BYU speech text (not just the record) first appears.** The API `date` is noon on the day of the speech; the
  text may arrive with it or later.
- **When broadcast text appears** relative to the event; the Christmas devotional shows only "within ~44 h".
- **Whether the Handbook summary lists every wording change.**
- **Request counts and times for today's run** are estimated from the code and log timestamps, not counted.
- **Broadcast category depth** (whether categories have year sub-listings) and the **Gospel Library app's own API**
  (the app checks "for content updates on a regular basis", per its FAQ) were not examined.
- An "older Church guide" promising English text "by the Wednesday after conference weekend", mentioned in a search
  summary, was not found or read.
