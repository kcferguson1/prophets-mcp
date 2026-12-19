## Agent skills

### Issue tracker

Issues live in this repo's GitHub Issues (kcferguson1/prophets-mcp), managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## README

Update `README.md` in the same pull request as any change a reader would notice: a source, tool, speaker group, command or setup step added, removed or changed, or a count, size or behaviour the README states.

- Write for a 5th grader: short sentences, everyday words, each technical term explained the first time.
- Keep its order: What is this? · Get started (Option A, the ready-made library download, first; Option B, build it yourself) · Ask it things · Keeping it up to date · What's inside · Tools · How it works · FAQ · Who's included · For developers · Content and license. Put new material in the section it belongs to; technical detail goes under For developers.
- Take every number (badges, What's inside, speaker tables, sizes) from `prophets.db` read-only, never from an estimate.
- Keep `<a id="setting-up-on-another-computer">` on Step 3: the access-request workflow links to it.

Done when every number you touched matches the database and every `#link` in the README resolves to a heading or anchor.
