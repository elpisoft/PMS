# Competitor apps: GymEd, Physitrack, VALD MoveHealth — research notes

**Status:** Research (2026-11-28). Nothing here is built. The ideas at the end are Proposed only.
**Scope:** Three exercise-prescription and outcome apps used by physiotherapists and exercise physiologists. For each: what it does, how it is priced, how it handles data, and what Malasakit can learn from it.
**Method:**
- Web searches on 2026-11-28, then the vendors' own pages read that day:
  - GymEd: home, pricing, how-it-works and privacy pages.
  - Physitrack: home, pricing, features and security pages.
  - VALD: the MoveHealth and PROMs pages.
- Support-article titles and snippets came from search results only.
- "GymEd" matches several unrelated fitness apps. This note covers gymed.com.au, the Australian exercise-prescription platform for allied health, because it is the one that competes with Physitrack, and its site compares itself with Physitrack.
- Every figure is a **vendor claim** unless stated otherwise.

**Related:** [outcome-measures-research.md](../outcome-measures/outcome-measures-research.md) · [licensing-inventory.md](../outcome-measures/licensing-inventory.md) · [outcome-measure-questionnaires.md](../../development/features/outcome-measure-questionnaires.md) · [FEATURES.md → Outcome measures](../../development/FEATURES.md#outcome-measures--anatomical-charts)

## What Malasakit has today (checked against FEATURES.md and the code, 2026-11-28)
Malasakit is a practice management system, not an exercise app.
- **Outcome measures:**
  - The library is versioned and approved by the client. Answers are encrypted and scoring runs on the server.
  - Measures carry result bands. Clinics can build their own measures with a custom builder.
  - Results sit on one History card per measure per case, with a graph, print and emailed PDF.
- **How measures are completed:** in the clinic, from the patient's Clinical Documentation workspace. Saving needs the recording user's password.
- **Not in Malasakit (searched the frontend and backend, 2026-11-28):**
  - Home exercise programs and an exercise library.
  - Telehealth video.
  - A patient app for exercises.
  - Remote or scheduled questionnaires completed by the patient.
- The patient portal is Online Booking only.

## Summary
- **All three are exercise apps first.**
  - Physitrack is also moving into the practice-software market: it now markets an AI-powered EMR. Of the three, it is the one that competes with Malasakit directly.
  - GymEd and VALD MoveHealth stand next to a practice system rather than replacing it. GymEd says it has no practice-software integration "yet".
- **The biggest gap Malasakit shows against them is patient-completed questionnaires sent remotely.**
  - Physitrack releases measures to the patient's phone at once or on a timed schedule (before, during and after a program).
  - Physitrack alerts the clinician when a patient reports high pain.
  - VALD assigns measures "with a click" and saves the results to its dashboards.
- **Malasakit is ahead on rigour:**
  - Immutable versions and scoring snapshots.
  - Encryption and audit.
  - Result bands copied from the source, not invented.
  - A licence check for every measure.
  
  None of the three explain on their sites how they version measures or score them.
- **Physitrack and VALD both let clinics add or request questionnaires.** Physitrack has a custom builder. VALD takes requests and weighs licence cost and psychometric quality, much like Malasakit's "Awaiting permission" process.
- **VALD offers several measures the client excluded**, including KOOS, KOOS JR, HOOS JR and QuickDASH. This supports the client's decision: these instruments need a licence, which VALD can pay for. They are not clinically unsuitable.
- **Prices:**
  - GymEd: A$24.99 a month for one practitioner, A$74.99 for a clinic.
  - Physitrack: $23.99 per practitioner a month (currency not stated).
  - MoveHealth: free, sold alongside VALD's testing hardware.

---

## 1. GymEd (gymed.com.au)

**What it is and who it is for:**
- Exercise-prescription software built and owned in Australia (Queensland).
- For exercise physiologists (marketed for Medicare, NDIS and DVA work), physiotherapists, personal trainers, strength coaches, NDIS providers and schools.
- A small, young company: it says it was built with 16 founding partners, and the founder onboards new users in person.

**Key features (vendor claims):**
- **Exercise library:** over 4,000 exercises, searchable by body part, type and equipment. Each card shows steps and common faults. Clinics can add their own exercises with video.
- **Program builder:**
  - Multi-week programs with a goal for each week; sets, reps or seconds, and rest.
  - Daily programs, including twice a day.
  - Templates, one program for many clients, and printable PDF.
- **Client app:**
  - No install: it runs in the browser on a phone, tablet or computer.
  - Each client has a login and is invited by email.
  - Exercise player with a timer.
  - Mentions guardian consent for clients under 18.
- **Session logging:**
  - The client logs sets, weights, pain (0 to 10), effort and notes.
  - A session is **flagged for review** when pain is 6/10 or more, effort is hard or maximal, or the client leaves a comment.
  - Practitioners can log sessions for clients, including back-dated ones.
- **Clinician tools:**
  - Fitness tests (pass or fail, with notes) and consult notes. Fitness-test norms by age and sex are listed as "coming".
  - Dashboard of active clients, clients needing attention and weekly sessions.
- **AI:** no built-in reports. Users connect their own Claude or ChatGPT account to write progress reports and GP letters from the GymEd record. Built-in progress summaries are listed as "coming".
- **Practice software:**
  - Gives a session summary to paste into the practice software.
  - Its FAQ says it does **not** connect to Cliniko or other practice software "yet".
  - Moving from Physitrack or TrackActive means the founder re-enters clients by hand.

**Pricing (AUD, read 2026-11-28):**

| Plan | Monthly | Annual |
|---|---|---|
| Professional (one practitioner) | A$24.99 | A$19.99/month, A$239.88 a year |
| Clinic (up to 10 practitioners, flat) | A$74.99 | A$59.99/month, A$719.88 a year |
| School | Custom | Custom |

- Unlimited clients, no setup fee.
- 14-day free trial with no card, and a 30-day money-back guarantee.
- The site says prices double on 1 Feb 2027. Customers who subscribe before then keep their price.

**Compliance and data:**
- Says it follows the Australian Privacy Act and the Australian Privacy Principles. Hosted on AWS in Sydney; some sub-processors are in the US.
- Health data is kept for up to 7 years after last use.
- The site runs Google Analytics, Microsoft Clarity, the Meta Pixel and a CRM. The policy says client health data is never sent to ad platforms.
- **Not found:** ISO 27001 or SOC 2 certification, or encryption-at-rest details.
- AI data goes through the user's own Anthropic or OpenAI account, outside GymEd's privacy policy.

**Strengths:**
- Cheap, flat clinic price.
- No app to install.
- Simple, clear rules for flagging a session.
- Written for Australian funding schemes (NDIS, DVA, Medicare).
- Hands-on onboarding.

**Weaknesses or gaps:**
- No standard outcome measures or questionnaires found. Pain and effort logging is the closest.
- No telehealth or messaging found.
- No practice-software integration.
- No certification found.
- The AI feature sends health data to a consumer AI account the clinic controls. That shifts privacy risk to the clinic.

**Insights for Malasakit:**
- GymEd shows the gap between exercise apps and practice systems: clinicians copy and paste between them. A home-exercise module inside a PMS would remove that step. Malasakit already holds the case, the appointment and the outcome History.
- The **flag rules** (pain 6/10 or more, hard effort, a comment) are a simple, explainable alert. Malasakit's result bands already follow the same data-only pattern. A "needs attention" flag on a History card would fit naturally.
- **A browser client with no install** matches how the Malasakit patient portal already works (Online Booking by link). A remote questionnaire could use the same approach.
- **Avoid:** sending health data to the user's own AI account. Malasakit should keep any AI processing under its own agreements and audit.

**Not found / not verified:** outcome measures, telehealth, messaging, native apps, independent certifications, and the pages for its roadmap, terms and screening tools (not read).

---

## 2. Physitrack (physitrack.com)

**What it is and who it is for:**
- The largest of the three. For physical therapists and rehabilitation teams, from small practices to enterprises: the NHS, hospitals, universities and elite sport.
- Claims "110,000+ clinicians" in 174 countries. The pricing page gives other figures; see Conflicts.

**Key features (vendor claims):**
- **Exercise library:** 18,000+ filmed exercises and 200+ templates. Clinics can add their own videos.
- **PhysiAssistant:** film an exercise on a phone and add it in under a minute.
- **PhysiApp (patient app, free for patients):**
  - The patient follows the plan and logs sessions and discomfort.
  - Reminders, gamification and two-way messaging.
  - Claimed: rated 4.9, 3M+ downloads.
- **Adherence:**
  - Logs the actual sets and reps done, with pain and difficulty, and works out adherence week by week.
  - Alerts when a patient stops logging or reports high discomfort.
- **Outcome measures (PROMs):**
  - Released to the patient at once or **on a timed schedule** (before, during and after a program, at set intervals).
  - Several measures at once, sent alone or with a program.
  - High-pain notifications.
  - Export to third-party systems.
  - Comparison of outcomes across practitioners.
  - A support article explains how to **create a new outcome measure**, so custom measures are supported.
  - The number of built-in measures was not found.
- **Telehealth:** encrypted video calls in the web app and PhysiApp, with screen sharing, streaming of exercises during a call, and call-duration logs for billing.
- **Education:** videos and PDFs with timed release. Physicourses offers continuing-education courses as a paid bundle.
- **EMR (new):** an "AI-powered" EMR marked "now live", with an AI scribe, AI charting, scheduling and follow-ups. It offers 30% off for practices signing up before 1 Jan 2027.
- **Other:**
  - Remote therapeutic monitoring (RTM) module for US billing.
  - Webcam motion capture "coming soon".
  - Branded app with your own logo.
- **Integrations:**
  - SSO, automatic patient creation and PDF sync with EMR and PMS systems.
  - Named partners include Jane, Raintree, Epic, DrChrono, Nookal, Zanda, Gensolve, Intramed and Lyfe.
  - Enterprise customers get custom integrations.

**Pricing (read 2026-11-28; the currency is shown as "$" without a code):**

| Plan | Price |
|---|---|
| Standard, monthly (under 20 practitioners) | $23.99 per practitioner a month |
| Standard, annual | $259.09 per practitioner a year (10% off) |
| Enterprise (20+) | Contact sales |
| Students | Free (support article) |
| RTM module (US) | $8 per active patient a month (FAQ) |
| Physicourses bundle (US) | $30 per user a month (FAQ) |

- Free trial of 14 days, with no card.

**Compliance and data (self-published, certificates not opened):**
- Certifications:
  - ISO/IEC 27001 and 27018 "Certified".
  - HIPAA "Compliant", with business associate agreements (BAAs).
  - GDPR and UK GDPR compliant.
  - NHS DSP Toolkit "aligned".
- Encryption: TLS 1.2+ in transit and AES-256 at rest.
- Testing: annual penetration test and weekly vulnerability scans.
- Data stays in-country, with instances including US, UK, AU and DE.
- The footer calls it a fitness and wellness tool that does not guarantee outcomes.

**Strengths:**
- Largest library and a mature patient app.
- Scheduled PROMs with alerts.
- Built-in telehealth.
- Many integrations.
- Strong security certifications.
- Data hosted in each region.

**Weaknesses or gaps:**
- Priced per practitioner, so cost grows with the team (GymEd's pricing page makes this argument).
- Pricing is unclear across regions.
- Many products to navigate: EMR, RTM, courses, branded app, PhysiData.
- How measures are versioned and scored is not documented on the pages read.

**Insights for Malasakit:**
- **Physitrack is now a direct competitor**, because it sells an EMR as well as exercise software. Its pitch is the same as Malasakit's could be: one place for notes, exercises and outcomes.
- **Scheduled, patient-completed PROMs are the feature to study first:**
  - Release a measure at intake, mid-program and discharge.
  - The patient answers on their phone.
  - High pain alerts the clinician.
  
  Malasakit already has what this needs on the scoring side: versioned definitions, server scoring, bands and History cards. What's missing is a way to reach the patient and a scheduling rule.
- **Comparing outcomes across practitioners:** the Malasakit Reports → "Outcome Measures" page still shows note-completion rates, not outcome scores. A real outcomes report is an existing gap.
- **Security page:** Physitrack publishes a security page that maps each standard to its status. Malasakit could publish the same kind of page once the facts are verified.
- **Patient wording:** "a fitness and wellness tool, does not guarantee outcomes" shows how a vendor words the medical-device question. Worth noting for Malasakit's own terms, as a question for legal review.

**Conflicts:**
- Clinician count: "110,000+" on the home page, "58k+" physical therapists on the pricing page.
- Price: $23.99 standard on the pricing page. One search summary gave $18.99 (described as a student plan). Review sites list 23.99 and 30. An Australian blog post gives A$54.99 per clinician.
- Courses: "600+" or "400+".

**Not found / not verified:**
- The number of built-in PROMs.
- How custom measures are scored.
- The public API documentation.
- The price of the EMR.
- The currency of the "$" prices.
- The certificate documents themselves.

---

## 3. VALD MoveHealth (valdhealth.com, formerly TeleHab)

**What it is and who it is for:**
- A free exercise-prescription and remote-monitoring app for MSK clinicians and their patients, run inside VALD Hub.
- VALD's main business is testing hardware (force plates, dynamometers and similar).
- The former name TeleHab comes from the App Store listing, not VALD's pages.

**Key features (vendor claims):**
- **Program builder:**
  - Search and drag-and-drop.
  - Sets, reps, time and equipment; supersets.
  - Templates and bulk assignment.
- **Exercise library:** over 7,000 exercises filmed by VALD, covering rehabilitation, Pilates, strength and conditioning, and hand therapy.
- **Education:** 130+ topics written by clinicians.
- **Patient app:**
  - Walks the patient through exercises.
  - The patient can **upload a video** for the clinician to review.
  - Shows the patient their in-clinic VALD test results against **population norms**.
- **PROMs:**
  - "Validated, research-backed" questionnaires, assigned with a click. Results save automatically to VALD Hub for reports and dashboards.
  - VALD's support list names these (from a search snippet; the list may be longer):
    - Örebro (ÖMPSQ-10), the Numeric Pain Scale, NOOS and ASES.
    - QuickDASH, the Quebec Back Pain Disability Scale, HAGOS and FAOS.
    - HOOS JR, KOOS and KOOS JR.
    - A return-to-sport measure after ACL injury.
  - Clinics **request** new measures. VALD weighs demand, **licence cost** and psychometric quality, and notes that some measures need an expensive licence.
- **Hardware:** works without VALD hardware. Test results appear only with it.

**Pricing:** free, with a free VALD Hub account. No paid tier or limit was found.

**Compliance and data:**
- Not on the pages read.
- Both pages state that VALD products do not diagnose or treat conditions.

**Strengths:**
- Free.
- Large library and education content.
- Video upload by the patient.
- Test results with population norms, which no other app here offers.
- Dashboards in VALD Hub.
- A careful process for adding licensed measures.

**Weaknesses or gaps:**
- The app is a way to sell hardware, and its value grows with VALD devices.
- App ratings are modest: 3.4 on the App Store and a reported 3.7 on Google Play. These come from search results and a competitor's comparison.
- No custom questionnaire builder or PROM scheduling found.
- No telehealth found.
- No practice-software integrations found on the pages read.

**Insights for Malasakit:**
- **On price:** a free competitor means Malasakit can't win home exercise programs on price alone. It would win on integration with the record, the case and billing.
- **Licensing:**
  - VALD's way of choosing measures (demand, licence cost, psychometric quality) matches Malasakit's licensing inventory and "Awaiting permission" process.
  - VALD offers KOOS, HOOS JR and QuickDASH, which the client excluded. If the client later wants them, licensing is the route, as VALD does. This needs the owners' licences, not engineering.
- **Norms:** showing a result against population norms is a strong idea for patients. For Malasakit it would apply only where a measure's source publishes norms, cited in the definition, never invented.
- **Video upload:** a patient video for the clinician to review fits telehealth or asynchronous follow-up. It would need consent and storage rules before any design.

**Conflicts:** VALD's pages describe PROMs in VALD Hub and the MoveHealth app. A Physitrack comparison page says VALD does not document PROMs within MoveHealth. That page is a competitor's marketing, so VALD's own pages are taken as correct, but the patient-side flow was not seen.

**Not found / not verified:**
- The full measure list, and whether PROMs can be scheduled.
- Custom measures.
- Integrations.
- Security and compliance.
- Platform details.
- The integrations page and the support articles (not read).

---

## Comparison

| | GymEd | Physitrack | VALD MoveHealth | Malasakit (today) |
|---|---|---|---|---|
| Main role | Exercise prescription | Exercise prescription, telehealth, now EMR | Free exercise app for VALD hardware | Practice management system |
| Exercise library | 4,000+ | 18,000+ | 7,000+ | None |
| Patient app | Browser, no install | PhysiApp (iOS, Android) | MoveHealth app | Online Booking portal only |
| Standard outcome measures | Not found | Yes, number not found | Yes, a list including KOOS, HOOS JR, QuickDASH | 9 of 26 approved built, 17 awaiting permission |
| Custom measures | Not found | Yes | By request to VALD | Yes (builder) |
| Patient completes remotely / scheduled | No (session logging only) | Yes, instant or timed | Assigned by click; scheduling not found | No (completed in clinic) |
| Alerts | Pain ≥ 6, hard effort, comment | High pain, stopped logging | Not found | None |
| Telehealth | Not found | Yes | Not found | None |
| PMS integration | "Not yet" | Many, plus custom enterprise | Not found | It is the PMS |
| Security claims | Privacy Act; AWS Sydney | ISO 27001 / 27018, HIPAA, GDPR | Not found | Encrypted answers, audit log |
| Price | A$24.99 per practitioner, A$74.99 per clinic of 10 (monthly) | $23.99 per practitioner a month | Free | — |

## Possible ideas for Malasakit (Proposed, not built)
Each idea is tied to a finding above. None is approved.
1. **Remote outcome questionnaires.** Send a measure to the patient by link. The patient answers in the browser, and the result lands on the same History card.
   - Inspired by: Physitrack's scheduled PROMs, VALD's click-to-assign and GymEd's no-install client.
   - To design: identity check, consent, the link lifetime, and how the "recording user's password" rule applies when the patient answers.
2. **Scheduling a measure.** Intake, mid-care and discharge, or every N visits, tied to the case.
   - Inspired by: Physitrack.
3. **A "needs attention" flag.** Data-only rules on a result, for example pain 6/10 or more, shown on the History card and in a list.
   - Inspired by: GymEd's flags and Physitrack's alerts. It extends the existing result bands.
4. **An outcomes report.** Change across a case, by measure and by practitioner, to replace the note-completion figures on Reports → "Outcome Measures".
   - Inspired by: Physitrack's comparison across practitioners.
5. **Home exercise programs** inside the case, with a printable PDF first and a patient view later.
   - This is a large new feature area: it would need a licensed or self-filmed exercise library.
   - Inspired by: all three. Only worth starting if the client wants Malasakit to compete there.
6. **Norm comparison.** Only for measures whose source publishes norms, cited in the definition.
   - Inspired by: VALD.
7. **A security page.** A short list of each standard and its verified status.
   - Inspired by: Physitrack. It must state only facts that are verified.

## Sources (read or searched 2026-11-28)
- GymEd: https://gymed.com.au/ · https://gymed.com.au/pricing.html · https://gymed.com.au/how-it-works.html · https://gymed.com.au/privacy.html
- Physitrack: https://physitrack.com/ · https://www.physitrack.com/pricing · https://www.physitrack.com/features · https://www.physitrack.com/security
- Physitrack support (search results): https://support.physitrack.com/category/30-outcome-measures · https://support.physitrack.com/article/129-how-do-i-create-a-prom-survey · https://support.physitrack.com/article/691-using-outcome-measures-throughout-the-client-journey
- Physitrack adherence page (vendor): https://www.physitrack.com/insights/exercise-adherence-app-physical-therapy
- VALD: https://valdhealth.com/en-ca/products/movehealth · https://valdhealth.com/proms
- VALD support (search results): https://support.vald.com/hc/en-au/articles/12158849965209 · https://support.vald.com/hc/en-au/articles/12132927146649-Outcome-measures-FAQs
- Competitor comparison (secondary, Physitrack marketing): https://www.physitrack.com/insights/physitrack-vs-vald-movehealth
- App listing: https://apps.apple.com/au/app/movehealth/id1439042849
- Review sites (secondary): https://www.capterra.com/p/10040456/Physitrack/ · https://www.getapp.com/all-software/a/physitrack/
