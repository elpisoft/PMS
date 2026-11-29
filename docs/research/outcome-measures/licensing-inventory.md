# Outcome measures: licensing inventory

**Status:** Research (2026-10-31). Nothing here is implemented. This is not legal advice.
**Rule (current, 2026-11-23):** blank source forms supplied by the owner are kept as reference copies in [source-forms/](source-forms/README.md); they are not served by the app. Question wording enters a library definition (`backend/apps/outcomes/library/`) only after that instrument's licence is confirmed.
**Superseded (2026-11-23):** "only metadata is recorded. No questionnaire wording is stored in this repo until a licence is confirmed." The owner added the source forms to the project on 2026-11-23.

**Categories:** A = commercial software use clearly permitted · B = permission or licence required · C = research use only · D = could not verify.

| Instrument | Owner / source | Cat. | Evidence (page read) | Cost / condition |
|---|---|---|---|---|
| DASH / QuickDASH | Institute for Work & Health | B | dash.iwh.on.ca/terms-and-conditions: not to be sold or incorporated into a product to be sold; no changes; credit required | Commercial software licence CAD $1,250 first year, $650 to renew, plus user fees ($625 up to 500 users, $1,150 up to 1,000). dash@iwh.on.ca |
| KOOS / HOOS | © Ewa M. Roos | B | koos.nu and koos.nu/faq.html: "Do not use without permission"; permission via Mapi ePROVIDE; no changes to wording or format | Free for academic users. Fees for for-profit healthcare and commercial users; amount unpublished |
| PROMIS (PF, PI) | HealthMeasures | B | Paper English is free; digital commercial use is licensed | USD $750 per measure per 3-year term. API licences from $6,000/yr; EMR vendor by quote. help@healthmeasures.net |
| WHODAS 2.0 | WHO | B | WHO licence or permission needed to include it in electronic systems | No published fee |
| EQ-5D | EuroQol | B | Prior written consent for use, reproduction, alteration, distribution | Commercial fees per the licence-policy PDF (could not be read) |
| ODI | Fairbank (via Mapi) | B | SRALab: "Fees may apply for funded academic users, healthcare organizations, commercial users, and IT companies" | Unpublished |
| NDI | Vernon (via Mapi) | B | Same SRALab wording | Unpublished |
| RMDQ | Roland & Morris | A (provisional) | SRALab: original and all translations "in the public domain… Permission is not required… no charge" | Free. **Confirm at the source:** rmdq.org returned 403 and the claim is from a summary site |
| LEFS | Binkley 1999 | D | SRALab lists "Cost: Free"; no licence statement | Unknown |
| FAAM | Martin 2005 | D | No licence statement found | Unknown |
| SPADI | Roach 1991 | D | No licence statement found | Unknown |
| STarT Back | Keele University | D | In the library as `STARTBACK` since 2026-11-26 on the client's approval. Checked 2026-11-26: the pages read ([keele.health STarT Back resources](https://keele.health/startbackvideos/), [keelelicencing.org](https://keelelicencing.org/) and its FAQ) state no terms for the Screening Tool; their licence terms are for the separate STarT MSK Tool. A web-search summary said Keele asks to be contacted before commercial use; **not verified at a source**. Confirm with Keele before production use | Unknown |
| Bournemouth Back Questionnaire | Bolton JE, Breen AC | B, owner-confirmed permission (2026-10-31) | The owner supplied a form marked "With Permission from: Bolton JE, Breen AC" and states they hold permission. Written permission and its scope for use inside Malasakit for all clinics are not in the repo. Scoring verified in an open article (PMC9744002): sum of seven 0 to 10 items, 0 to 70, higher is worse; no missing-item rule and no MCID stated there | In the library as `BQ_BACK` |
| Bournemouth Neck | Bolton | D | Not verified | Unknown |
| PSFS | © P Stratford 1995 | D | **Held (2026-11-26).** Copies read: [SRALab](https://www.sralab.org/sites/default/files/2017-06/Patient-specific.pdf) ("Reproduced with the permission of the authors") and [Queensland MAIC](https://maic.qld.gov.au/wp-content/uploads/2016/02/the_patient_specific_functional_scale.pdf) ("© P Stratford 1995, reprinted with permission"). No terms for commercial software; the [NIH page](https://www.nih.gov/node/20571) returned 403. A secondary site (PEP Health) says formal use needs the owner's permission | Written permission needed |
| GROC | Generic single-item rating | D (low risk) | In the library as `GROC` since 2026-11-26. Scale from a [study protocol](https://cdn.clinicaltrials.gov/large-docs/28/NCT06187428/Prot_002.pdf) citing Kamper et al. 2009 (paper not read); question written for Malasakit | No owner found |
| PSEQ (Pain Self-Efficacy) | Nicholas 1989 | D | Owner's form (2026-11-23) shows only "Nicholas (1989)"; no licence statement. Source not checked | Unknown |
| ÖMPSQ short form (10 items) | Linton, Nicholas & MacDonald 2011; this print © State Insurance Regulatory Authority (NSW) | D | Owner's form (2026-11-23) carries "© Copyright State Insurance Regulatory Authority"; terms not read | Unknown |
| Örebro (full) | © Steven J Linton, Örebro | D | In the library as `OMPSQ`, **hidden** (2026-11-27). The [developer's FAQ](https://www.oru.se/globalassets/oru-en/research/environments/hs/jps/champ/10-frequently-asked-questions.pdf) (read 2026-11-27) allows copies "for research or clinical use free of charge" and says there is no computerized version "for the simple reason that clinicians need to examine how the patient has rated each item". Use in software not agreed | Free for research or clinical use |
| MSK-HQ | © Oxford University Innovation Limited 2014 | B | Owner's form (2026-11-23): "All Rights Reserved", watermarked "Sample"; licence terms not read. In the library as `MSK_HQ` since 2026-11-26 on the owner's confirmation of permission; the written permission is not in the repository | Unknown |

**Client decision (2026-11-23):** not to be built in because licensing or permission is required: ODI, NDI, LEFS, DASH / QuickDASH, Oxford Shoulder Score, Oxford Hip Score, Oxford Knee Score, KOOS, HOOS. The client approved MSK-HQ, which is © Oxford University Innovation (the same rights holder as the excluded Oxford scores); its permission for commercial software is an open question. The full approved list and open questions are in [outcome-measure-questionnaires.md](../../development/features/outcome-measure-questionnaires.md#1-client-decision-approved-built-in-library-received-2026-11-23-re-sent-unchanged-2026-11-26). In the library since 2026-11-23: RMDQ (A provisional), PSEQ (D) and the ÖMPSQ short form (D); since 2026-11-26 STarT Back (D). None has a licence confirmed at its source. This differs from the rule above (wording enters a definition only after the licence is confirmed): these were added on the client's approval, and their licences still need to be confirmed. **2026-11-26:** Pain VAS retired (not on the approved list); the supplied forms of NDI, DASH, HOOS, PROMIS Pain Interference 4a and FADI were removed from the project, so the evidence lines below for those five refer to forms no longer kept here.

**Evidence added 2026-11-23 from the owner's source forms** (see [source-forms/](source-forms/README.md)):
- RMDQ: the Word form's own note says boxes may be added and the questionnaire "may be adapted for use on-line or by telephone". Supports category A; still to confirm at the source.
- STarT Back: the form is © Keele University 01/08/07, and this print is also © State Insurance Regulatory Authority (NSW). Category stays D until Keele's terms are read.
- HOOS: the copy comes from a third-party website and shows "© Dr. Ewa M. Roos". Category stays B.
- DASH: the copy shows "© Institute for Work & Health 2006". Category stays B.
- PROMIS Pain Interference 4a: the copy shows "© 2008-2016 PROMIS Health Organization and PROMIS Cooperative Group". Category stays B.
- NDI: the copy credits Vernon & Mior 1991; no licence statement. Category stays B.
- FADI: the copy has no author, copyright or licence line. Category stays D.
| NPRS (0 to 10) | Generic single-item scale | D (low risk) | Generic scale; the instructions PDF could not be read | No owner found |
| Pain VAS (0 to 100 mm) | Generic scale | D (low risk) | The page read was a dizziness VAS; no pain-VAS owner found | No owner found |

## Release on the client's direction (2026-11-29)
All 26 approved measures are now in the library and released. The 17 that were held (PSFS, PCS, CSI, full Örebro, Bournemouth Neck, SPADI, PRTEE, PRWE, BCTQ, VISA-G, VISA-P, VISA-A, VISA-H, Kujala, FAAM, Berg, DGI) were released without the rights holders' permission for commercial software, by owner decision on the client's direction. PCS is category B (licensed through Mapi Research Trust) and is approved through a recorded `client_decision`; the others are category D. The category column above is unchanged: no permission was obtained. Sources for each are in its definition's `sources`.

## Stage 3 check (2026-11-26)
The current finding for every approved measure, with owners to contact, is in [permission-requests.md](permission-requests.md). It replaces the "Unknown" rows above where they differ. HiMAT: the [official page](https://tbims.org/himat/index.html) says permission to use it is not required (commercial software not mentioned); in the library as `HIMAT`, category D.

## Gaps
- No instrument is fully verified A. No category C found.
- Every B instrument needs a signed licence before its wording or scoring manual enters the product.
- Not verified: whether a clinic-management software vendor counts as an "IT company" or "commercial user" in the Mapi wording.
