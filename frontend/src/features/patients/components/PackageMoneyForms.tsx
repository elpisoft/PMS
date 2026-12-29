import React, { useId, useState } from 'react';
import toast from 'react-hot-toast';
import { useMutation } from '@tanstack/react-query';
import { format } from 'date-fns';
import { Loader2, TriangleAlert } from 'lucide-react';
import {
  adjustPackageBalance,
  privatePackageErrorMessage,
  recordPackagePayment,
  refundPackage,
} from '../privatePackages.api';
import type { PackageMoney, PackageMoneySummary, PackagePaymentMethod, PrivatePackage } from '../privatePackages.api';
import {
  BANK_OPTIONS,
  PAYMENT_METHOD_OPTIONS,
  formatPeso,
  methodAsksForBank,
  parseMoneyInput,
  previewAdjustment,
  previewLine,
  previewRefund,
} from '../privatePackagePayments';

/**
 * The three money forms of a package (client concern 8.E, 2026-12-26): record a payment, refund, and lower what is owed.
 * They only collect and check what is typed; the server applies every rule again and decides who may do what: the Owner,
 * Branch Manager, Staff and Finance record payments, and only the Owner refunds or lowers the balance.
 */

const INPUT =
  'w-full px-3 py-2 border border-gray-300 rounded-xl text-sm focus:ring-sky-500 focus:border-sky-500 disabled:bg-gray-50';

const today = () => format(new Date(), 'yyyy-MM-dd');

interface FieldProps {
  label: string;
  htmlFor: string;
  hint?: string;
  children: React.ReactNode;
}

const Field: React.FC<FieldProps> = ({ label, htmlFor, hint, children }) => (
  <div>
    <label htmlFor={htmlFor} className="block text-xs font-medium text-gray-700 mb-1">
      {label}
    </label>
    {children}
    {hint && <p className="text-xs text-gray-500 mt-1">{hint}</p>}
  </div>
);

interface FormProps {
  pkg: PrivatePackage;
  summary: PackageMoneySummary;
  onSaved: (money: PackageMoney) => void;
  onCancel: () => void;
}

const FormShell: React.FC<{
  title: string;
  error: string | null;
  submitLabel: string;
  submitStyle?: string;
  pending: boolean;
  onSubmit: (event: React.FormEvent) => void;
  onCancel: () => void;
  children: React.ReactNode;
}> = ({ title, error, submitLabel, submitStyle = 'bg-sky-600 hover:bg-sky-700', pending, onSubmit, onCancel, children }) => (
  <form onSubmit={onSubmit} noValidate className="border border-sky-200 bg-sky-50/40 rounded-2xl p-4 space-y-3">
    <h4 className="text-sm font-semibold text-gray-900">{title}</h4>
    {children}
    {error && (
      <p role="alert" className="flex items-start gap-2 text-sm text-red-700 bg-red-50 border border-red-200 rounded-xl px-3 py-2">
        <TriangleAlert className="w-4 h-4 mt-0.5 shrink-0" />
        {error}
      </p>
    )}
    <div className="flex items-center justify-end gap-2">
      <button
        type="button"
        onClick={onCancel}
        disabled={pending}
        className="px-4 py-2 text-sm font-medium text-gray-700 rounded-xl border border-gray-200 bg-white hover:bg-gray-50 disabled:opacity-50"
      >
        Cancel
      </button>
      <button
        type="submit"
        disabled={pending}
        className={`inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white rounded-xl disabled:opacity-60 ${submitStyle}`}
      >
        {pending && <Loader2 className="w-4 h-4 animate-spin" />}
        {submitLabel}
      </button>
    </div>
  </form>
);

/** Method, then the bank for a transfer or check, then the reference: the same three fields for a payment and a refund. */
const MethodFields: React.FC<{
  idPrefix: string;
  method: PackagePaymentMethod;
  onMethod: (method: PackagePaymentMethod) => void;
  bank: string;
  onBank: (bank: string) => void;
  reference: string;
  onReference: (reference: string) => void;
  methodLabel: string;
}> = ({ idPrefix, method, onMethod, bank, onBank, reference, onReference, methodLabel }) => (
  <>
    <Field label={methodLabel} htmlFor={`${idPrefix}-method`}>
      <select
        id={`${idPrefix}-method`}
        value={method}
        onChange={(e) => onMethod(e.target.value as PackagePaymentMethod)}
        className={INPUT}
      >
        {PAYMENT_METHOD_OPTIONS.map((m) => (
          <option key={m.value} value={m.value}>
            {m.label}
          </option>
        ))}
      </select>
    </Field>
    {methodAsksForBank(method) && (
      <Field label="Bank (optional)" htmlFor={`${idPrefix}-bank`}>
        <select id={`${idPrefix}-bank`} value={bank} onChange={(e) => onBank(e.target.value)} className={INPUT}>
          <option value="">Not given</option>
          {BANK_OPTIONS.map((b) => (
            <option key={b.value} value={b.value}>
              {b.label}
            </option>
          ))}
        </select>
      </Field>
    )}
    <Field label="Reference number (optional)" htmlFor={`${idPrefix}-reference`}>
      <input
        id={`${idPrefix}-reference`}
        type="text"
        maxLength={100}
        value={reference}
        onChange={(e) => onReference(e.target.value)}
        className={INPUT}
      />
    </Field>
  </>
);

