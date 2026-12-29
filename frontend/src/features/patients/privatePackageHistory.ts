import { format, parseISO } from 'date-fns';
import type { PrivatePackageChanges, PrivatePackageHistoryEntry } from './privatePackages.api';
import { PAYMENT_METHOD_OPTIONS, formatPeso } from './privatePackagePayments';
import { appointmentStatusLabel, formatClock12 } from './privatePackageSessions';

/** The same peso format as the payments window, so an amount reads the same in both whatever the browser's language is. */
const peso = (value: string | number | null | undefined) => formatPeso(value);

/** "December 31, 2026" for an ISO date such as "2026-12-31". Read as a calendar day, so no time zone can shift it. */
const longDate = (isoDate: string) => format(parseISO(isoDate), 'MMMM d, yyyy');

/**
 * The appointment an entry is about. Entries written from 2026-12-26 keep the appointment's date and time (client
 * concern 8.B); older ones only have its number.
 */
const appointmentLabel = (entry: PrivatePackageHistoryEntry, c: PrivatePackageChanges): string => {
  const id = entry.appointment ? ` #${entry.appointment}` : '';
  if (!c.appointment_date) return `Appointment${id}`;
  const clock = formatClock12(c.appointment_time);
  return `Appointment${id} on ${longDate(c.appointment_date)}${clock ? `, ${clock}` : ''}`;
};

/** The clinical case recorded with an assignment: nothing for an older entry, "No clinical case." when it had none. */
const caseLine = (c: PrivatePackageChanges): string | null => {
  if (c.case === undefined) return null;
  return c.case ? `Clinical case: ${c.case.title}.` : 'No clinical case.';
};

/** The appointment's status change recorded with a session event (client concern 8.D). */
const sessionStatusLine = (c: PrivatePackageChanges): string | null => {
  if (!c.status) return null;
  const { from, to } = c.status;
  if (from && to) return `Appointment status: ${appointmentStatusLabel(from)} → ${appointmentStatusLabel(to)}.`;
  if (to) return `Appointment status when added: ${appointmentStatusLabel(to)}.`;
  if (from) return `Appointment status when removed: ${appointmentStatusLabel(from)}.`;
  return null;
};

/** "GCash" for "GCASH"; an unknown code is shown as it is. */
const methodName = (code: string | undefined): string => PAYMENT_METHOD_OPTIONS.find((m) => m.value === code)?.label ?? code ?? '';

/** The lines every money entry ends with: the receipt, and where the invoice stood afterwards (client concern 8.E). */
const moneyTail = (c: PrivatePackageChanges): string[] => {
  const lines: string[] = [];
  if (c.receipt_number) lines.push(`Receipt ${c.receipt_number}${c.reference_number ? `, reference ${c.reference_number}` : ''}.`);
  if (c.balance_due !== undefined) lines.push(c.balance_due && Number(c.balance_due) > 0 ? `${peso(c.balance_due)} still owed.` : 'Nothing is owed.');
  return lines;
};

/** The lines for a change to a package's services: added, removed, and sessions raised or lowered. */
const itemChangeLines = (c: PrivatePackageChanges): string[] => {
  if (!c.items || Array.isArray(c.items)) return [];
  return [
    ...(c.items.added ?? []).map((i) => `Added ${i.service} × ${i.quantity}`),
    ...(c.items.removed ?? []).map((i) => `Removed ${i.service} × ${i.quantity}`),
    ...(c.items.quantity_changed ?? []).map((i) => `${i.service}: ${i.from} → ${i.to} sessions`),
  ];
};

const SESSION_VERB: Record<string, string> = {
  SESSION_USED: 'session used',
  SESSION_RESTORED: 'session restored',
  SESSION_RELEASED: 'booked session released',
};

