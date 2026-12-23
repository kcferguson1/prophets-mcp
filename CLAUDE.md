## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues (kcferguson1/prophets-mcp), managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## README and docs/

`README.md` is the front page: it shows Church members who study, teach or give talks what this does and gets them started. The details live in `docs/`: `whats-inside.md` (sources, speakers, counts), `using-it.md` (tools, search, updates), `muse.md` and `developers.md` (how it works, commands, tests).

Update the page a change belongs to in the same pull request as any change a reader would notice: a source, tool, speaker group, command or setup step added, removed or changed, or a count, size or behaviour a page states. Change the README only when what it says is no longer true.

- Write for a 5th grader: short sentences, everyday words, each technical term explained the first time. Warm, calm and reverent; no hype.
- Keep the README under about 1,200 words, in this order: headline and the unofficial line · See it work · Why use it · What you can ask · Get started (one main path: one speaker's talks first, then the library builds itself; the ready-made copy is a folded note) · What's in the library · Good to know · Learn more.
- Every example question in the README must be one you have asked, with a good answer. Every quote on it is a full paragraph, exact.
- Say only what is true of the AI app too: it can still shorten a quote, and it sees the user's questions.
- Take every number (badges, tables, counts, sizes) from `prophets.db` read-only, never from an estimate.
Done when every number you touched matches the database and `uv run test_prophets.py` passes (it checks every link in the README and `docs/`).