// ── Record a payment ─────────────────────────────────────────────────────────

export const RecordPaymentForm: React.FC<FormProps> = ({ summary, pkg, onSaved, onCancel }) => {
  const id = useId();
  const [amount, setAmount] = useState(Number(summary.outstanding) > 0 ? Number(summary.outstanding).toFixed(2) : '');
  const [method, setMethod] = useState<PackagePaymentMethod>('CASH');
  const [bank, setBank] = useState('');
  const [reference, setReference] = useState('');
  const [date, setDate] = useState(today());
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: (value: string) =>
      recordPackagePayment(pkg.id, {
        amount: value,
        payment_method: method,
        payment_date: date || undefined,
        bank_name: methodAsksForBank(method) ? bank : '',
        reference_number: reference.trim(),
        notes: note.trim(),
      }),
    onSuccess: (money) => {
      toast.success(`Payment recorded. Receipt ${money.payments[0]?.receipt_number ?? ''}`.trim());
      onSaved(money);
    },
    onError: (err) => setError(privatePackageErrorMessage(err, 'Could not record the payment. Please try again.')),
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const parsed = parseMoneyInput(amount, summary.outstanding);
    if (!parsed.ok) return setError(parsed.message);
    if (date > today()) return setError("The date can't be in the future.");
    setError(null);
    save.mutate(parsed.value);
  };

  return (
    <FormShell
      title="Record a payment"
      error={error}
      submitLabel="Record payment"
      pending={save.isPending}
      onSubmit={submit}
      onCancel={onCancel}
    >
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Amount (₱)" htmlFor={`${id}-amount`} hint={`Up to ${formatPeso(summary.outstanding)}, what is still owed.`}>
          <input
            id={`${id}-amount`}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className={INPUT}
          />
        </Field>
        <Field label="Payment date" htmlFor={`${id}-date`}>
          <input
            id={`${id}-date`}
            type="date"
            max={today()}
            value={date}
            onChange={(e) => setDate(e.target.value)}
            className={INPUT}
          />
        </Field>
        <MethodFields
          idPrefix={id}
          method={method}
          onMethod={setMethod}
          bank={bank}
          onBank={setBank}
          reference={reference}
          onReference={setReference}
          methodLabel="Paid by"
        />
      </div>
      <Field label="Note (optional)" htmlFor={`${id}-note`}>
        <textarea
          id={`${id}-note`}
          rows={2}
          maxLength={500}
          value={note}
          onChange={(e) => setNote(e.target.value)}
          className={INPUT}
        />
      </Field>
    </FormShell>
  );
};

// ── Refund (Owner) ───────────────────────────────────────────────────────────

