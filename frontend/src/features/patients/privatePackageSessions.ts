import { format, parseISO } from 'date-fns';
import type { NoShowPolicy, PrivatePackage, PrivatePackageItem, PrivatePackageUsedSession } from './privatePackages.api';
import type { PackageSessionState } from '@/types/appointment';

/**
 * How the sessions of a Private Package Session are read and chosen (client concern 8.B, 2026-12-26).
 *
 * A package belongs to the patient, not to a clinical case. These helpers show where each used session went and help
 * staff pick the right package for an appointment when a patient holds more than one, including two purchases of the
 * same package. The server enforces every rule; this file only explains them next to the fields.
 */

export const NO_CASE_LABEL = 'No clinical case';

/** "8:00 AM" for "08:00:00" or "08:00". Malasakit shows every time of day in 12-hour format. */
export const formatClock12 = (time: string | null | undefined): string => {
  if (!time) return '';
  const [hourPart, minutePart] = time.split(':');
  const hour = Number(hourPart);
  const minute = Number(minutePart);
  if (!Number.isInteger(hour) || !Number.isInteger(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) return '';
  const period = hour >= 12 ? 'PM' : 'AM';
  const hour12 = hour % 12 === 0 ? 12 : hour % 12;
  return `${hour12}:${String(minute).padStart(2, '0')} ${period}`;
};

/** "Dec 26, 2026" for an ISO calendar date. Read as a calendar day, so no time zone can shift it. */
export const formatSessionDate = (isoDate: string): string => format(parseISO(isoDate), 'MMM d, yyyy');

/** "Dec 28, 2026, 9:00 AM" for an appointment's date and start time. */
export const formatSessionWhen = (isoDate: string, time: string | null | undefined): string => {
  const clock = formatClock12(time);
  return clock ? `${formatSessionDate(isoDate)}, ${clock}` : formatSessionDate(isoDate);
};

export type CaseUsage = {
  key: string;
  /** The clinical case, or null for the sessions whose appointment has none. */
  caseId: number | null;
  title: string;
  sessions: number;
  /** The case was discharged or archived. Its sessions stay on the package either way. */
  isClosed: boolean;
};

/** Used sessions counted per clinical case: cases with the most sessions first, the sessions with no case last. */
export const groupSessionsByCase = (rows: PrivatePackageUsedSession[]): CaseUsage[] => {
  const groups = new Map<string, CaseUsage>();
  rows.forEach((row) => {
    const key = row.case ? `case-${row.case.id}` : 'none';
    const existing = groups.get(key);
    if (existing) {
      existing.sessions += 1;
      return;
    }
    groups.set(key, {
      key,
      caseId: row.case?.id ?? null,
      title: row.case?.title ?? NO_CASE_LABEL,
      sessions: 1,
      isClosed: !!row.case && (row.case.status === 'DISCHARGED' || row.case.is_archived),
    });
  });
  return [...groups.values()].sort(
    (a, b) => Number(a.caseId === null) - Number(b.caseId === null) || b.sessions - a.sessions,
  );
};

export type PackageChoices = {
  /** Packages this appointment's service can be taken from, the oldest purchase first. */
  eligible: PrivatePackage[];
  /**
   * Packages that fit the service and have a session left, but that the clinic's payment rule holds back until the
   * payment is recorded (client concern 8.E). They are Pending, so they cannot be picked yet.
   */
  awaitingPayment: PrivatePackage[];
  /** Active packages that include the service but have expired. */
  expired: number;
  /** Active packages that include the service, are still valid, and have no session of it left. */
  usedUp: number;
  /** Active packages that do not include the service at all. */
  notIncluded: number;
};

/**
 * Sort the patient's active packages for one appointment's service. A package can be used only for the services it
 * includes (client concern 8.B point 5), only while it has a session of that service left, and only until it expires.
 */
export const choosePackagesFor = (packages: PrivatePackage[], serviceId: number | null | undefined): PackageChoices => {
  const choices: PackageChoices = { eligible: [], awaitingPayment: [], expired: 0, usedUp: 0, notIncluded: 0 };
  packages
    .filter((pkg) => pkg.status === 'ACTIVE')
    .forEach((pkg) => {
      const item = serviceId == null ? undefined : pkg.items.find((i) => i.service === serviceId);
      if (!item) choices.notIncluded += 1;
      else if (pkg.is_expired) choices.expired += 1;
      else if (item.remaining <= 0) choices.usedUp += 1;
      // The server checks the payment rule last, after the service, the expiry and the sessions left; so does this list.
      else if (pkg.package_status === 'PENDING') choices.awaitingPayment.push(pkg);
      else choices.eligible.push(pkg);
    });
  const oldestFirst = (a: PrivatePackage, b: PrivatePackage) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id;
  choices.eligible.sort(oldestFirst);
  choices.awaitingPayment.sort(oldestFirst);
  return choices;
};

/**
 * What tells one purchase of a package from another: its invoice number (each purchase has its own) and the day it was
 * bought. A free package has no invoice, so only the day is shown for it.
 */
export const purchaseDetails = (pkg: PrivatePackage): string[] => {
  const details: string[] = [];
  if (pkg.invoice_number) details.push(pkg.invoice_number);
  details.push(`bought ${format(new Date(pkg.created_at), 'MMM d, yyyy')}`);
  return details;
};

/**
 * The text of one package in the picker. A patient can buy the same package more than once, so the title alone is not
 * enough: the invoice number, the purchase day, the expiry and the sessions left tell the purchases apart.
 */
export const packageChoiceLabel = (pkg: PrivatePackage, serviceId: number | null | undefined): string => {
  const item = serviceId == null ? undefined : pkg.items.find((i) => i.service === serviceId);
  const left = item?.remaining ?? 0;
  const details = [pkg.title, ...purchaseDetails(pkg)];
  if (pkg.expires_on) details.push(`valid until ${formatSessionDate(pkg.expires_on)}`);
  return `${details.join(' · ')} — ${left} session${left === 1 ? '' : 's'} left for ${item?.service_name ?? 'this service'}`;
};

/** Why none of the patient's active packages can be used for this appointment's service. */
export const noPackageMessage = (choices: PackageChoices, serviceName: string | null | undefined): string => {
  const name = serviceName || 'this service';
  // A caller that predates the payment rule may not send the list at all, so it is read defensively.
  const waiting = choices.awaitingPayment?.length ?? 0;
  if (choices.usedUp + choices.expired + choices.notIncluded + waiting === 0) return "This patient has no active package.";
  const reasons: string[] = [];
  if (waiting) reasons.push(`${waiting === 1 ? 'one is' : `${waiting} are`} waiting for payment`);
  if (choices.usedUp) reasons.push(`${choices.usedUp === 1 ? 'one has' : `${choices.usedUp} have`} no session left for it`);
  if (choices.expired) reasons.push(`${choices.expired === 1 ? 'one has' : `${choices.expired} have`} expired`);
  if (choices.notIncluded) reasons.push(`${choices.notIncluded === 1 ? 'one does' : `${choices.notIncluded} do`} not include it`);
  return `None of this patient's active packages can be used for ${name}: ${reasons.join('; ')}.`;
};

// ── Completed, booked and remaining (client concern 8.D, 2026-12-26) ─────────
//
// A session is *held* (Booked) from the moment an appointment is added to a package, so the same session cannot be given
// to two appointments. It is *deducted* (Completed) only when that appointment is marked Completed. Cancelling the
// appointment, or reversing its completion, gives the session back. The server decides all of this; these helpers only
// word it for the screens.

export type PackageTally = { purchased: number; completed: number; booked: number; remaining: number };

export const packageTally = (
  pkg: Pick<PrivatePackage, 'total_sessions' | 'completed_sessions' | 'booked_sessions' | 'remaining_sessions'>,
): PackageTally => ({
  purchased: pkg.total_sessions,
  completed: pkg.completed_sessions,
  booked: pkg.booked_sessions,
  remaining: pkg.remaining_sessions,
});

/** "2 completed · 1 booked of 6", the line under "N remaining". The booked part is left out when nothing is booked. */
export const tallyLine = (tally: PackageTally): string => {
  const parts = [`${tally.completed} completed`];
  if (tally.booked > 0) parts.push(`${tally.booked} booked`);
  return `${parts.join(' · ')} of ${tally.purchased}`;
};

/** One service of a package: "2/6 completed", with "· 1 booked" when a session is held for an appointment. */
export const itemLine = (item: Pick<PrivatePackageItem, 'completed' | 'booked' | 'quantity'>): string => {
  const base = `${item.completed}/${item.quantity} completed`;
  return item.booked > 0 ? `${base} · ${item.booked} booked` : base;
};

/** Widths, in percent, of the two filled parts of the progress bar: sessions completed, then sessions booked. */
export const progressSegments = (tally: PackageTally): { completedPct: number; bookedPct: number } => {
  if (tally.purchased <= 0) return { completedPct: 0, bookedPct: 0 };
  const completedPct = Math.min(100, (tally.completed / tally.purchased) * 100);
  const bookedPct = Math.max(0, Math.min(100 - completedPct, (tally.booked / tally.purchased) * 100));
  return { completedPct, bookedPct };
};

export type SessionBadge = { label: string; tone: 'done' | 'counted' | 'held' | 'late'; hint: string };

/** How one row of the sessions window reads. A booked session that is overdue asks staff to mark the appointment. */
export const sessionBadge = (row: Pick<PrivatePackageUsedSession, 'session_state' | 'is_overdue'>): SessionBadge => {
  if (row.session_state === 'COMPLETED') {
    return { label: 'Completed', tone: 'done', hint: 'Used: the appointment was marked Completed.' };
  }
  if (row.session_state === 'NO_SHOW') {
    return { label: 'No-show, used', tone: 'counted', hint: "Used: the clinic's rule counts a no-show as a used session." };
  }
  if (row.is_overdue) {
    return {
      label: 'Booked, overdue',
      tone: 'late',
      hint: 'The date has passed but the appointment is not marked Completed or Cancelled. Mark it, so the session is used or given back.',
    };
  }
  return { label: 'Booked', tone: 'held', hint: 'Held for this appointment. It is used when the appointment is marked Completed.' };
};

export type AppointmentSessionCopy = { title: string; detail: string; tone: 'held' | 'done' | 'warn' | 'off' };

/** What the appointment screen says about the appointment's package session, for each state the server reports. */
export const appointmentSessionCopy = (state: PackageSessionState | null | undefined): AppointmentSessionCopy | null => {
  switch (state) {
    case 'BOOKED':
      return {
        title: 'Booked on a Private Package Session',
        detail: 'One session is held for this appointment. It is used when the appointment is marked Completed, and given back if the appointment is cancelled.',
        tone: 'held',
      };
    case 'COMPLETED':
      return {
        title: 'Used a Private Package Session',
        detail: 'The appointment is Completed, so one session was used. If it was marked Completed by mistake, remove the appointment from the package and the session returns.',
        tone: 'done',
      };
    case 'NO_SHOW_USED':
      return {
        title: 'No-show: session used',
        detail: "The clinic's rule counts a no-show as a used session.",
        tone: 'warn',
      };
    case 'NO_SHOW_RETURNED':
      return {
        title: 'No-show: session given back',
        detail: "The clinic's rule gives the session back for a no-show, so no session was used.",
        tone: 'off',
      };
    case 'CANCELLED':
      return {
        title: 'Cancelled: session given back',
        detail: 'The appointment was cancelled, so its session is free for another appointment.',
        tone: 'off',
      };
    default:
      return null;
  }
};

/** The question asked before an appointment is taken out of its package. */
export const removeFromPackageQuestion = (state: PackageSessionState | null | undefined): string => {
  if (state === 'BOOKED') return 'Remove this appointment from the package? The session held for it goes back to the package.';
  if (state === 'COMPLETED' || state === 'NO_SHOW_USED') {
    return 'Remove this appointment from the package? The session it used goes back to the package.';
  }
  return 'Remove this appointment from the package?';
};

export const APPOINTMENT_STATUS_LABEL: Record<string, string> = {
  SCHEDULED: 'Scheduled',
  CONFIRMED: 'Confirmed',
  CHECKED_IN: 'Checked in',
  IN_PROGRESS: 'In progress',
  COMPLETED: 'Completed',
  CANCELLED: 'Cancelled',
  NO_SHOW: 'No-show',
  ARRIVED: 'Arrived',
  DNA: 'Did not arrive',
  DELETED: 'Deleted',
};

export const appointmentStatusLabel = (status: string): string => APPOINTMENT_STATUS_LABEL[status] ?? status;

/** The two rules a clinic can choose for a no-show on a package appointment. */
export const NO_SHOW_POLICY_OPTIONS: { value: NoShowPolicy; label: string; description: string }[] = [
  {
    value: 'COUNTS',
    label: 'A no-show uses a session',
    description: 'The patient missed the visit, so the session is used. This is how packages worked before.',
  },
  {
    value: 'RETURNS',
    label: 'A no-show gives the session back',
    description: 'The session stays in the package for the patient to use another time.',
  },
];
