# Outcome measures: client-approved library, analysis and plan

**Status (updated 2026-11-29):** all 26 approved measures are built and released, the 17 held ones on the client's direction without the rights holders' permission (see section 4, "Client decision 2026-11-29"). Earlier status (2026-11-26): Phase 1 **Implemented** (2026-11-23): the library uses the client's sections and Most Used, and RMDQ, PSEQ and the ÖMPSQ short form are in it. Pain VAS was **retired** (2026-11-26) because it is not on the approved list. Phase 2 **Implemented** (2026-11-26): option ids (E1), result bands (E6), Keele STarT Back and the ÖMPSQ short form band. The plan approved on 2026-11-26 is **Implemented** (Stages 1 to 4): 9 measures built, 17 held for permission, custom builder available (section 4).
**Feature:** [FEATURES.md → Outcome measures & anatomical charts](../FEATURES.md#outcome-measures--anatomical-charts)
**Source forms:** [docs/research/outcome-measures/source-forms/](../../research/outcome-measures/source-forms/README.md) (blank copies of approved measures only)
**Licences:** [licensing-inventory.md](../../research/outcome-measures/licensing-inventory.md) · **Earlier research:** [outcome-measures-research.md](../../research/outcome-measures/outcome-measures-research.md)

The client's approved list (section 1) decides which measures are built in. This note records that list, the analysis of the supplied forms of approved measures, the engine gaps, the build phases and the custom builder. It does not copy question wording; the source forms and the library JSON hold it.

Where a fact comes only from the form, it is marked *(form)*. Where it must come from the owner's manual or a published paper before it is built, it is marked **needs source**.

**History:** the first version of this note (2026-11-23) analysed ten owner-supplied forms and grouped them in four types (Pain, Screening, General musculoskeletal, Region-specific). That grouping and the analysis of NDI, DASH, HOOS, PROMIS Pain Interference 4a and FADI are **Superseded (2026-11-26)** by the client's decision and were removed from this note; see the 2026-11-23 and 2026-11-26 CHANGELOG entries.

---

## 1. Client decision: approved built-in library (received 2026-11-23, re-sent unchanged 2026-11-26)

### 1.1 Library sections (implemented in Phase 1)

The Outcomes tab lists measures in these sections, in this order (Manage → Clinical → Outcome Measures did too until it was removed, 2026-12-09). **Most Used** is a fixed list shown first in the Outcomes tab. Its measures also stay in their own section, and the Manage page marks them "Most Used" instead of listing them twice.

| Section | Approved measures | Status |
|---|---|---|
| **Most Used** | NPRS, PSFS, GROC, RMDQ, Keele STarT Back | All five in the library (PSFS released 2026-11-29, client decision) |
| **General Musculoskeletal** | PSFS, MSK-HQ, Pain Catastrophizing Scale (PCS), PSEQ, Central Sensitization Inventory (CSI), Örebro Musculoskeletal Pain Questionnaire (full), Örebro short form, NPRS, GROC | All in the library; PSFS, PCS, CSI and the full Örebro released 2026-11-29 (client decision) |
| **Spine → Lumbar** | RMDQ, Keele STarT Back, Bournemouth Back Questionnaire | RMDQ, STarT Back and Bournemouth in the library |
| **Spine → Cervical** | Bournemouth Neck Questionnaire | Built and released 2026-11-29 (client decision) |
| **Shoulder** | SPADI | Built and released 2026-11-29 (client decision) |
| **Elbow** | Patient-Rated Tennis Elbow Evaluation (PRTEE) | Built and released 2026-11-29 (client decision) |
| **Wrist & Hand** | Patient-Rated Wrist Evaluation (PRWE), Boston Carpal Tunnel Questionnaire (BCTQ) | Built and released 2026-11-29 (client decision) |
| **Hip** | VISA-G | Built and released 2026-11-29 (client decision) |
| **Knee** | Kujala Anterior Knee Pain Scale, VISA-P | Built and released 2026-11-29 (client decision) |
| **Foot & Ankle** | Foot and Ankle Ability Measure (FAAM), VISA-A | Built and released 2026-11-29 (client decision) |
| **Hamstring** | VISA-H | Built and released 2026-11-29 (client decision) |
| **Neurological & Balance** | Berg Balance Scale, Dynamic Gait Index (DGI), High-Level Mobility Assessment Tool (HiMAT) | HiMAT 2026-11-26; Berg and DGI built and released 2026-11-29 (client decision) |

How this is coded: `backend/apps/outcomes/catalogue.py` (since 2026-11-26 it also holds the whole list in the client's order, `APPROVED`). A definition's `category` is its section (`general_msk`, `shoulder`, `elbow`, `wrist_hand`, `hip`, `knee`, `foot_ankle`, `hamstring`, `neuro_balance`) or, for Spine, `lumbar` / `cervical`. Published definitions cannot change, so the older categories are read as aliases: `pain` (NPRS, VAS) is General Musculoskeletal and `back` (Bournemouth Back) is Lumbar. `MOST_USED` holds `NPRS`, `PSFS`, `GROC`, `RMDQ`, `STARTBACK`; the codes PSFS, GROC and STARTBACK are reserved for those measures. `RETIRED` holds `VAS_PAIN`.

### 1.2 Not included (client decision)

Not to be built in, because ownership, copyright, commercial licensing or permission requirements were identified: ODI, NDI, LEFS, DASH / QuickDASH, Oxford Shoulder Score, Oxford Hip Score, Oxford Knee Score, KOOS, HOOS. Malasakit would need permission, a licence or commercial-use rights from the rights holder first.

Measures that are on neither list are not built either. On 2026-11-26 the owner chose to remove from the project the supplied forms of NDI, DASH, HOOS, PROMIS Pain Interference 4a and FADI, and to retire Pain VAS.

### 1.3 Supplied forms of approved measures

| Measure | Section | State |
|---|---|---|
| RMDQ | Most Used, Lumbar | **In the library** (Phase 1) |
| PSEQ | General MSK | **In the library** (Phase 1) |
| ÖMPSQ short form | General MSK | **In the library** (Phase 1); "above 50" band added (Phase 2, 2026-11-26) |
| Keele STarT Back | Most Used, Lumbar | **In the library** (Phase 2, 2026-11-26) |
| MSK-HQ | General MSK | **In the library** (2026-11-26; permission confirmed by the owner) |

---

## 2. Analysis of the supplied forms

#### Pain Self-Efficacy Questionnaire — `PSEQ` (in the library)
- **Form:** 1 page, "Nicholas (1989)" *(form)*. The PDF is a **scanned image**; the wording was typed by hand and must be proof-read against it.
- **Items:** 10 statements about confidence "at present, despite the pain", each 0 (not at all confident) to 6 (completely confident) *(form)*.
- **Score:** sum, 0 to 60, **higher is better** (Nicholas 2007, confirmed by secondary sources; the paper itself was not read).
- **Missing answers:** **needs source**. Every item is required.
- **Licence:** D (no licence statement on the form; not checked at the source).

#### Örebro Musculoskeletal Pain Screening Questionnaire, short form — `OMPSQ_SF` (in the library)
- **Form:** 2 pages, © State Insurance Regulatory Authority (NSW) SIRA33615 1222; cites Linton, Nicholas & MacDonald, Spine 2011 *(form)*.
- **Items:** item 1 is pain duration in 10 ranges scored 1 to 10; items 2 to 10 are 0 to 10 scales; items 3, 4 and 8 score 10 minus the number circled *(form)*.
- **Score:** sum, 1 to 100, higher is worse. **Above 50** means a higher estimated risk of future work disability *(form)*. Shown as a band since 2026-11-26.
- **Missing answers:** **needs source**. Every item is required.
- **Form issue:** item 8's low anchor reads "Not chance"; kept as printed.
- **Licence:** D (SIRA's terms not read).

#### Roland-Morris Disability Questionnaire — `RMDQ` (in the library)
- **Form:** Word `.doc`, 1 page; Roland & Morris, Spine 1983 *(form)*.
- **Items:** 24 statements about "today"; the patient ticks each that applies *(form)*. On screen each is Yes / No.
- **Score:** number ticked, 0 to 24, higher is worse *(form)*.
- **Licence:** A (provisional). The form says it "may be adapted for use on-line or by telephone" *(form)*; still to confirm at the source.
- **Note:** 24 one-question pages are slow; a checklist page would suit it better (E9).

#### Keele STarT Back Screening Tool — `STARTBACK` (in the library, 2026-11-26)
- **Form:** 2 pages, © Keele University 01/08/07, funded by Arthritis Research UK; this print is also © State Insurance Regulatory Authority (NSW) *(form)*.
- **Items:** 9, recall "the last 2 weeks". Items 1 to 8: Disagree (0) / Agree (1). Item 9: 5 options; Not at all, Slightly and Moderately score 0, Very much and Extremely score 1 *(form)*.
- **Scores:** total of all 9 (0 to 9) and a psychosocial sub-score of items 5 to 9 (0 to 5) *(form)*.
- **Risk band** *(form, page 2)*: total 3 or less → **Low risk**. Total 4 or more → sub-score 3 or less is **Medium risk**, sub-score 4 or more is **High risk**.
- **Missing answers:** **needs source**. Every item is required.
- **Licence:** D. Keele's terms for this tool were not found on the pages read (2026-11-26); confirm before production use.
- **Engine fit:** item 9 uses option ids (E1); the risk group uses bands (E6). Both built.

#### Musculoskeletal Health Questionnaire — `MSK_HQ` (in the library, 2026-11-26)
- **Form:** 2 pages, © Oxford University Innovation Limited 2014, All Rights Reserved *(form)*.
- **Items:** 14, recall "the last 2 weeks", each with 5 options scored **4 down to 0** *(form)*. An extra physical-activity question (None to 7 days) is not scored *(form)*.
- **Score:** sum of items 1 to 14, 0 to 56, **higher is better** *(form)*.
- **Missing answers:** **needs source** (MSK-HQ user guide).
- **Licence:** B. Same rights holder as the excluded Oxford scores. The owner confirmed permission on 2026-11-26; the written permission is not in the repository. The supplied copy is watermarked "Sample".
- **Built:** `single_choice` 4 to 0; the activity question is optional and left out of `scoring.items`.

---

## 3. Engine gaps for the approved list (checked in code 2026-11-23)

As checked on 2026-11-23, before Phase 2, the engine supported item types `single_choice`, `yes_no`, `numeric`, `nrs`, `slider`; scoring methods `sum`, `mean`, `percent_of_max`, `external`; one `missing` rule per definition (`invalid` or `prorate_mean`); `reverse_items` on the total's items; subscales beside a total. `interpretation` and `mcid` were stored in the JSON but not used (`interpretation` is used since Phase 2; `mcid` is still not). Gaps for measures without a form are from general knowledge and must be confirmed against each form.

| Gap | Needed by | Proposed change |
|---|---|---|
| **E1** Options sharing a score — **Implemented 2026-11-26** | STarT Back item 9 | Each option gets its own `id`; the score `value` may repeat. Answers store the option id. Options without an id keep working as today. |
| **E2** "Not applicable" answer — **Implemented** 2026-11-27 (numeric, full Örebro) and 2026-11-29 (single choice, FAAM) | FAAM | Built: `not_applicable` on numeric questions (2026-11-27) and single-choice questions (2026-11-29, FAAM). |
| **E3** Per-subscale rules; subscales without a total | FAAM (ADL and Sports scored apart), possibly SPADI, BCTQ, PCS | `missing` and `reverse_items` per subscale; a definition may have subscales and no total. |
| **E5** Text items | PSFS | A short `text` item, never scored. PSFS: the patient names 3 to 5 activities and rates each 0 to 10, and each activity is tracked across visits. |
| **E6** Result bands — **Implemented 2026-11-26** | STarT Back, ÖMPSQ short form; later the builder's interpretation rules | Data-only rules, never formulas: ordered bands, each a list of conditions on the total or a subscale (min / max inclusive, above / below exclusive); the first match wins. The band is computed when saving and stored with the result, so history keeps the band it was given. Shown on the History card, answer sheet, print and email. Each band cites its source. |
| **E13** Tick-box questions — **Implemented 2026-11-27** | Full Örebro question 5 | Item type `multi_choice`: option ids, points added up, at least one when required. |
| **E9** Layout for long forms (the full Örebro was built one question a page without it) | RMDQ (24), CSI (25), ÖMPSQ full | Optional sections with headings; all of a section on one page; a checklist layout for RMDQ. |
| **E10** Branching questions | VISA-A (question 8 has three paths), possibly other VISA scales | Show a question only after a given earlier answer. |
| **E11** Weighted subscale totals | PRWE, PRTEE | Total = pain sum + half the function sum. Today a total can only add its items. |
| **E12** Clinician-performed tests | Berg, DGI, HiMAT | Scored by the clinician during a task. HiMAT converts times and distances to points through bands. Needs a "completed by clinician" mode and measured entries. |
| Negative scales | GROC | Usually −7 to +7 (to confirm). It rates change since a baseline, so the progress graph may not suit it. |

Saved results must never change. Every change is additive, and old results keep the definition version they were saved with.

---

## 4. Plan

### Current plan (approved 2026-11-26)

| Stage | Content | Status |
|---|---|---|
| 1 | Whole approved list in Manage and the Outcomes tab (search, preview, availability); MSK-HQ | **Implemented** 2026-11-26 |
| 2 | GROC (negative scale); PSFS | GROC **Implemented** 2026-11-26; PSFS **Implemented** 2026-11-29 (E5 text items) |
| 3a | PCS, CSI, full Örebro, Bournemouth Neck, SPADI (E3, E9) | **Implemented** 2026-11-29 (client decision); full Örebro released as 1.0.1 |
| 3b | BCTQ, Kujala, PRWE, PRTEE, FAAM (E2, E11) | **Implemented** 2026-11-29 (E2 for choices, E11 as weights and totals from subscales, E3 as per-subscale rules and named totals) |
| 3c | VISA-G, VISA-P, VISA-A, VISA-H (E10) | **Implemented** 2026-11-29 (E10 not needed: question 8 is one question with grouped options) |
| 3d | Berg, DGI, HiMAT | HiMAT **Implemented** 2026-11-26; Berg and DGI **Implemented** 2026-11-29 (E12 not needed) |
| 4 | Custom Outcome Measure Builder (section 5); creators: anyone with Edit access to Outcome Measures | **Implemented** 2026-11-26 |

**Content rules (approved 2026-11-26):**
1. Wording, answers, scoring and bands come from a published source that can be read (rights holder, official publisher or original paper), never from memory. Each definition records the link and the date read.
2. Wording is verbatim; only the layout is ours. A script compares each string with the source.
3. If the owner requires a licence or permission for commercial or electronic use, the measure is not built and shows "Awaiting permission" (`NEEDS_PERMISSION`), unless the owner confirms permission.
4. Without a full reliable source it stays "Not yet available".
5. (Owner, 2026-11-26) A copyrighted measure with no clear permission for commercial software is held, like PSFS. A generic scale with no owner may be built with Malasakit wording where no published wording exists, recorded as ours (GROC, NPRS).

**Client decision (2026-11-29):** the client requires every measure on its approved list except the Not Included ones. The owner chose to build and release all 17 held measures without the rights holders' permission, PCS included after being shown that it is licensed through Mapi Research Trust. Rule 3 above is Superseded (2026-11-29) for measures on the approved list; rules 1, 2 and 4 still apply. Sources and checks: each definition's `sources` and `licence.notes`; wording checked string by string against the downloaded copies (1,500 strings, one layout difference: a VISA-P end label printed across two lines). Where a copy had an evident error, a second copy was used and the definition says so (Berg items 12 and 14, VISA-H question 8c points, PRTEE difficulty headings, FAAM's missing "Low impact activities").

**Exception (owner, 2026-11-27):** the full Örebro is built but hidden until its developer replies. Its rule for "not working" answers comes from a published study that reports the author's recommendation, not from the developer's own documents.

Owners to contact and what was found: [permission-requests.md](../../research/outcome-measures/permission-requests.md). Engine gaps for held measures are built when permission arrives.

### Earlier phases (Superseded 2026-11-26 from item 3 on)

1. **Phase 1, Implemented 2026-11-23:** client sections and Most Used; RMDQ, PSEQ, ÖMPSQ short form. **Pain VAS retired 2026-11-26.**
2. **Phase 2, Implemented 2026-11-26** (scope: only measures with a supplied form): E1 option ids and E6 bands, then `STARTBACK` and the ÖMPSQ short form's "above 50" band. MSK-HQ is held until permission is confirmed.
3. **Phase 2b:** PSFS (E5 and per-activity tracking) and GROC, once the client supplies their forms. This completes Most Used.
4. **Phase 3:** General Musculoskeletal and regions with simple scoring: PCS, CSI, ÖMPSQ full, Bournemouth Neck, SPADI, BCTQ, Kujala (with E3 and E9 as needed).
5. **Phase 4:** E2, E10 and E11. Then FAAM, PRWE, PRTEE and the VISA scales (VISA-G, VISA-P, VISA-A, VISA-H).
6. **Phase 5:** E12. Then Berg, DGI, HiMAT.
7. **Phase 6:** Custom Outcome Measure Builder (section 5).

**Superseded (2026-11-26):** "Every measure needs its blank form from the client first." See the content rules above. Each phase is its own CHANGELOG entry with `python manage.py test apps.outcomes`, `npm run build`, `npm run lint` and a browser run on a scratch database.

### Phase 2 detail (Implemented 2026-11-26)

Execution prompt for a Claude Sonnet 5.5 session, including a reusable template for later forms: [prompts/outcome-measures-phase-2-sonnet.md](../prompts/outcome-measures-phase-2-sonnet.md).

- **E1:** `validation.py` lets `single_choice` options carry a unique string `id` (all options of an item, or none). With ids, values may repeat and answers must be an option id. `scoring._item_value` maps the id to its value; `item_bounds` is unchanged. Frontend: `AnswerValue` adds `string`; `ChoiceInput` selects by id when present; `answerText` finds the option by id.
- **E6:** `interpretation: {"label": "...", "bands": [{"label": "...", "when": [{"score": "total" | subscale id, "min"?, "max"?, "above"?, "below"?}]}], "source": "..."}`, validated in `validation.py`. `score_assessment` adds `scores.interpretation = {label, band}` (band null when nothing matches, or when a needed score is invalid). It is kept out of `scoring`, so the graph's scoring key and existing lines are unchanged. Shown in `ScoreSummary`, `OutcomeFeedItem` (under the latest score), `OutcomePrintTemplate` (print and email).
- **STARTBACK 1.0.0:** category `lumbar`; items 1 to 8 `single_choice` Disagree 0 / Agree 1; item 9 with option ids; total `sum` 0 to 9; subscale `psychosocial` (items 5 to 9) 0 to 5; the three bands from the form.
- **ÖMPSQ short form band:** added to 1.0.0 in place (owner decision 2026-11-26: 1.0.0 was not in the dev database and had never been committed or published). One band: "Higher estimated risk of future work disability", above 50 *(form)*. No band below 50, because the form names none.
- **Tests:** every STarT Back band edge (total 3 vs 4; sub-score 3 vs 4), item 9 option ids, ÖMPSQ 50 vs 51, a band is stored with the result, an invalid score gives no band, old results without `interpretation` still display.

---

## 5. Custom Outcome Measure Builder (Implemented 2026-11-26)

The client wants a prompt, "Can't find what you're looking for? Create your own outcome measure.", leading to a builder with custom questions, several question types, scoring rules, interpretation rules, trend tracking and progress graphs.

Proposed design, to be agreed before building:
- **Same engine.** The builder produces a definition in the existing schema, checked by `validate_definition`. Results, the History card, the graph, print and email work unchanged. Scoring rules come from the fixed methods (sum, mean, percent of maximum, reversed items, subscales, missing-answer rule). Interpretation rules are the E6 bands. No free-form formulas.
- **Ownership.** `OutcomeDefinition` gains an owning clinic (empty = platform library). A custom measure is visible only to its clinic group, labelled "Custom", never shown to other clinics.
- **Who (decided 2026-11-26):** anyone with Edit on Outcome Measures creates; the creator, Owner and Branch Manager edit and delete. *Superseded (2026-11-26):* "Owner and Branch Manager create, edit and retire".
- **Versions.** Every saved change publishes a new version, so saved results never change. *Superseded (2026-11-26):* editable drafts (none exist).
- **Copyright guard.** On save, the creator confirms that the clinic wrote the questions or holds permission to use them, and the page notes that the instruments in 1.2 need the rights holder's permission. Otherwise a clinic could type a licensed questionnaire into the builder.
- **Where.** The prompt appears at the end of the Outcomes tab list and, in Manage → Clinical → Outcome Measures, beside the search box at the top. *Superseded (2026-11-27):* at the end of the Manage page.
- **Depends on** E5 and E6 (Phases 2 and 2b), so the builder offers the same question types and bands as the built-in library.

---

## 6. Open questions for the client

1. *(Resolved 2026-11-26: built; permission confirmed by the owner.)* **MSK-HQ** is © Oxford University Innovation, "All Rights Reserved", the same rights holder as the excluded Oxford Shoulder, Hip and Knee Scores. Has the client confirmed MSK-HQ permission for commercial software? (On hold until then.)
2. **Licences of the other approved measures** (PSFS, GROC, PCS, CSI, ÖMPSQ, Bournemouth Neck, SPADI, PRTEE, PRWE, BCTQ, VISA scales, Kujala, FAAM, Berg, DGI, HiMAT, and the three already added) were not checked in this work. The client's list says they are approved for inclusion. Record who checked them and where.
3. *(Resolved 2026-11-26: forms are not required; content comes from published sources under the rules in section 4.)* **Forms:** 19 approved measures have no form.
4. **Most Used** is the client's fixed list. Should it later follow each clinic's actual use?
5. *(Resolved 2026-11-26: plan approved; custom measures are private to the clinic group.)* **Builder scope.**

Resolved 2026-11-26: Pain VAS retired; PROMIS Pain Interference 4a and FADI dropped (forms removed with NDI, DASH and HOOS).

---

## 7. Rules for building any of these

- Build only measures on the client's approved list (section 1.1). Never build the measures in section 1.2.
- Wording is copied from the source form or another published source (section 4, content rules), word for word, and proof-read against it.
- No interpretation band, MCID or MDC unless the form or a cited primary source gives it.
- Scoring is never a formula in the JSON; it uses the fixed methods in `scoring.py`, extended only through the gaps above.
- Each definition records its licence category, owner, permission note and sources, as `BQ_BACK.json` does.
- The source forms are reference copies; they are not served by the app.