/** Turn an audit-log entry into short human-readable lines. */
export const describeHistoryEntry = (entry: PrivatePackageHistoryEntry): string[] => {
  const c = entry.changes || {};
  const lines: string[] = [];

  switch (entry.action) {
    case 'CREATED': {
      if (typeof c.title === 'string') {
        // At creation the price is a plain amount; only an UPDATED entry carries a from/to pair. A person who may not see
        // the money is sent the entry without it (client concern 8.F), so nothing is said about the price rather than "₱0.00".
        lines.push(`Package "${c.title}" created${typeof c.price === 'string' ? ` at ${peso(c.price)}` : ''}.`);
      }
      if (c.clinic_package) lines.push(`Made from the clinic package "${c.clinic_package.name}".`);
      if (c.expires_on) lines.push(`Valid until ${longDate(c.expires_on)}.`);
      if (Array.isArray(c.items) && c.items.length) {
        lines.push(c.items.map((i) => `${i.service} × ${i.quantity}`).join(', '));
      }
      break;
    }
    case 'UPDATED': {
      if (c.title && typeof c.title === 'object') lines.push(`Title: "${c.title.from}" → "${c.title.to}"`);
      if (c.price && typeof c.price === 'object') lines.push(`Price: ${peso(c.price.from)} → ${peso(c.price.to)}`);
      if (c.notes) lines.push('Notes were edited.');
      // Older entries only: since 2026-12-28 the services change through Adjust sessions, which writes its own entry.
      lines.push(...itemChangeLines(c));
      break;
    }
    case 'SESSIONS_ADJUSTED': {
      // Client concern 8.G: the Owner changed a package's sessions. Who, when and the reason are shown by the history list.
      lines.push(...itemChangeLines(c));
      break;
    }
    case 'STATUS_CHANGED':
      if (c.status) lines.push(`Status: ${c.status.from} → ${c.status.to}`);
      break;
    case 'APPOINTMENT_ASSIGNED': {
      lines.push(
        `${appointmentLabel(entry, c)} assigned${c.service ? ` (${c.service}${c.session ? `, session ${c.session}` : ''})` : ''}.`,
      );
      const clinicalCase = caseLine(c);
      if (clinicalCase) lines.push(clinicalCase);
      break;
    }
    case 'APPOINTMENT_UNASSIGNED': {
      lines.push(`${appointmentLabel(entry, c)} removed from the package${c.service ? ` (${c.service})` : ''}.`);
      const clinicalCase = caseLine(c);
      if (clinicalCase) lines.push(clinicalCase);
      break;
    }
    case 'SESSION_USED':
    case 'SESSION_RESTORED':
    case 'SESSION_RELEASED': {
      lines.push(`${appointmentLabel(entry, c)}: ${SESSION_VERB[entry.action]}${c.service ? ` (${c.service})` : ''}.`);
      const status = sessionStatusLine(c);
      if (status) lines.push(status);
      if (c.no_show_rule) {
        lines.push(
          c.no_show_rule === 'COUNTS'
            ? "Clinic rule: a no-show uses a session."
            : 'Clinic rule: a no-show gives the session back.',
        );
      }
      const clinicalCase = caseLine(c);
      if (clinicalCase) lines.push(clinicalCase);
      break;
    }
    case 'PAYMENT_RECORDED': {
      lines.push(`Payment of ${peso(c.amount)} recorded${c.method ? ` (${methodName(c.method)})` : ''}.`);
      if (c.payment_note) lines.push(`Note: ${c.payment_note}`);
      lines.push(...moneyTail(c));
      break;
    }
    case 'REFUND_ISSUED': {
      lines.push(`Refund of ${peso(c.amount)} given${c.method ? ` (${methodName(c.method)})` : ''}.`);
      if (c.lowered_price === false) lines.push('The package price was kept.');
      else if (c.invoice_total_before !== undefined && c.invoice_total !== undefined) {
        lines.push(`The invoice was lowered by the same amount, from ${peso(c.invoice_total_before)} to ${peso(c.invoice_total)}.`);
      }
      lines.push(...moneyTail(c));
      break;
    }
    case 'BALANCE_ADJUSTED': {
      lines.push(
        c.invoice_total_before !== undefined && c.invoice_total !== undefined
          ? `Amount owed lowered by ${peso(c.amount)}, from ${peso(c.invoice_total_before)} to ${peso(c.invoice_total)}.`
          : `Amount owed lowered by ${peso(c.amount)}.`,
      );
      lines.push(...moneyTail(c));
      break;
    }
    default:
      break;
  }
  return lines;
};
