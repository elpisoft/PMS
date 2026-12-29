import React from 'react';
import { DocCallout } from '../DocCallout';

import Screenshot17_1 from '@/assets/manual/Chapter 17/Screenshot 17.1.webp';
import Screenshot17_2 from '@/assets/manual/Chapter 17/Screenshot 17.2.webp';
import Screenshot17_3 from '@/assets/manual/Chapter 17/Screenshot 17.3.webp';
import Screenshot17_3_1 from '@/assets/manual/Chapter 17/Screenshot 17.3.1.webp';
import Screenshot17_4 from '@/assets/manual/Chapter 17/Screenshot 17.4.webp';
import Screenshot17_5 from '@/assets/manual/Chapter 17/Screenshot 17.5.webp';

const Chapter17: React.FC = () => {
  return (
    <>
      <p className="text-xl text-gray-500 font-body mb-8">
        Learn how to set up your clinic's standard packages, add one to a patient, book a session for each appointment the package covers, see how many sessions are completed, booked and left, record payments and refunds, and read the package history.
      </p>

      {/* QUICK OVERVIEW FLOW */}
      <div className="bg-sky-50 border-l-4 border-sky-500 p-6 md:p-8 rounded-r-2xl mb-12">
        <h3 className="text-xl font-bold text-sky-900 mb-2">Private Package Sessions Overview</h3>
        <p className="text-gray-700 font-body mb-6">
          A private package is a number of sessions that a patient buys from the clinic, usually at a set price. The clinic sets up its standard packages once, and staff add one to a patient when it is bought. Malasakit tracks the sessions for you. A session is booked when you add an appointment to the package, and used when that appointment is marked Completed. Each package also has its own invoice, so you can record full and partial payments against it:
        </p>

        <div className="bg-white p-5 rounded-xl border border-sky-100 shadow-[0_4px_12px_rgb(14,165,233,0.1)] text-center">
          <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-3">Package Flow</p>
          <div className="flex flex-wrap items-center justify-center gap-2 sm:gap-4 text-xs sm:text-sm text-gray-700 font-mono">
            <span className="px-3 py-1.5 bg-gray-50 rounded-lg border border-gray-200 font-medium">17.1 Clinic Packages</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-gray-50 rounded-lg border border-gray-200 font-medium">17.2 Package List</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-sky-50 text-sky-800 rounded-lg border border-sky-200 font-medium">17.3 Add a Package</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-sky-50 text-sky-800 rounded-lg border border-sky-200 font-medium">17.4 Cover Appointments</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-sky-50 text-sky-800 rounded-lg border border-sky-200 font-medium">17.5 Invoice</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-sky-50 text-sky-800 rounded-lg border border-sky-200 font-medium">17.6 History</span>
            <span className="text-sky-400 font-bold">→</span>
            <span className="px-3 py-1.5 bg-emerald-50 text-emerald-800 rounded-lg border border-emerald-300 font-bold">17.7 Payments</span>
          </div>
        </div>
      </div>


      {/* SECTION 17.1 — Setting Up Clinic Packages */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-12 mb-4 border-b border-gray-100 pb-2">
        17.1 Setting Up Clinic Packages
      </h3>
      <p className="text-gray-700 font-body mb-6">The Owner and Branch Managers define the clinic's standard packages once.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Go to <strong>Manage</strong> and, in the <strong>Clinical</strong> card, click <strong>Clinic Packages</strong>. The page lists the clinic's packages with their services, number of sessions, price, how long they are valid, how many patients have been given one, and whether each is <em>Active</em> or <em>Turned off</em>. Use the <strong>All</strong>, <strong>Active</strong> and <strong>Turned off</strong> buttons to narrow the list.
          </p>

          <ol className="list-decimal pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li>Click <strong>Add package</strong>.</li>
            <li>Enter the <strong>Package name</strong>, for example <em>Neurological Rehabilitation Package</em>, and, if you like, a <strong>Description</strong>.</li>
            <li>Under <strong>Services included</strong>, choose a service from your Clinic Services and enter how many sessions of it the package includes. Click <strong>Add another service</strong> for each additional service. Sessions are counted separately for each service, for example one Initial Assessment, six Treatments and one Reassessment. The total number of sessions, and what the same sessions would cost bought one by one, are shown beneath the list.</li>
            <li>Enter the <strong>Package price</strong>. It is set on its own, so it does not have to match the service prices.</li>
            <li>Optionally, enter <strong>Valid for</strong> in days. A patient can use the package for that many days after it is added to them. Leave it empty for a package that does not expire.</li>
            <li>Leave <strong>Available to staff</strong> ticked and click <strong>Add package</strong>.</li>
          </ol>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            To change a package, click the <strong>pencil</strong> icon. To stop staff adding it to patients, click the <strong>power</strong> icon to turn it off, and click it again to turn it back on. A package cannot be deleted; turn it off instead.
          </p>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Below the list, <strong>Session rules</strong> lets an Owner or Branch Manager choose what a no-show does to a package: <strong>A no-show uses a session</strong> (the default) or <strong>A no-show gives the session back</strong>. The rule belongs to the whole clinic and applies to no-shows from the moment it is changed.
          </p>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            The same card has a second choice, <strong>When may a package be used while it is not fully paid?</strong> It is <strong>Any time</strong> (the default), <strong>After a first payment</strong> or <strong>Only when fully paid</strong>. It is checked when staff add an appointment to a package. Section 17.7 explains it.
          </p>

          <DocCallout type="important" title="Changes never reach packages already given">
            Each patient's package is a copy made on the day it was added. Editing or turning off a clinic package changes only the packages added afterwards.
          </DocCallout>

          <DocCallout type="info">
            Clinic packages are for your staff only. They are not shown in online booking, and the services inside them can still be booked one by one.
          </DocCallout>

          <DocCallout type="tip" title="Who can set them up">
            Only the Owner and Branch Managers can add or change clinic packages. Everyone else can see the list but not change it.
          </DocCallout>

          <DocCallout type="warning" title="Needs attention">
            If a service in a package is turned off in Clinic Services, the package is marked <strong>Needs attention</strong> and staff cannot add it to a patient. Edit the package and replace that service to make it available again.
          </DocCallout>
        </div>
      </div>


      {/* SECTION 17.2 — The Private Package Sessions Page */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.2 The Private Package Sessions Page
      </h3>
      <p className="text-gray-700 font-body mb-6">Every package for one patient.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Click <strong>Clients</strong>, open a patient, then click <strong>Private Package Sessions</strong> in the patient's left menu. The page lists the patient's packages.
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
            <div className="p-4 rounded-xl border border-gray-200 bg-gray-50/70">
              <h5 className="font-bold text-gray-900 mb-2 text-sm">Reading the table</h5>
              <ul className="text-xs space-y-1 text-gray-700 font-body list-disc pl-4">
                <li><strong>Package:</strong> the title, notes, the date it was purchased and, if the package expires, the last day it can be used (<em>Valid until</em>). Click the title to open the package's dashboard.</li>
                <li><strong>Services:</strong> each service with how many of its sessions are left, for example <em>3 left of 6</em>, then how many are completed and how many are booked for an appointment that is not completed yet. Each service has its own sessions.</li>
                <li><strong>Sessions:</strong> sessions remaining, then how many are completed and booked out of the total, with a progress bar. Remaining is purchased minus completed minus booked. Completed sessions fill the bar green, which turns amber when 2 or fewer sessions remain and red at 0; booked sessions fill it light blue. Open the <strong>Dashboard</strong> to see which appointment and clinical case each session went to.</li>
                <li><strong>Price / Payment:</strong> the package price, a badge for the payment status (<em>Unpaid</em>, <em>Partially paid</em>, <em>Paid</em> or <em>No charge</em>), and a line such as <em>₱3,000.00 paid · ₱4,200.00 due</em>. The invoice number, and any money refunded, are shown beneath. <strong>Record payment</strong> and <strong>Payments</strong> open the payments of that package (section 17.7). People who may not see prices (see the dashboard note below) do not see this column.</li>
              </ul>
            </div>
            <div className="p-4 rounded-xl border border-gray-200 bg-gray-50/70">
              <h5 className="font-bold text-gray-900 mb-2 text-sm">Status, filters and actions</h5>
              <ul className="text-xs space-y-1 text-gray-700 font-body list-disc pl-4">
                <li><strong>Package status:</strong> Pending, Active, Completed, Expired or Cancelled. It is separate from the payment status: a partly paid package can be Active when the clinic allows it. Hover over a badge to read why it is Pending or Expired.</li>
                <li>Use the <strong>All, Pending, Active, Completed, Expired</strong> and <strong>Cancelled</strong> filters or the search box to narrow the list.</li>
                <li><strong>Created / Modified by:</strong> who created and last changed the package.</li>
                <li><strong>Edit</strong> changes the package. <strong>Dashboard</strong> opens everything about it, including its Edit History.</li>
              </ul>
            </div>
          </div>

          <DocCallout type="info">
            Private packages are for your staff only. They are not shown in online booking.
          </DocCallout>

          <DocCallout type="important" title="A package belongs to the patient, not to a clinical case">
            The package stays on the patient's profile. Its remaining sessions can be used for any appointment the package covers, in any of the patient's cases. For example, with a six-session physiotherapy package, three sessions can go to a right shoulder case and one to a left knee case, and two stay available for later. Closing, discharging or archiving a case does not close the package. The same clinic package can be added to a patient more than once: each purchase is its own row, with its own sessions, invoice number and payments.
          </DocCallout>

          <h4 className="text-lg font-semibold text-gray-900 mb-2 mt-6">The package dashboard</h4>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Click the package name, or <strong>Dashboard</strong> at the end of its row, to open one window with everything about the package. At the top are its name, the patient, the purchase date, the <em>Valid until</em> date and its package status. Below are the sessions <strong>purchased, completed, booked and remaining</strong>, then a table of <strong>each service</strong> with its own allocation, completed, booked and remaining sessions: a session of one service can never be used for another. A <strong>Payment</strong> section shows the payment status, the price, what has been paid and what is still owed, with <strong>Record payment</strong> and <strong>Payments and refunds</strong> for the people who may use them (section 17.7).
          </p>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            The <strong>Sessions</strong> tab lists how many sessions went to each clinical case and one line for every booked or completed session: the appointment date and time, the service, whether the session is <em>Booked</em>, <em>Completed</em> or <em>No-show, used</em>, the practitioner and the clinical case. A booked session whose date has passed, without the appointment being marked Completed or Cancelled, shows <em>Booked, overdue</em>: mark the appointment so that its session is used or given back. A case that has been discharged or archived is marked, and its sessions stay on the list. An appointment with no case shows <em>No clinical case</em>. The <strong>Edit History</strong> tab lists every deduction, reversal, payment and edit (section 17.6); use <strong>All, Sessions, Payments</strong> and <strong>Changes</strong> to narrow it. The window follows the package, so a payment recorded from it shows at once.
          </p>

          <DocCallout type="info" title="Clinicians see the sessions, not the prices">
            A Practitioner or a Read-only user opens the same dashboard and sees the services, the session balances, the status, the expiry, the appointments and the session history. They do not see the price, the invoice, the payment status, what is owed or refunded, or any payment entry in the history; a short note says that the front desk and Branch Manager handle prices and payments. Who sees the money follows the permission to record payments (<strong>Invoices: edit</strong> in Permissions): the Owner, Branch Manager, Front Desk and Finance by default. A package that the clinic's payment rule holds back still shows as <strong>Pending</strong> with its reason, without any amount.
          </DocCallout>

          <DocCallout type="tip" title="Who can add and edit">
            The Owner, Branch Manager and Front Desk can add a package from a clinic package, add or remove an appointment on it and edit its notes. Only the Owner and Branch Manager can rename a package, or cancel, complete or reopen it, and make a custom package. Only the Owner can change the price of a package already given to a client, or its number of sessions (see <strong>Adjust sessions</strong> in section 17.6). Practitioners, Finance and Read-only users can open the page and the dashboard but cannot change anything.
          </DocCallout>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_1}
              width={3420}
              height={2002}
              decoding="async"
              alt="Screenshot 17.2: Private Package Sessions page"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>
        </div>
      </div>


      {/* SECTION 17.3 — Adding a Package */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.3 Adding a Package
      </h3>
      <p className="text-gray-700 font-body mb-6">Add one of the clinic's packages to the patient.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <ol className="list-decimal pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li>On the <strong>Private Package Sessions</strong> page, click <strong>Add Private Package Session</strong>.</li>
            <li>Under <strong>Clinic package</strong>, choose the package the patient bought. Its price, services, number of sessions and how long it is valid are shown and cannot be changed here.</li>
            <li>Optionally, click <strong>Schedule an appointment for</strong> a service to book its first appointment now by choosing the date, time, practitioner and case. If you create a new case, name it after the patient's condition, for example <em>Right shoulder rehabilitation</em>. The package does not belong to that case.</li>
            <li>Add <strong>Notes</strong> such as the payment arrangement, then click <strong>Add package</strong>.</li>
          </ol>

          <DocCallout type="info">
            Adding a package also creates an invoice for the package price, unless the price is 0. The patient gets their own copy of the clinic package, so changing the clinic package later does not change it. You can record the patient's payment straight away (section 17.7).
          </DocCallout>

          <DocCallout type="info" title="If the package has a validity period">
            The package shows <strong>Valid until</strong> with the last day a session can be used. An appointment after that day cannot be added to the package, and the package then shows <strong>Expired</strong>.
          </DocCallout>

          <DocCallout type="tip" title="No packages in the list, or a one-off arrangement">
            Front Desk users can only add the clinic's packages. If the list is empty, ask an Owner or Branch Manager to set them up (section 17.1). An Owner or Branch Manager can also switch to <strong>Custom package</strong> and enter the title, services, sessions and price by hand for a one-off arrangement.
          </DocCallout>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_2}
              width={1632}
              height={1460}
              decoding="async"
              loading="lazy"
              alt="Screenshot 17.3: Add Private Package Session form"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>
        </div>
      </div>


      {/* SECTION 17.4 — Covering Appointments with a Package */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.4 Covering Appointments with a Package
      </h3>
      <p className="text-gray-700 font-body mb-6">Book a session for each appointment. It is used when the appointment is marked Completed.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Nothing is applied automatically. You choose which appointments use a session:
          </p>

          <ol className="list-decimal pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li>Open the appointment from the <strong>Diary</strong> and stay on the <strong>Client Information</strong> tab.</li>
            <li>In the <strong>Private Package Session</strong> card at the bottom, open the drop-down. Each option shows the package name, its invoice number, the day it was bought, its last valid day and how many sessions are left for this appointment's service. If the patient bought the same package twice, the older purchase is listed first.</li>
            <li>Select the package and click <strong>Add to package</strong>.</li>
          </ol>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_3}
              width={2368}
              height={1781}
              decoding="async"
              loading="lazy"
              alt="Screenshot 17.4: Private Package Session card on an appointment, before adding"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            The card turns blue and reads <strong>Booked on a Private Package Session</strong>, with the package name. One session is held for this appointment and nothing is deducted yet. The appointment has no service charge. Click <strong>Remove from package</strong> to undo it. When the appointment is marked <strong>Completed</strong>, the card turns green and reads <strong>Used a Private Package Session</strong>.
          </p>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_3_1}
              width={2368}
              height={1709}
              decoding="async"
              loading="lazy"
              alt="Screenshot 17.4.1: Appointment covered by a Private Package Session"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>

          <DocCallout type="info" title="If no package is offered">
            The card lists only the patient's active packages that include this appointment's service, have a session left for it and have not expired. When none qualifies, the card says why, for example <em>None of this patient's active packages can be used for Physiotherapy Session: 2 have expired.</em> If the clinic requires payment first (section 17.7), a package that is waiting for payment is listed under the drop-down with the reason, and cannot be chosen until the payment is recorded. The appointment can be in any of the patient's cases. The case it belongs to is recorded with the session and shown in the package's <strong>Dashboard</strong>, on the <strong>Sessions</strong> tab.
          </DocCallout>

          <DocCallout type="important" title="When a session is used">
            A session is <strong>used when the appointment is marked Completed</strong>. In Malasakit an appointment is marked Completed when a clinical note is saved for the visit. Booking, confirming, checking in, starting or rescheduling the appointment does not use it. Cancelling or deleting the appointment gives its session back. If an appointment was marked Completed by mistake, open it and choose <strong>Remove from package</strong>: the session returns to the package and Edit History records who did it. A <strong>no-show</strong> (No-show or DNA) follows the clinic's rule, which an Owner or Branch Manager sets under <strong>Manage, Clinical, Clinic Packages, Session rules</strong>: it either uses the session (the default) or gives it back. Changing the rule applies to later no-shows only. A cancelled appointment cannot be brought back if the package has no free session left for it. Once an invoice exists for the appointment, it can no longer be removed from the package. An appointment dated after the package's last valid day cannot be added to it.
          </DocCallout>

          <DocCallout type="info" title="An initial assessment never uses a treatment session by itself">
            Nothing is applied automatically. An appointment uses a package session only when its service is part of the package, the package is active and still valid, the service has a session left, and staff chose that package for the appointment. A patient with treatment sessions left can book a new initial assessment without touching them, unless the assessment is itself part of the package.
          </DocCallout>
        </div>
      </div>


      {/* SECTION 17.5 — Invoicing Covered Appointments */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.5 Invoicing Covered Appointments
      </h3>
      <p className="text-gray-700 font-body mb-6">Covered sessions are free of charge on the invoice.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            When you generate the invoice for a covered appointment, its line reads <strong>(Covered by Private Package Session)</strong> at ₱0 and the price cannot be changed. Anything extra you add is charged as usual. The package itself appears on its own invoice as <strong>Package: title</strong>.
          </p>

          <DocCallout type="info">
            Some invoice screens also show a <strong>Package Subtotal</strong> and <strong>Package Balance Due</strong> box. That box belongs to the older case-based package billing and does not show the balance of a private package. Use <strong>Payments</strong> on the package page to see what has been paid and what is still owed.
          </DocCallout>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_4}
              width={2012}
              height={454}
              decoding="async"
              loading="lazy"
              alt="Screenshot 17.5: Invoice line covered by a Private Package Session"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>
        </div>
      </div>


      {/* SECTION 17.6 — Editing a Package and Reading Its History */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.6 Editing a Package and Reading Its History
      </h3>
      <p className="text-gray-700 font-body mb-6">Correct, close or review a package.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Click <strong>Edit</strong> to change a package. What you can change depends on your role, and a field you may not change is shown greyed out with the reason beside it:
          </p>
          <ul className="list-disc pl-6 space-y-2 text-gray-700 font-body mb-4">
            <li><strong>Notes:</strong> Owner, Branch Manager and Front Desk.</li>
            <li><strong>Name and status</strong> (Active, Completed or Cancelled): Owner and Branch Manager.</li>
            <li><strong>Price</strong> of a package already given to a client: the Owner only.</li>
            <li><strong>Number of sessions:</strong> the Owner only, through <strong>Adjust sessions</strong> (below). The Edit window lists the services read only.</li>
          </ul>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            A package cannot be deleted; cancel it instead. Changing a clinic package later never changes a package a client already has.
          </p>

          <h4 className="text-lg font-semibold text-gray-900 mb-2 mt-6">Adjust sessions (Owner only)</h4>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            When the Owner and the client agree to more or fewer sessions, open <strong>Adjust sessions</strong> from the Edit window or from the top of the dashboard's services table. Change how many sessions each service has, add a service with <strong>Add a service</strong>, or remove one that has no session completed or booked, then write the <strong>reason</strong>. The window shows the change as you type, for example <em>Neuro Treatment: 6 sessions → 8 sessions</em>. A number can never go below the sessions already completed or booked, and a service with a session in use cannot be removed, so a balance cannot go negative. The price does not change; to change what is owed, use <strong>Lower what is owed</strong> (section 17.7). Everyone who can open the package can read the reason, so keep amounts and payment details out of it.
          </p>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Open the package's <strong>Dashboard</strong> and click the <strong>Edit History</strong> tab to see who created and last changed the package, followed by every event: <em>Package Created</em>, <em>Package Updated</em>, <em>Status Changed</em>, <em>Appointment Assigned</em>, <em>Appointment Unassigned</em>, <em>Session Used</em>, <em>Session Restored</em>, <em>Session Released</em>, <em>Payment Recorded</em>, <em>Refund Issued</em> and <em>Balance Adjusted</em> and <em>Sessions Adjusted</em> (the Owner changed how many sessions the package has, with the reason). The three session events record what happened to a session when its appointment changed (Completed, reversed, cancelled or a no-show), with the appointment's status before and after and who made the change. Assignment entries show which session it was, for example <em>session 1 of 4</em>, and any reason that was entered. Entries made from now on also give the appointment's date and time and its clinical case as it was at that moment, so the record stays correct if the case is renamed or closed later. Older entries do not show the case. The first entry also says which clinic package the package was made from and when it is valid until. The three money events say how much, how it was paid, the receipt number and what was still owed afterwards. A Practitioner or Read-only user sees the same history without the payment, refund and balance entries and without any price.
          </p>

          <DocCallout type="info" title="Two kinds of session number">
            The history shows <em>session 1 of 4</em> for a package. The <strong>Session N</strong> badge in the clinical notes screen is different: it is the position of the visit within the patient's case and has nothing to do with packages.
          </DocCallout>

          <div className="mt-6 w-full flex justify-center bg-clinical-cloud/60 border border-gray-200 rounded-2xl overflow-hidden p-2 sm:p-3 shadow-sm">
            <img
              src={Screenshot17_5}
              width={1440}
              height={852}
              decoding="async"
              loading="lazy"
              alt="Screenshot 17.6: Edit History of a Private Package Session"
              className="w-full max-h-[500px] object-contain rounded-lg"
            />
          </div>
        </div>
      </div>


      {/* SECTION 17.7 — Payments, Refunds and the Payment Rule */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        17.7 Payments, Refunds and the Payment Rule
      </h3>
      <p className="text-gray-700 font-body mb-6">Record what the patient pays, see what is still owed, and decide when an unpaid package may be used.</p>

      <div className="space-y-8">
        <div className="bg-white rounded-2xl shadow-[0_2px_10px_rgb(0,0,0,0.04)] border border-gray-100 p-6 md:p-8">
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Every package with a price has its own invoice, the same one you see under the patient's invoices, so the two never disagree. Each package shows two statuses that are kept apart:
          </p>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-6">
            <div className="p-4 rounded-xl border border-gray-200 bg-gray-50/70">
              <h5 className="font-bold text-gray-900 mb-2 text-sm">Payment status</h5>
              <ul className="text-xs space-y-1 text-gray-700 font-body list-disc pl-4">
                <li><strong>Unpaid:</strong> nothing has been paid yet.</li>
                <li><strong>Partially paid:</strong> some money has been paid and a balance is still owed.</li>
                <li><strong>Paid:</strong> the invoice is paid in full.</li>
                <li><strong>No charge:</strong> the package is free, or its invoice was voided with nothing paid.</li>
              </ul>
            </div>
            <div className="p-4 rounded-xl border border-gray-200 bg-gray-50/70">
              <h5 className="font-bold text-gray-900 mb-2 text-sm">Package status</h5>
              <ul className="text-xs space-y-1 text-gray-700 font-body list-disc pl-4">
                <li><strong>Pending:</strong> the clinic's payment rule is holding the package back until it is paid.</li>
                <li><strong>Active:</strong> the package can be used.</li>
                <li><strong>Completed:</strong> every session has been used.</li>
                <li><strong>Expired:</strong> its last valid day has passed.</li>
                <li><strong>Cancelled:</strong> staff cancelled the package.</li>
              </ul>
            </div>
          </div>

          <h4 className="text-lg font-semibold text-gray-900 mb-2">Recording a payment</h4>
          <ol className="list-decimal pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li>On the <strong>Private Package Sessions</strong> page, click <strong>Record payment</strong> beside the package, or open its <strong>Dashboard</strong> and click <strong>Record payment</strong> there, or click <strong>Payments</strong> and then <strong>Record payment</strong>.</li>
            <li>Enter the <strong>Amount</strong>. It can be the whole balance or only part of it, but never more than what is still owed.</li>
            <li>Check the <strong>Payment date</strong> and choose how the patient paid. For a bank transfer or a check you can also choose the bank. Add a <strong>Reference number</strong> and a <strong>Note</strong> if you like.</li>
            <li>Click <strong>Record payment</strong>. Malasakit gives the payment a receipt number and updates what is owed. The first payment on a package that has no invoice yet creates the invoice.</li>
          </ol>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            A package's invoice is paid, refunded and changed only from the package, so that every change reaches the package's history with who made it. On the client's <strong>Invoices</strong> page a package's invoice carries a <strong>Private package</strong> tag and can be printed or e-mailed, but it has no Edit or Delete and no Add Payment or Mark as Paid. Practitioners and Read-only users do not see a package's invoice or its payments there at all.
          </p>

          <p className="text-gray-700 font-body leading-relaxed mb-4">
            The <strong>Payments</strong> window shows the invoice total, what has been paid, what is still owed and the invoice number, followed by the <strong>Payment history</strong>: the date, receipt number, whether it is a payment or a refund, how it was paid, the amount and who recorded it. Nothing in the history is edited or deleted. A mistake is put right with a refund.
          </p>

          <h4 className="text-lg font-semibold text-gray-900 mb-2 mt-6">Refunds and lowering what is owed</h4>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            Only the <strong>Owner</strong> can do these, and a reason is always required. The reason is saved in the package's Edit History.
          </p>
          <ul className="list-disc pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li><strong>Refund:</strong> click <strong>Refund</strong>, enter the amount (up to what has been paid), how the money was returned and the reason. Keep <strong>Also lower the package price by this amount</strong> ticked when the money is for sessions that were not used, so the patient does not owe it again. For example, a patient paid ₱6,000 for six sessions, used two and is given ₱4,000 back: the invoice is lowered to ₱2,000, ₱2,000 is paid and nothing is owed. Untick it for a payment that was entered by mistake: the price stays and the unpaid amount shows again.</li>
            <li><strong>Lower what is owed:</strong> click <strong>Lower what is owed</strong>, enter the amount to take off and the reason. Use it for a write-off or a one-off discount. It can never take the invoice below what has already been paid. If it lowers the invoice to ₱0, the invoice is voided.</li>
          </ul>

          <h4 className="text-lg font-semibold text-gray-900 mb-2 mt-6">When may a package that is not fully paid be used?</h4>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            An Owner or Branch Manager chooses the clinic's rule under <strong>Manage, Clinical, Clinic Packages, Session rules</strong>:
          </p>
          <ul className="list-disc pl-6 space-y-2 text-gray-700 font-body mb-6">
            <li><strong>Any time</strong> (the default): a package can be used whatever has been paid.</li>
            <li><strong>After a first payment</strong>: a package can be used once the first payment is recorded, even while a balance is still owed.</li>
            <li><strong>Only when fully paid</strong>: a package can be used only when its invoice is paid in full.</li>
          </ul>
          <p className="text-gray-700 font-body leading-relaxed mb-4">
            The rule is checked when staff add an appointment to the package. A package it holds back shows <strong>Pending</strong>, and the appointment's Private Package Session card says that the package is waiting for payment and why. Record the payment, then add the appointment again.
          </p>

          <DocCallout type="important" title="The rule never blocks care">
            The rule does not stop an appointment from being marked Completed or a clinical note from being saved, and appointments already added to the package stay on it. A free package (<strong>No charge</strong>) is never held back.
          </DocCallout>

          <DocCallout type="tip" title="Who can do what">
            The Owner, Branch Managers, Front Desk and Finance can record a payment and see a package's price, payments and balance. Practitioners and Read-only users do not see them at all: they see the session balances only. Only the Owner can refund, lower what is owed or adjust a package's sessions. Only an Owner or Branch Manager can change the clinic's rule.
          </DocCallout>

          <DocCallout type="warning" title="Cancelling a package does not change its invoice">
            If you cancel a package, its invoice stays as it is. To return money for sessions that were not used, use <strong>Refund</strong>.
          </DocCallout>
        </div>
      </div>


      {/* CHAPTER SUMMARY */}
      <h3 className="text-2xl font-semibold text-trust-harbor font-heading mt-16 mb-4 border-b border-gray-100 pb-2">
        Summary
      </h3>
      <p className="text-gray-700 font-body leading-relaxed mb-4">
        In this chapter, you learned how to manage private package sessions in Malasakit PMS. You should now understand:
      </p>
      <ul className="list-disc pl-6 space-y-2 text-gray-700 font-body">
        <li>How to find a patient's packages under <strong>Private Package Sessions</strong> and read the sessions completed, booked and remaining.</li>
        <li>How to open a package's <strong>dashboard</strong>: its services, sessions, appointments, payment and history, and what a clinician does and does not see.</li>
        <li>How an Owner or Branch Manager sets up the clinic's packages under <strong>Clinic Packages</strong> in <strong>Manage</strong>.</li>
        <li>How to <strong>add a package</strong> to a patient from a clinic package.</li>
        <li>How to <strong>cover an appointment</strong> with a package, when its session is used, and how to remove it.</li>
        <li>How covered sessions appear on the <strong>invoice</strong>.</li>
        <li>How to <strong>edit</strong> a package, who may change what, and how to read its <strong>Edit History</strong>.</li>
        <li>How the Owner changes a package's number of sessions with <strong>Adjust sessions</strong>, and why a reason is always needed.</li>
        <li>How to <strong>record payments</strong>, read the payment history, and how the <strong>payment rule</strong> decides when a package that is not fully paid may be used.</li>
        <li>How the Owner issues a <strong>refund</strong> or <strong>lowers what is owed</strong>.</li>
      </ul>
    </>
  );
};

export default Chapter17;
