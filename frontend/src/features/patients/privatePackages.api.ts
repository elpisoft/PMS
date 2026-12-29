import axiosInstance from '@/lib/axios';

const BASE_URL = '/private-packages/';

/** The status stored on the package, the one the Edit window sets. */
export type PrivatePackageStatus = 'ACTIVE' | 'COMPLETED' | 'CANCELLED';

/**
 * The two statuses staff see (client concern 8.E). Both are worked out by the server and never stored.
 *
 * Payment status comes from the package invoice: UNPAID, PARTIALLY_PAID, PAID, or NO_CHARGE when there is nothing to pay.
 * Package status is PENDING (the clinic's rule is holding it back until it is paid enough), ACTIVE, COMPLETED (all its
 * sessions are used, or staff marked it), EXPIRED or CANCELLED.
 */
export type PackagePaymentStatus = 'UNPAID' | 'PARTIALLY_PAID' | 'PAID' | 'NO_CHARGE';
export type PackageDisplayStatus = 'PENDING' | 'ACTIVE' | 'COMPLETED' | 'EXPIRED' | 'CANCELLED';

export interface PrivatePackageItem {
  id: number;
  service: number;
  service_name: string;
  service_color: string;
  quantity: number;
  /**
   * Sessions held: `completed` plus `booked`. A booked session is held for its appointment, so it cannot be given to
   * another one, but it is not deducted until that appointment is marked Completed (client concern 8.D).
   */
  used: number;
  /** Sessions deducted: appointments marked Completed, plus no-shows when the clinic's rule counts them. */
  completed: number;
  /** Sessions held for appointments that are not marked Completed (or counted as a no-show) yet. */
  booked: number;
  /** `quantity` minus `used`. */
  remaining: number;
}

