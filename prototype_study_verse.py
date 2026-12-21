"""PROTOTYPE, throw away (wayfinder ticket #108): three shapes for one "study this verse" result, from real data.

    uv run prototype_study_verse.py "Mosiah 3:19" a|b|c

a = index (small: counts and one line per passage)   b = reader (few passages in full)   c = by phrase of the verse
Reads prophets.db read-only. Downloads the verse's chapter page once (footnotes aren't collected yet) into /tmp.
"""
import html, re, sqlite3, sys, tempfile
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

import fetch, server

ref, variant = sys.argv[1], sys.argv[2]
con = sqlite3.connect(f"file:{server.DB}?mode=ro", uri=True)
book, chapter, first, last, _ = server.parse_reference(con, ref)
vid, verse, vurl, vanchor = con.execute(
    "SELECT rowid, text, url, anchor FROM verses WHERE book=? AND CAST(chapter AS INTEGER)=? AND CAST(verse AS INTEGER)=?", (book, chapter, first)
).fetchone()
words = lambda t: re.findall(r"[a-z']+", t.lower().replace("’", "'"))
vwords = words(verse)
strip = lambda h: " ".join(html.unescape(re.sub(r"<[^>]+>", "", h)).split())


# --- who taught from it: every citing paragraph, with the longest run of the verse's words it quotes
_, _, shown, found = server.citing(con, ref)
urls = {u for u, _ in found}
numbers = server.paragraph_numbers(con, urls)
rows = con.execute(
    f"SELECT rowid, speaker, name, title, source, date, url, anchor, text FROM passages WHERE url IN ({','.join('?' * len(urls))})", list(urls)
).fetchall()
notes = server.footnotes(con, urls)
taught = []
for row in rows:
    key = (row[6], numbers[row[0]])
    if key not in found:
        continue
    pw = words(row[8])
    m = SequenceMatcher(None, vwords, pw, autojunk=False).find_longest_match()
    run = (m.a, m.a + m.size) if m.size >= 4 else None
    in_text = any(n is None for _, n in found[key])
    taught.append(dict(row=row, n=key[1], run=run, in_text=in_text, level=server.level(row[1]), year=int(row[5][:4])))
taught.sort(key=lambda t: (t["level"], not t["run"], -(t["run"][1] - t["run"][0]) if t["run"] else 0, -t["year"]))
phrase = lambda run: " ".join(verse.split()[run[0]:run[1]]).strip(",;:. ")  # the verse's own words (same word count as vwords)


