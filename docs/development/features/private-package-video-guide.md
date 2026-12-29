# Private package sessions: video guide script

**Status:** Script written (2026-12-28). **The video is not recorded.** This is the training item of client concern 8.G ("a dedicated video guide"). The script follows the screens as they are built in the working tree on 2026-12-28 (tested locally, not yet deployed), so re-check each label against the deployed screens before recording.
**Audience:** the person recording the guide (the Owner or a clinic trainer) and, through the video, a clinic's Owner, Branch Managers and front desk staff. Clinicians need only chapter 9.
**Related:** [private-package-sessions.md](private-package-sessions.md) (how it works), [CLIENT_CONCERNS_2026-12-23.md](../CLIENT_CONCERNS_2026-12-23.md) (the client's list and the six-step script per part), user manual chapter 17.

## Before recording

- Use a practice clinic with made-up names only. Never record a real client, a real receipt or a real clinic's prices.
- Set up three clinic services: **Initial Assessment**, **Neuro Treatment**, **Reassessment**. Have two practice clients: one for the package example, one for the "carry over between cases" example in chapter 8.
- Sign in as the **Owner** for chapters 1 to 7. Have a **Front Desk** user and a **Practitioner** user ready for chapter 9.
- Show times and dates as the screens do (12-hour AM/PM). Record at 1280 pixels wide.
- Say "Private Package Session" the first time, then "package". Say "session" for one visit in a package.

## The client's list, mapped to chapters

| What the client asked the video to cover | Chapter |
|---|---|
| Package creation and pricing | 1 |
| Adding eligible services and quantities | 2 |
| Editing and deactivating packages | 3 |
| Assigning packages to patients | 4 |
| Linking appointments | 5 |
| Automatic deductions and remaining balances | 6 |
| Payment tracking and management | 7 |
| Examples of unused sessions carrying over between clinical cases | 8 |
| Who can do what (added, because the roles decide what each viewer sees) | 9 |

## 1. Create a clinic package and set its price (about 2 minutes)

**Say:** A clinic package is a standard package the clinic sells again and again, such as "4 sessions" or "Neurological Rehabilitation". The Owner or a Branch Manager sets it up once. Staff then pick it when a client buys one. Clients cannot book packages online; they book appointments.

**Do:**
1. Open **Manage → Clinical → Clinic Packages**. Point out the table: *Package*, *Services included*, *Sessions*, *Valid for*, *Given to clients*, *Status*.
2. Click **Add package**.
3. **Package name:** `Neurological Rehabilitation Package`. **Description (optional):** `One initial assessment, six treatments and one reassessment.`
4. Skip the services for now (chapter 2). Enter **Package price:** `8,000.00`.
5. Say that the price is the clinic's own and does not have to equal the sum of the services' prices.
6. **Valid for (days, optional):** `30`. Say that the package then expires 30 days after it is bought; leaving it empty means no expiry.
7. Leave **Available to staff** ticked.

**Check on screen:** the package appears in the table with its price (people who may not see money, such as a Practitioner, see no Price column).

## 2. Add eligible services and quantities (about 1 minute)

**Do:**
1. In the same window, add the services: **Initial Assessment** × 1, **Neuro Treatment** × 6, **Reassessment** × 1. Use **Add another service** for the second and third.
2. Click **Add package**.

**Say:** The window offers only the clinic's active services (the ones under Manage → Clinical → Clinic Services). Each service has its own count, so Malasakit tracks the assessment, the treatments and the reassessment separately. The sessions column shows 8 in total.

**Check on screen:** the row reads 1 + 6 + 1 sessions, 8 in total, valid for 30 days.

## 3. Edit, turn off and turn on a package (about 1 minute)

**Do:**
1. Click the package's **Edit**, change the price to `7,500.00`, and click **Save changes**.
2. Click **Turn off**. Say that staff can no longer add it to a client, and that **packages already given to clients are not affected**. Click **Turn on** again.

**Say:** Changing a clinic package never changes what a client already bought. The client's package keeps the price and the sessions it was bought with.

**Check on screen:** the *Status* column changes; the *Given to clients* count stays the same.

## 4. Assign a package to a patient (about 1 minute)

**Do:**
1. Open **Clients**, pick the practice client, and click **Private Package Sessions** in the left menu.
2. Click **Add Private Package Session**. Choose **From a clinic package** and pick the **Clinic package**. Say that **Custom package** is for the Owner and Branch Managers only, for special cases.
3. Note the price shown. Add a note if you like. Click **Add package**.

**Say:** The package belongs to the patient, not to one clinical case. An invoice for the package price is created for the patient, and the package starts as **Active** (or **Pending** if the clinic's payment rule asks for a first payment).

**Check on screen:** the package row shows "Purchased …", "Valid until …", each service as "N left of M", and the **Dashboard** button.

## 5. Link appointments to the package (about 2 minutes)

**Do:**
1. Open the **Diary** and click a booked appointment for that client whose service is in the package (a treatment).
2. In the appointment window find the package card and click **Add to package**.
3. Back on the client's package, show the treatment as **Booked**: it lowers the "left" number but is not used yet.
4. Show an **Initial Assessment** appointment for the same client with no package attached: it uses no session, because staff add an appointment to a package on purpose, one at a time.

**Say:** Adding an appointment to a package is always a deliberate choice. A new initial assessment never uses up the treatment sessions on its own. If a client has two packages, staff choose which one covers the appointment.

**Check on screen:** the appointment card now says it is covered by the package. If the appointment is invoiced, its service line is ₱0, marked "Covered by Private Package Session", because the package pays for it. **Remove from package** is available while the appointment is not yet completed.

## 6. Automatic deductions and remaining balances (about 3 minutes)

**Do:**
1. Mark the booked treatment **Completed** in the Diary. On the package, show it moves from *Booked* to *Completed* and "left" goes down by one, once.
2. Show that booking, confirming, rescheduling or cancelling does not use a session: a booked appointment only holds one. Cancel another booked treatment and show the held session is given back.
3. Open the package **Dashboard**. Walk through, top to bottom: the package name and purchase date; the **Sessions** summary; the **Services in this package** table (purchased, completed, booked, remaining for each service); the **Payment** section; and the tabs **Sessions** (every appointment that uses the package, with its case) and **Edit History**.
4. Reverse the completion: change that appointment's status from **Completed** back to **Scheduled**. Show the session returns and a history line records it.
5. Open **Manage → Clinical → Clinic Packages** and show the **Session rules** card: **A no-show uses a session** or **A no-show gives the session back**. Say each clinic chooses its own rule.

**Say:** Malasakit counts a session as used only when the appointment is marked Completed. It cannot use the same session twice, and the balance cannot go below zero. Every use, return and release is written to the history with who did it and when.

**Check on screen:** the history lists each event with a name and a time such as "Dec 28, 2026, 4:27 PM".

## 7. Payment tracking and management (about 3 minutes)

**Do:**
1. On the package Dashboard point to **Payment**: *Unpaid*, *Partially paid* or *Paid*, the amount paid and the amount still owed. Say that this is separate from the package status (*Pending*, *Active*, *Completed*, *Expired*, *Cancelled*).
2. As Front Desk or the Owner, click **Record payment**: amount `3,000.00`, method **Cash**. Show the receipt number, the payment in the payment history, and the changed *Still owed*.
3. As the **Owner**, open the same payments window and show **Refund** (money back to the patient, with a reason) and **Lower what is owed** (take an amount off the package invoice, with a reason, never below what was already paid). Say that only the Owner sees these two buttons.
4. Open **Manage → Clinical → Clinic Packages → Session rules** and show **When may a package be used while it is not fully paid?** with the three choices **Any time**, **After a first payment** and **Only when fully paid**.
5. Open the client's **Invoices** page. Show the package invoice marked **Private package**: it can be opened, printed or e-mailed, but has no Edit, Delete, Add Payment or Mark as Paid.

**Say:** Payments, refunds and changes to a package's money are made from the package, so they are always in the package's history. The clinic decides whether a package that is not fully paid can still be used.

**Check on screen:** after a refund the invoice shows a Refund line and the history shows who did it.

## 8. Unused sessions carry over between clinical cases (about 2 minutes)

Use the second practice client. The package is **six physiotherapy sessions**.

**Do:**
1. Give the client a six-session physiotherapy package (chapter 4).
2. Create two clinical cases for the client: **Right shoulder** and **Left knee**.
3. Add three completed appointments to the package, each on the **Right shoulder** case.
4. Add one completed appointment on the **Left knee** case.
5. Open the package **Dashboard** and its **Sessions** tab: four used sessions, each showing its appointment and its case. **Two sessions remain**.
6. Close the **Right shoulder** case. Show the package is still **Active** with two sessions left.

**Say:** The package belongs to the patient's profile, not to a case. Closing or discharging a case does not close the package. The two sessions left stay available for any later physiotherapy appointment, for any case.

**Check on screen:** the *Sessions* tab names the case of each used session.

## 9. What each person can do (about 2 minutes)

| | Owner | Branch Manager | Front Desk | Practitioner |
|---|---|---|---|---|
| Keep clinic packages (Manage) | Yes | Yes | No | No |
| Add a package to a client, add or remove its appointments | Yes | Yes | Yes | No |
| Edit a package's notes | Yes | Yes | Yes | No |
| Rename a package, cancel, complete or reopen it | Yes | Yes | No | No |
| Change a package's price | Yes | No | No | No |
| Adjust sessions (with a reason) | Yes | No | No | No |
| Record a payment | Yes | Yes | Yes | No |
| Refund, or lower what is owed | Yes | No | No | No |
| See balances, services, expiry, appointments and session history | Yes | Yes | Yes | Yes |
| See prices, payments and the package's invoice | Yes | Yes | Yes | **No** |

The Finance role records payments like Front Desk. The Owner can change who may record payments under Permissions (Invoices at Edit); the people who may see the money are the same people. A Branch Manager keeps the clinic's packages (first row) only after the Owner gives Manage → Clinical at Edit in Permissions; the default is View.

**Do:**
1. Sign in as the **Practitioner** and open the client's package. Show it read-only: no Add, no Edit, no prices or payments, and a note that prices and payments are not shown. Show the session balances and the history without any money lines.
2. Sign in as **Front Desk** and open the same package: **Edit** changes only the notes; the other fields are read-only with a short reason.
3. Sign in as the **Owner** and open **Edit**, then **Adjust sessions** (chapter 10).

## 10. Adjust sessions, the Owner's correction (about 2 minutes)

**Do:**
1. As the Owner, open the package **Dashboard** and click **Adjust sessions**.
2. Raise **Neuro Treatment** from 6 to 8. Show that the number cannot go below the sessions already used or booked, and that a service with sessions in use cannot be removed.
3. Type a **Reason** (required), for example `Two more treatments were agreed with the patient.` Say that everyone who can open the package can read the reason, so the amounts and payment details stay out of it.
4. Click save. Open **Edit History** and show the **Sessions Adjusted** entry: what changed, the reason, who and when.

**Say:** Adjust sessions changes the number of sessions only. It never changes the price or the invoice; the Owner uses **Lower what is owed** for money. The ordinary Edit window cannot change sessions.

## 11. What the patient sees (about 30 seconds)

**Do:** open the clinic's online booking page. Show that packages are not in the list. Patients book individual services (an initial assessment, a follow-up); the clinic's staff assign the appointments to a package, internally.

**Say:** There is no sign-in for online booking. When the details match a client the clinic already has, the booking joins that client's profile, so their package and records stay connected.

## After recording

- Put the finished video's link in the user manual's chapter 17 and in the clinic's onboarding message. Do not publish the practice clinic's data.
- If a label differs on the deployed screens, correct this script and the manual together.
- Total running time of the chapters above: about 20 minutes. Chapters 1 to 4 make a short "set up and sell a package" video (about 5 minutes); chapters 5 to 8 make a "day-to-day use" video; chapter 9 is the one for clinicians.
