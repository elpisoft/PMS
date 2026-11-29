# Outcome measures: source forms

**Added:** 2026-11-23, supplied by the owner for the Outcome Measures library.
**Re-sorted:** 2026-11-23, into the client-approved library sections (they replace the earlier folders `pain/`, `screening/` and `region-specific/`).
**Removed:** 2026-11-26, the forms of NDI, DASH and HOOS (client: not included) and of PROMIS Pain Interference 4a and FADI (not on the approved list), on the owner's instruction. The originals were not kept in the project.
**Analysis, client decision and plan:** [outcome-measure-questionnaires.md](../../../development/features/outcome-measure-questionnaires.md) (section 1 is the client decision)

These are the blank questionnaires as supplied (no patient data). They are kept so each definition JSON can be checked word by word against its source. They are **not** served by the app, and owning a copy does not grant permission to put an instrument inside Malasakit. Check each one's licence in [licensing-inventory.md](../licensing-inventory.md) before building it.

Files are renamed for clarity. The original download name is listed so the file can be traced.

## Folders

| Folder | Meaning |
|---|---|
| `general-msk/` | Approved, library section **General Musculoskeletal** |
| `spine-lumbar/` | Approved, library section **Spine → Lumbar** |

New approved forms go in a folder named after their library section: `spine-cervical/`, `shoulder/`, `elbow/`, `wrist-hand/`, `hip/`, `knee/`, `foot-ankle/`, `hamstring/`, `neuro-balance/`.

## Files

| File | Instrument | Original file name | Pages | Text extractable | Status |
|---|---|---|---|---|---|
| `general-msk/PSEQ_Pain-Self-Efficacy-Questionnaire.pdf` | Pain Self-Efficacy Questionnaire (Nicholas 1989) | `Pain-S-E-Questionnaire.pdf` | 1 | **No** (scanned image; wording typed by hand) | In the library (`PSEQ`) |
| `general-msk/OMPSQ-SF_Orebro-Musculoskeletal-Pain-Screening-Short-Form.pdf` | Örebro Musculoskeletal Pain Screening Questionnaire, short form (10 items) | `OMSPQ-10-short-tool-Print_v1.pdf` | 2 | Yes | In the library (`OMPSQ_SF`) |
| `general-msk/MSK-HQ_Musculoskeletal-Health-Questionnaire.pdf` | Musculoskeletal Health Questionnaire (MSK-HQ) | `msk-hq-2018.pdf` | 2 | Yes | In the library (`MSK_HQ`); the copy is watermarked "Sample" |
| `spine-lumbar/RMDQ_Roland-Morris-Disability-Questionnaire.doc` | Roland-Morris Disability Questionnaire (24 items) | `English (original).doc` | 1 | Yes (Word 97 `.doc`; `textutil` reads it) | In the library (`RMDQ`) |
| `spine-lumbar/STarT-Back_Keele-STarT-Back-Screening-Tool.pdf` | Keele STarT Back Screening Tool (9 items) | `keele-start-back-screening-tool.pdf` | 2 | Yes | In the library (`STARTBACK`) |

## Rules

- Do not edit these files. A newer version of a form is added as a new file, and the old one is kept.
- Never add a filled-in form. These must stay blank.
- Only forms of measures on the client's approved list belong here.
- Do not link to these files from the app or the User Manual.
