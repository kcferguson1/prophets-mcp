"""Yardstick baseline (#115): where today's search puts each approved must-find (#111), with no Claude call.
Run: uv run yardstick.py > report.md

Each question's own words go to search (talks) and search_scriptures (verses); a verse-study question also goes to
search with cites. A must-find is "top 10" when a 10-result call returns it, "top 50" when only a 50-result call does.
shortcut: the question's words are the only query, where Claude would rephrase and search several times, so this is a
floor for an answer's must-finds, not a measure of them; upgrade when the real yardstick replays an answer's tool calls."""

import re
import sqlite3

from fetch import DB
from server import search_passages, search_verses, talk_id, talk_link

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
    (2, 'What other scriptures teach the same thing as 1 Nephi 3:7?', '1 Nephi 3:7', [
        '1 Nephi 17:3',
        '1 Nephi 4:6',
        'Philippians 4:13',
        'Luke 1:37',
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
        ('https://www.churchofjesuschrist.org/study/general-conference/2012/04/the-merciful-obtain-mercy?lang=eng',),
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


def is_verse(ref: str, want: str) -> bool:
    return ref == want or (":" not in want and ref.startswith(want + ":"))


def returned(con: sqlite3.Connection, question: str, cites: str | None, depth: int) -> tuple[set[str], set[str], list[str]]:
    """Talk IDs from search, talk IDs from search with cites, and verse references from search_scriptures."""
    ids = lambda text: set(re.findall(r"^Talk ID: (.+)$", text, re.M))
    plain = ids(search_passages(con, question, None, depth))
    cited = ids(search_passages(con, question, None, depth, cites=cites)) if cites else set()
    return plain, cited, re.findall(r"^## (.+)$", search_verses(con, question, None, depth), re.M)


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    for _, question, _, wanted in QUESTIONS:  # a must-find the database lacks could never be found: fail loudly
        for want in wanted:
            if isinstance(want, tuple):
                assert any(con.execute("SELECT 1 FROM passages WHERE url = ?", (talk_link(talk_id(u)),)).fetchone() for u in want), (question, want)
            else:
                assert con.execute("SELECT 1 FROM verses WHERE ref = ? OR ref LIKE ?", (want, want + ":%")).fetchone(), (question, want)
    totals: dict[int, list[int]] = {}
    print("| Job | Question | Top 10 | Top 50 | Of |\n|---|---|---|---|---|")
    detail = []
    for job, question, cites, wanted in QUESTIONS:
        near, far = returned(con, question, cites, 10), returned(con, question, cites, 50)
        counts = {"top 10": 0, "top 50": 0, "nowhere": 0}
        detail.append(f"\n**{question}**")
        for want in wanted:
            def how(got) -> str:  # which call returned it: search, search with cites, search_scriptures
                if isinstance(want, tuple):
                    mine = {talk_id(u) for u in want}
                    return " and ".join(name for name, hit in (("search", got[0]), ("cites", got[1])) if mine & hit)
                return "search_scriptures" if any(is_verse(ref, want) for ref in got[2]) else ""
            place = "top 10" if how(near) else "top 50" if how(far) else "nowhere"
            counts[place] += 1
            via = how(near) or how(far)
            detail.append(f"- {place}{f' ({via})' if via else ''}: {' / '.join(talk_id(u) for u in want) if isinstance(want, tuple) else want}")
        in50 = counts["top 10"] + counts["top 50"]
        print(f"| {job} | {question} | {counts['top 10']} | {in50} | {len(wanted)} |")
        t = totals.setdefault(job, [0, 0, 0])
        t[0], t[1], t[2] = t[0] + counts["top 10"], t[1] + in50, t[2] + len(wanted)
    for job, (a, b, c) in totals.items():
        print(f"| {job} | **Job {job} total** | {a} | {b} | {c} |")
    a, b, c = (sum(t[i] for t in totals.values()) for i in range(3))
    print(f"| | **Total** | {a} | {b} | {c} |")
    print("\n".join(detail))


if __name__ == "__main__":
    main()