export const RefundForm: React.FC<FormProps> = ({ summary, pkg, onSaved, onCancel }) => {
  const id = useId();
  const [amount, setAmount] = useState('');
  const [method, setMethod] = useState<PackagePaymentMethod>('CASH');
  const [bank, setBank] = useState('');
  const [reference, setReference] = useState('');
  const [reason, setReason] = useState('');
  const [lowerPrice, setLowerPrice] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const parsed = parseMoneyInput(amount, summary.paid);
  const shown = parsed.ok ? previewRefund(summary, parsed.value, lowerPrice) : null;

  const save = useMutation({
    mutationFn: (value: string) =>
      refundPackage(pkg.id, {
        amount: value,
        payment_method: method,
        bank_name: methodAsksForBank(method) ? bank : '',
        reference_number: reference.trim(),
        reason: reason.trim(),
        lower_price: lowerPrice,
      }),
    onSuccess: (money) => {
      toast.success(`Refund recorded. Receipt ${money.payments[0]?.receipt_number ?? ''}`.trim());
      onSaved(money);
    },
    onError: (err) => setError(privatePackageErrorMessage(err, 'Could not record the refund. Please try again.')),
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!parsed.ok) return setError(parsed.message);
    if (!reason.trim()) return setError('A reason is required.');
    setError(null);
    save.mutate(parsed.value);
  };

  return (
    <FormShell
      title="Refund money to the patient"
      error={error}
      submitLabel={parsed.ok ? `Refund ${formatPeso(parsed.value)}` : 'Refund'}
      submitStyle="bg-red-600 hover:bg-red-700"
      pending={save.isPending}
      onSubmit={submit}
      onCancel={onCancel}
    >
      <p className="text-xs text-gray-600">
        Only an Owner can refund. A refund is kept in the payment history and cannot be edited or removed; a mistake is
        corrected with another entry.
      </p>
      <div className="grid sm:grid-cols-2 gap-3">
        <Field label="Amount to refund (₱)" htmlFor={`${id}-amount`} hint={`Up to ${formatPeso(summary.paid)}, what has been paid.`}>
          <input
            id={`${id}-amount`}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            className={INPUT}
          />
        </Field>
        <MethodFields
          idPrefix={id}
          method={method}
          onMethod={setMethod}
          bank={bank}
          onBank={setBank}
          reference={reference}
          onReference={setReference}
          methodLabel="Refunded by"
        />
      </div>
      <Field label="Reason" htmlFor={`${id}-reason`} hint="Required. It is saved in the package history.">
        <textarea
          id={`${id}-reason`}
          rows={2}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className={INPUT}
        />
      </Field>
      <label className="flex items-start gap-2 text-sm text-gray-800 cursor-pointer">
        <input
          type="checkbox"
          checked={lowerPrice}
          onChange={(e) => setLowerPrice(e.target.checked)}
          className="mt-0.5 h-4 w-4 rounded text-sky-600 focus:ring-sky-500"
        />
        <span>
          Also lower the package price by this amount
          <span className="block text-xs text-gray-500 mt-0.5">
            Keep this ticked when the money is for sessions that were not used, so nothing is owed again. Untick it for a
            payment that was entered by mistake: the price stays and the unpaid amount shows again.
          </span>
        </span>
      </label>
      {shown && (
        <p className={`text-xs rounded-xl px-3 py-2 ${shown.voided ? 'bg-amber-50 text-amber-900 border border-amber-200' : 'bg-white text-gray-700 border border-gray-200'}`}>
          {previewLine(shown)}
        </p>
      )}
    </FormShell>
  );
};

// ── Lower what is owed (Owner) ───────────────────────────────────────────────

export const AdjustBalanceForm: React.FC<FormProps> = ({ summary, pkg, onSaved, onCancel }) => {
  const id = useId();
  const [amount, setAmount] = useState('');
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);

  const parsed = parseMoneyInput(amount, summary.outstanding);
  const shown = parsed.ok ? previewAdjustment(summary, parsed.value) : null;

  const save = useMutation({
    mutationFn: (value: string) => adjustPackageBalance(pkg.id, { amount: value, reason: reason.trim() }),
    onSuccess: (money) => {
      toast.success('The amount owed was lowered.');
      onSaved(money);
    },
    onError: (err) => setError(privatePackageErrorMessage(err, 'Could not lower the amount owed. Please try again.')),
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!parsed.ok) return setError(parsed.message);
    if (!reason.trim()) return setError('A reason is required.');
    setError(null);
    save.mutate(parsed.value);
  };

  return (
    <FormShell
      title="Lower what is owed"
      error={error}
      submitLabel={parsed.ok ? `Lower by ${formatPeso(parsed.value)}` : 'Lower the amount owed'}
      pending={save.isPending}
      onSubmit={submit}
      onCancel={onCancel}
    >
      <p className="text-xs text-gray-600">
        Only an Owner can do this. It takes an amount off the package invoice, for a write-off or a one-off discount, and no
        money moves. It can never take the price below what was already paid.
      </p>
      <Field label="Amount to take off (₱)" htmlFor={`${id}-amount`} hint={`Up to ${formatPeso(summary.outstanding)}, what is still owed.`}>
        <input
          id={`${id}-amount`}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          className={INPUT}
        />
      </Field>
      <Field label="Reason" htmlFor={`${id}-reason`} hint="Required. It is saved in the package history.">
        <textarea
          id={`${id}-reason`}
          rows={2}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          className={INPUT}
        />
      </Field>
      {shown && (
        <p className={`text-xs rounded-xl px-3 py-2 ${shown.voided ? 'bg-amber-50 text-amber-900 border border-amber-200' : 'bg-white text-gray-700 border border-gray-200'}`}>
          {previewLine(shown)}
        </p>
      )}
    </FormShell>
  );
};
