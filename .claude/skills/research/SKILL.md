---
name: research
description: Research existing apps, competitors, clinical instruments, standards or vendors for Malasakit and save the findings as a dated note in docs/research/. Use when asked to "research", "look into", "compare" or "analyze" an app, product, company, questionnaire, standard or market, or to give insights on how others do something.
---

# Research for Malasakit

Produce a sourced, dated research note that a later session can rely on. Research only: no code changes unless the user asks for them separately.

## 1. Before searching
- Read `CLAUDE.md` and the relevant section of `docs/development/FEATURES.md`, so every comparison with Malasakit is checked against what the product actually does today. The code is the source of truth. If the notes and the code disagree, say so.
- Check `docs/research/` for an existing note on the topic. Update that note rather than starting a second one.

## 2. Gather
- Start with `WebSearch` in `standard` mode, several queries in one turn. Switch to `extended` only for niche or very recent facts, or when results are thin.
- Read the primary pages themselves (vendor site, pricing, features, security and support pages, app store listings), not only search snippets. Without a WebFetch tool, use the `web-fetch` agent, one per site, in parallel.
- A name can match several products. Confirm which product is meant: country, audience, domain. Record how you confirmed it.
- Prefer primary sources: vendor pages, official support articles, regulators, peer-reviewed papers. Review sites and competitor comparison pages are secondary. Label them as such.
- Never use the user's name, email, clinic or patient details in a search or fetch.

## 3. Judge the evidence
- Mark every vendor statement as a **vendor claim**, unless an independent source confirms it. Do this especially for adherence rates, user counts, ratings and certifications.
- Record conflicts, such as two prices or two library sizes, as conflicts. Don't pick one silently.
- Write prices with their currency, and say when the currency is unclear. Prices change, so date them.
- State plainly what you could **not** find. "Not found on the pages read" is a finding.
- Never invent a figure, a feature or a quote. Paraphrase; quote at most a few words.

## 4. Write the note
Save it as `docs/research/<topic>/<topic>-research.md`, in a new folder if needed. Use this layout:

```markdown
# <Topic>: research notes

**Status:** Research (YYYY-MM-DD). Nothing here is built unless a CHANGELOG entry says so.
**Scope:** <what was researched and why>
**Method:** <searches and pages read, date read; how ambiguous names were resolved>
**Related:** <links to other notes>

## Summary
<3 to 6 bullets: the main takeaways for Malasakit>

## <Item 1>
- **What it is / who it is for**
- **Key features**
- **Pricing**
- **Compliance and data**
- **Strengths** / **Weaknesses or gaps**
- **Insights for Malasakit:** what to adopt, what to avoid, where Malasakit already differs. Check each comparison against the code.
- **Not found / not verified**

## Comparison
<table across the items, only for facts that were found>

## Possible ideas for Malasakit (Proposed, not built)
<numbered, each tied to a finding>

## Sources
<every URL read, with the date read>
```

## 5. Record it
- Add a CHANGELOG entry, `Status: Proposed` (research is never `Implemented`), and link the note from any related note or FEATURES section.
- Write no credentials, `.env` values, patient data or personal details in any note.
- Tell the user which files were created or updated, and give the insights in the reply as well as in the file.