def spread(items, k):
    """k passages: one per speaker, taking turns across decades so the picks span the years."""
    by, seen, out = {}, set(), []
    for t in items:
        by.setdefault(t["year"] // 10, []).append(t)
    while len(out) < k and any(by.values()):
        for d in sorted(by, reverse=True):
            while by[d]:
                t = by[d].pop(0)
                if t["row"][1] not in seen:
                    seen.add(t["row"][1]); out.append(t)
                    break
            if len(out) == k:
                break
    return out


def one_line(t):
    _, slug, name, title, source, date, url, anchor, text = t["row"]
    hit = phrase(t["run"]) if t["run"] else ""
    sentence = next((s for s in re.split(r"(?<=[.!?”])\s+", text) if hit and hit[:25].lower() in s.lower()), text)
    how = f'quotes "{hit[:60]}{"…" if len(hit) > 60 else ""}"' if hit else ("names it in the text" if t["in_text"] else "footnote only")
    return f'- {server.named(name)}, "{title}" ¶{t["n"]} ({date[:7]}) · Talk ID: {server.talk_id(url)} · {how}\n  {sentence[:240]}{"…" if len(sentence) > 240 else ""}'


def full(i, t):
    return server.passage_entry(i, t["row"], t["n"], notes, server.cites_line(book, chapter, found[t["row"][6], t["n"]]))


decades = Counter(f"{t['year'] // 10 * 10}s" for t in taught)
speakers = Counter(server.named(t["row"][2]) for t in taught)
SUMMARY = (
    f"{len(taught)} passages in {len(urls)} talks cite {shown}.\n"
    f"By decade: {' · '.join(f'{d} — {decades[d]}' for d in sorted(decades))}\n"
    f"Most often: {' · '.join(f'{s} — {c}' for s, c in speakers.most_common(8))}"
)

# --- Church-made links: the verse's footnotes, by kind (read live; the real thing would store them)
cache = Path(tempfile.gettempdir()) / ("prototype_" + re.sub(r"\W+", "_", vurl) + ".html")
if not cache.exists():
    cache.write_text(fetch.page(vurl.split("/study")[1].split("?")[0])["content"]["body"])
page = cache.read_text()
vhtml = re.search(rf'<p[^>]*id="p{first}".*?</p>', page, re.S)[0]
hung = {m[1]: strip(m[2]) for m in re.finditer(r'href="#note\d+_([a-z])".*?</sup>(.*?)</a>', vhtml, re.S)}
KINDS = {"cross-ref": "Cross-reference", "tg": "Topical Guide", "trn": "Translation", "or": "Or", "ie": "That is", "jst": "Joseph Smith Translation", "gs": "Guide to the Scriptures"}
church = []  # (letter, word it hangs on, kind, text, [verse refs it links])
for letter, body in re.findall(rf'<li[^>]*data-full-marker="{first}([a-z])".*?>(.*?)</li>', page, re.S):
    for kind, span in re.findall(r'<span[^>]*data-note-category="([\w-]+)"[^>]*>(.*?)</span>(?=\s*(?:<span|</p>))', body, re.S):
        links = [c for h in re.findall(r'href="([^"]+)"', span) if (c := fetch.cited("https://www.churchofjesuschrist.org" + html.unescape(h)))]
        church.append((letter, hung.get(letter, ""), KINDS.get(kind, kind), strip(span), links))


def verse_text(link):
    url, vs = link
    if not vs:
        return ""
    return " ".join(f"{v} {t}" for v, t in con.execute(
        f"SELECT CAST(verse AS INTEGER) v, text FROM verses WHERE url=? AND v IN ({','.join('?' * len(vs))}) ORDER BY v", [url, *vs]))


def church_block(texts=False, only=None):
    out = []
    for letter, word, kind, text, links in church:
        if only is not None and letter not in only:
            continue
        out.append(f'- {kind}, on "{word}" (footnote {first}{letter}): {text}')
        if texts and kind == "Cross-reference":
            out += [f"  > {verse_text(l)[:400]}" for l in links[:3] if verse_text(l)]
    return "\n".join(out)


# --- machine-found related verses: closest in meaning, skipping the chapter itself and anything the Church already links
ids, vectors = server.meanings(con, "verses")
q = vectors[np.where(ids == vid)[0][0]].astype(np.float32)
scores = (vectors.astype(np.float32) @ q) / (np.linalg.norm(vectors.astype(np.float32), axis=1) * np.linalg.norm(q))
linked = {(u, v) for *_, links in church for u, vs in links for v in vs}
related = []
for i in np.argsort(-scores)[:60]:
    r, t, u, v = con.execute("SELECT ref, text, url, CAST(verse AS INTEGER) FROM verses WHERE rowid=?", (int(ids[i]),)).fetchone()
    if u != vurl and (u, v) not in linked:
        related.append((r, t, float(scores[i])))
    if len(related) == 5:
        break
related_block = lambda texts: "\n".join(f"- {r} (closeness {s:.2f})" + (f"\n  > {t}" if texts else "") for r, t, s in related)

HEAD = f"## {book} {chapter}:{first}\nSource: {server.anchored(vurl, vanchor)}\n\n{first} {verse}"

if variant == "a":  # INDEX: everything named, almost nothing quoted; Claude follows up with get_talk
    quoted = Counter(phrase(t["run"]) for t in taught if t["run"]).most_common(6)
    out = [HEAD, "### Church-made links (footnotes)\n" + church_block(), "### Related verses (machine-found)\n" + related_block(False),
           "### Who taught from it\n" + SUMMARY + "\nPhrases quoted most: " + " · ".join(f'"{p}" — {c}' for p, c in quoted),
           "### Passages (one line each; read any with get_talk)\n" + "\n".join(one_line(t) for t in spread(taught, 12))]
elif variant == "b":  # READER: six passages in full, parallels with their text; one call can carry an answer
    out = [HEAD, "### Church-made links (footnotes)\n" + church_block(texts=True), "### Related verses (machine-found)\n" + related_block(True),
           "### Who taught from it\n" + SUMMARY, *(full(i, t) for i, t in enumerate(spread(taught, 6), 1)),
           f'For the other {len(taught) - 6} passages, call search with cites="{shown}".']
else:  # BY PHRASE: the verse cut at its commas; under each part, its footnotes and who quoted that part
    cuts, start = [], 0
    for part in re.split(r"(?<=[,;])\s", verse):
        n = len(words(part))
        if cuts and (n < 4 or cuts[-1][1] - cuts[-1][0] < 4):
            cuts[-1][1] += n
        else:
            cuts.append([start, start + n])
        start += n
    whole = [t for t in taught if t["run"] and t["run"][1] - t["run"][0] > 0.6 * len(vwords)]
    out, i = [HEAD, SUMMARY], 0
    for a, b in cuts:
        over = lambda t, c: min(c[1], t["run"][1]) - max(c[0], t["run"][0])
        mine = [t for t in taught if t["run"] and t not in whole and max(cuts, key=lambda c: over(t, c)) == [a, b]]  # each passage once
        text = phrase((a, b))
        letters = {l for l, w in hung.items() if w and w.lower() in text.lower()}
        block = f'### "{text}"\nQuoted by {len(mine)} passages' + (f', {min(t["year"] for t in mine)}–{max(t["year"] for t in mine)}' if mine else "")
        if church_block(only=letters):
            block += "\n" + church_block(texts=True, only=letters)
        out.append(block)
        for t in spread(mine, 1):
            i += 1
            out.append(full(i, t))
        out += [one_line(t) for t in spread(mine, 4)[1:]]
    rest = [t for t in taught if not t["run"]]
    out += [f"### The whole verse\nQuoted nearly in full by {len(whole)} passages; cited without quoting by {len(rest)}.",
            *(one_line(t) for t in spread(whole, 3)), "### Related verses (machine-found)\n" + related_block(True)]

text = "\n\n".join(out)
print(text + f"\n\n[prototype: variant {variant}, {len(text):,} characters]")