export interface PrivatePackage {
  id: number;
  patient: number;
  patient_name: string;
  clinic: number;
  title: string;
  /**
   * Client concern 8.F (2026-12-27): false when the signed-in person may not record payments (a Practitioner or a
   * read-only user). The server then leaves out every money field below, marked "money", so they are `undefined`, never
   * zero. Show the money only when `showsMoney(pkg)` (privatePackageDashboard.ts) says so.
   */
  money_visible: boolean;
  /** Money. */
  price?: string;
  notes: string;
  /** The stored status. Show `package_status` instead: it adds Pending and Expired and completes a used-up package. */
  status: PrivatePackageStatus;
  package_status: PackageDisplayStatus;
  /** Money. */
  payment_status?: PackagePaymentStatus;
  /** Money. What is still owed on the package invoice, two decimals ("0.00" when nothing is). */
  outstanding_amount?: string;
  /** Money. Handed back to the patient, as a positive figure ("0.00" when nothing was refunded). */
  refunded_amount?: string;
  /**
   * Why the clinic's payment rule is holding the package back; set only while `package_status` is PENDING. Not money:
   * a clinician needs it to know why the package cannot be used, and it never names an amount.
   */
  payment_block_reason: string | null;
  items: PrivatePackageItem[];
  total_sessions: number;
  /** Held: `completed_sessions` plus `booked_sessions`. */
  used_sessions: number;
  completed_sessions: number;
  booked_sessions: number;
  remaining_sessions: number;
  /** The clinic package this was copied from (client concern 8.A), or null for a custom package or if that one was removed. */
  source_template: number | null;
  source_template_name: string | null;
  /** The last day a session can be used (ISO date), or null when the package does not expire. */
  expires_on: string | null;
  /** True once `expires_on` has passed. Computed by the server; `status` is not changed by it. */
  is_expired: boolean;
  /** Money: the five invoice fields. */
  invoice?: number | null;
  invoice_number?: string | null;
  invoice_status?: string | null;
  invoice_total?: string | null;
  invoice_amount_paid?: string | null;
  invoice_balance_due?: string | null;
  created_by: number | null;
  created_by_name: string | null;
  modified_by: number | null;
  modified_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface PrivatePackageItemInput {
  service: number;
  quantity: number;
}

/** A one-off package typed in by hand. Only an Owner or Branch Manager may create it (client concern 8.A). */
export interface CreateCustomPrivatePackageData {
  patient: number;
  title: string;
  price: string | number;
  notes?: string;
  items: PrivatePackageItemInput[];
}

/** A package made from one of the clinic's active packages: name, price, services and expiry are copied by the server. */
export interface CreatePackageFromTemplateData {
  patient: number;
  template: number;
  notes?: string;
}

export type CreatePrivatePackageData = CreateCustomPrivatePackageData | CreatePackageFromTemplateData;

/**
 * What the Edit window sends (see `buildPackageUpdate`, which sends only the fields the person may change and that
 * changed). Client concern 8.G: the services and their session numbers are not part of it any more; the Owner changes them
 * with Adjust sessions, which needs a reason. Superseded (2026-12-28): `items` could be sent here by anyone who could edit.
 */
export interface UpdatePrivatePackageData {
  title?: string;
  price?: string | number;
  notes?: string;
  status?: PrivatePackageStatus;
}

/** Adjust sessions (Owner only): the whole list of services with their new numbers, and why. */
export interface AdjustPackageSessionsData {
  items: PrivatePackageItemInput[];
  reason: string;
}

export interface PrivatePackageItemChange {
  service: string;
  quantity?: number;
  from?: number;
  to?: number;
}

/** Shape of the `changes` JSON the backend writes to the audit log. */
export interface PrivatePackageChanges {
  title?: string | { from: string; to: string };
  price?: string | { from: string; to: string };
  notes?: { from: string; to: string };
  /**
   * On STATUS_CHANGED, the package's status. On SESSION_USED / SESSION_RESTORED / SESSION_RELEASED (client concern 8.D),
   * the appointment's status before and after: `from` is null when the appointment already had its status when it was
   * added to the package, and `to` is null when it was taken out, or "DELETED" when it was deleted.
   */
  status?: { from: string | null; to: string | null };
  /** On a session event for a no-show: the clinic rule that was applied, COUNTS (session used) or RETURNS (given back). */
  no_show_rule?: 'COUNTS' | 'RETURNS';
  items?:
    | PrivatePackageItemChange[]
    | {
        added?: PrivatePackageItemChange[];
        removed?: PrivatePackageItemChange[];
        quantity_changed?: PrivatePackageItemChange[];
      };
  service?: string;
  session?: string;
  /** On CREATED: the clinic package the patient's package was copied from. */
  clinic_package?: { id: number; name: string };
  /** On CREATED: the last day a session can be used (ISO date). */
  expires_on?: string;
  /**
   * On APPOINTMENT_ASSIGNED and APPOINTMENT_UNASSIGNED (client concern 8.B): the appointment's date (ISO) and start
   * time ("HH:MM"), and the clinical case it belonged to at that moment, or null when it had none. Entries written
   * before 2026-12-26 do not have these keys.
   */
  appointment_date?: string;
  appointment_time?: string | null;
  case?: { id: number; title: string } | null;
  /**
   * On PAYMENT_RECORDED, REFUND_ISSUED and BALANCE_ADJUSTED (client concern 8.E): the amount (positive), how it was paid
   * or returned, the receipt, and where the invoice stood afterwards.
   */
  amount?: string;
  method?: string;
  receipt_number?: string;
  reference_number?: string;
  /** On PAYMENT_RECORDED: the note typed with the payment, empty when there was none. */
  payment_note?: string;
  /** On REFUND_ISSUED: whether the invoice also dropped by the refunded amount. */
  lowered_price?: boolean;
  invoice_number?: string;
  invoice_total_before?: string;
  invoice_total?: string;
  paid?: string;
  balance_due?: string;
  payment_status?: PackagePaymentStatus;
}

export interface PrivatePackageHistoryEntry {
  id: number;
  action: string;
  action_display: string;
  user: number | null;
  user_name: string | null;
  appointment: number | null;
  changes: PrivatePackageChanges;
  reason: string;
  created_at: string;
}

/** The clinical case an appointment belongs to, as shown beside a used session. */
export interface PrivatePackageSessionCase {
  id: number;
  title: string;
  status: 'OPEN' | 'DISCHARGED';
  is_archived: boolean;
}

/**
 * One session in use (client concern 8.B): the appointment that holds it and the clinical case that appointment belongs
 * to, if any. The package belongs to the patient, so the cases differ from row to row and a row can have none.
 */
export interface PrivatePackageUsedSession {
  id: number;
  appointment: number;
  appointment_date: string;
  /** "HH:MM:SS" */
  appointment_start_time: string;
  appointment_status: string;
  appointment_status_display: string;
  /**
   * COMPLETED (deducted), NO_SHOW (deducted because the clinic counts a no-show) or BOOKED (held, not deducted yet).
   * Cancelled appointments and returned no-shows are not listed at all (client concern 8.D).
   */
  session_state: 'COMPLETED' | 'NO_SHOW' | 'BOOKED';
  /** A booked session whose appointment date has passed without the appointment being marked Completed or Cancelled. */
  is_overdue: boolean;
  service: number;
  service_name: string;
  service_color: string;
  practitioner_name: string | null;
  case: PrivatePackageSessionCase | null;
  assigned_by_name: string | null;
  assigned_at: string;
}

// Who may do what (client concern 8.G) lives in `privatePackageRights.ts`, which has no network code so it can be tested on
// its own. Superseded (2026-12-28): the role list that used to be here let a Practitioner add and edit packages.

/** Extract a readable message from a DRF error response. */
export const privatePackageErrorMessage = (error: unknown, fallback: string): string => {
  const data = (error as { response?: { data?: unknown } } | null)?.response?.data;
  if (!data) return fallback;
  if (typeof data === 'string') return data;
  if (typeof data !== 'object') return fallback;
  const record = data as Record<string, unknown>;
  if (typeof record.detail === 'string') return record.detail;
  const first = Object.values(record)[0];
  if (Array.isArray(first) && typeof first[0] === 'string') return first[0];
  if (typeof first === 'string') return first;
  return fallback;
};

export const getPrivatePackages = async (patientId: number): Promise<PrivatePackage[]> => {
  const response = await axiosInstance.get(BASE_URL, { params: { patient: patientId, page_size: 100 } });
  return response.data.results ?? response.data;
};

export const createPrivatePackage = async (data: CreatePrivatePackageData): Promise<PrivatePackage> => {
  const response = await axiosInstance.post(BASE_URL, data);
  return response.data;
};

export const updatePrivatePackage = async (id: number, data: UpdatePrivatePackageData): Promise<PrivatePackage> => {
  const response = await axiosInstance.patch(`${BASE_URL}${id}/`, data);
  return response.data;
};

/**
 * Change how many sessions each service of the package has (client concern 8.G). Owner only, and a reason is required: the
 * change, who made it, when and why are kept in the package history. Returns the refreshed package row.
 */
export const adjustPackageSessions = async (id: number, data: AdjustPackageSessionsData): Promise<PrivatePackage> => {
  const response = await axiosInstance.post(`${BASE_URL}${id}/adjust-sessions/`, data);
  return response.data;
};

export const getPrivatePackageHistory = async (id: number): Promise<PrivatePackageHistoryEntry[]> => {
  const response = await axiosInstance.get(`${BASE_URL}${id}/history/`);
  return response.data;
};

/** The sessions of a package that are in use, with the appointment and clinical case of each. */
export const getPrivatePackageUsedSessions = async (id: number): Promise<PrivatePackageUsedSession[]> => {
  const response = await axiosInstance.get(`${BASE_URL}${id}/used-sessions/`);
  return response.data;
};

export const assignAppointmentToPackage = async (
  packageId: number,
  appointmentId: number,
  reason?: string,
): Promise<PrivatePackage> => {
  const response = await axiosInstance.post(`${BASE_URL}${packageId}/assign-appointment/`, {
    appointment: appointmentId,
    ...(reason ? { reason } : {}),
  });
  return response.data;
};

export const unassignAppointmentFromPackage = async (
  packageId: number,
  appointmentId: number,
  reason?: string,
): Promise<PrivatePackage> => {
  const response = await axiosInstance.post(`${BASE_URL}${packageId}/unassign-appointment/`, {
    appointment: appointmentId,
    ...(reason ? { reason } : {}),
  });
  return response.data;
};

// ── The clinic's package rules (client concerns 8.D and 8.E) ─────────────────

/** What a no-show does to a package: COUNTS uses a session (the default), RETURNS gives the session back. */
export type NoShowPolicy = 'COUNTS' | 'RETURNS';

/**
 * Whether a package that is not fully paid may be used (client concern 8.E). ANY (the default) is how packages always
 * worked; PARTIAL needs a first payment; FULL needs the invoice paid in full. It is checked only when an appointment is
 * added to a package, never when an appointment is booked or completed.
 */
export type PaymentPolicy = 'ANY' | 'PARTIAL' | 'FULL';

export interface ClinicPackageSettings {
  no_show_policy: NoShowPolicy;
  payment_policy: PaymentPolicy;
  modified_by: number | null;
  modified_by_name: string | null;
  updated_at: string;
}

/** Anyone signed in may read the clinic's rules; only an Owner or Branch Manager may change them. */
export const getClinicPackageSettings = async (): Promise<ClinicPackageSettings> => {
  const response = await axiosInstance.get('/package-settings/');
  return response.data;
};

export const updateClinicPackageSettings = async (
  data: { no_show_policy?: NoShowPolicy; payment_policy?: PaymentPolicy },
): Promise<ClinicPackageSettings> => {
  const response = await axiosInstance.patch('/package-settings/', data);
  return response.data;
};

// ── Money on a package (client concern 8.E) ─────────────────────────────────

/** How a payment or refund was made. The values are the billing module's own payment methods. */
export type PackagePaymentMethod =
  | 'CASH'
  | 'GCASH'
  | 'PAYMAYA'
  | 'CREDIT_CARD'
  | 'DEBIT_CARD'
  | 'BANK_TRANSFER'
  | 'CHECK';

/** One row of the payment history: a payment, or a refund (a negative amount). */
export interface PackagePaymentRow {
  id: number;
  receipt_number: string;
  /** ISO calendar date. */
  payment_date: string;
  /** Negative for a refund. */
  amount: string;
  kind: 'PAYMENT' | 'REFUND';
  payment_method: PackagePaymentMethod;
  method_display: string;
  bank_name: string;
  bank_display: string;
  reference_number: string;
  notes: string;
  received_by_name: string | null;
  created_at: string;
}

/** A line that lowered the package price: a refund line or an adjustment. `amount` is negative. */
export interface PackageCreditLine {
  id: number;
  description: string;
  amount: string;
  created_at: string;
}

export interface PackageMoneySummary {
  invoice_number: string | null;
  /** The agreed package price. */
  price: string;
  /** What the invoice says is owed in total, after any refund or adjustment lowered it. */
  invoice_total: string;
  /** Payments received, before refunds. */
  received: string;
  refunded: string;
  /** Received less refunded. */
  paid: string;
  outstanding: string;
  payment_status: PackagePaymentStatus;
}

/** What every money endpoint returns: the refreshed package row, its figures and its payment history. */
export interface PackageMoney {
  package: PrivatePackage;
  summary: PackageMoneySummary;
  payments: PackagePaymentRow[];
  adjustments: PackageCreditLine[];
}

export interface RecordPackagePaymentData {
  amount: string;
  payment_method: PackagePaymentMethod;
  /** ISO calendar date; the server uses today when it is left out, and refuses a future date. */
  payment_date?: string;
  bank_name?: string;
  reference_number?: string;
  notes?: string;
}

export interface RefundPackageData {
  amount: string;
  payment_method: PackagePaymentMethod;
  reason: string;
  payment_date?: string;
  bank_name?: string;
  reference_number?: string;
  /** True (the default) takes the same amount off the package invoice, so nothing is owed again. */
  lower_price?: boolean;
}

export interface AdjustPackageBalanceData {
  amount: string;
  reason: string;
}

/** The package's money and payment history. Needs invoices: view. */
export const getPackageMoney = async (id: number): Promise<PackageMoney> => {
  const response = await axiosInstance.get(`${BASE_URL}${id}/payments/`);
  return response.data;
};

/** Record a full or part payment on the package invoice. Needs invoices: edit (Owner, Branch Manager, Staff, Finance). */
export const recordPackagePayment = async (id: number, data: RecordPackagePaymentData): Promise<PackageMoney> => {
  const response = await axiosInstance.post(`${BASE_URL}${id}/payments/`, data);
  return response.data;
};

/** Hand money back to the patient. Owner only. */
export const refundPackage = async (id: number, data: RefundPackageData): Promise<PackageMoney> => {
  const response = await axiosInstance.post(`${BASE_URL}${id}/refund/`, data);
  return response.data;
};

/** Lower what is owed with no money moving (a write-off or one-off discount). Owner only. */
export const adjustPackageBalance = async (id: number, data: AdjustPackageBalanceData): Promise<PackageMoney> => {
  const response = await axiosInstance.post(`${BASE_URL}${id}/adjust-balance/`, data);
  return response.data;
};
