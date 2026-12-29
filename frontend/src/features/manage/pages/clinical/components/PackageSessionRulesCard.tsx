import React from 'react';
import toast from 'react-hot-toast';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { format } from 'date-fns';
import { Info, Loader2 } from 'lucide-react';
import {
  getClinicPackageSettings,
  privatePackageErrorMessage,
  updateClinicPackageSettings,
} from '@/features/patients/privatePackages.api';
import type { NoShowPolicy, PaymentPolicy } from '@/features/patients/privatePackages.api';
import { PAYMENT_POLICY_OPTIONS } from '@/features/patients/privatePackagePayments';
import { NO_SHOW_POLICY_OPTIONS } from '@/features/patients/privatePackageSessions';

const SETTINGS_KEY = ['package-settings'] as const;

interface PackageSessionRulesCardProps {
  /** Owner and Branch Manager may change the rule; everyone else reads it. */
  canManage: boolean;
}

/**
 * Manage > Clinical > Clinic Packages > Session rules (client concerns 8.D and 8.E, 2026-12-26).
 *
 * How a package session is used is fixed: it is booked when an appointment is added to the package and used when that
 * appointment is marked Completed. The clinic makes two choices: what a no-show does, and whether a package that is not
 * fully paid may be used. Both belong to the whole clinic (all its branches). A no-show rule applies to no-shows from the
 * moment it is changed; the payment rule is checked only when staff add an appointment to a package, never when an
 * appointment is completed, so payment can never stop clinical work.
 */
export const PackageSessionRulesCard: React.FC<PackageSessionRulesCardProps> = ({ canManage }) => {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useQuery({ queryKey: SETTINGS_KEY, queryFn: getClinicPackageSettings });

  const save = useMutation({
    mutationFn: (change: { no_show_policy: NoShowPolicy } | { payment_policy: PaymentPolicy }) =>
      updateClinicPackageSettings(change),
    onSuccess: (saved, change) => {
      queryClient.setQueryData(SETTINGS_KEY, saved);
      toast.success(
        'payment_policy' in change
          ? 'Saved. This applies when an appointment is added to a package from now on.'
          : 'Saved. This applies to no-shows from now on.',
      );
    },
    onError: (err) => toast.error(privatePackageErrorMessage(err, 'Could not save the rule. Please try again.')),
  });

  return (
    <section aria-labelledby="package-session-rules" className="bg-white border border-gray-200 rounded-2xl p-5 space-y-4">
      <div>
        <h2 id="package-session-rules" className="text-base font-semibold text-gray-900">
          Session rules
        </h2>
        <p className="text-sm text-gray-500 mt-1 max-w-3xl">
          A package session is <span className="font-medium text-gray-700">booked</span> when staff add an appointment to the
          package, and <span className="font-medium text-gray-700">used</span> when that appointment is marked Completed.
          Cancelling the appointment, or removing it from the package, gives the session back.
        </p>
      </div>

      <fieldset className="space-y-2" disabled={!canManage || save.isPending || isLoading || isError}>
        <legend className="text-sm font-medium text-gray-900 mb-1">What should a no-show do to a package?</legend>
        {NO_SHOW_POLICY_OPTIONS.map((option) => {
          const selected = data?.no_show_policy === option.value;
          return (
            <label
              key={option.value}
              className={`flex items-start gap-3 p-3 rounded-xl border cursor-pointer transition-colors ${
                selected ? 'border-teal-500 bg-teal-50/50' : 'border-gray-200 hover:bg-gray-50'
              } ${!canManage ? 'cursor-default' : ''}`}
            >
              <input
                type="radio"
                name="no-show-policy"
                value={option.value}
                checked={selected}
                onChange={() => save.mutate({ no_show_policy: option.value })}
                className="mt-0.5 h-4 w-4 text-teal-600 focus:ring-teal-500"
              />
              <span>
                <span className="block text-sm font-medium text-gray-900">{option.label}</span>
                <span className="block text-xs text-gray-500 mt-0.5">{option.description}</span>
              </span>
            </label>
          );
        })}
      </fieldset>

      <fieldset className="space-y-2" disabled={!canManage || save.isPending || isLoading || isError}>
        <legend className="text-sm font-medium text-gray-900 mb-1">When may a package be used while it is not fully paid?</legend>
        <p className="text-xs text-gray-500 mb-2 max-w-3xl">
          This is checked when staff add an appointment to a package. It never stops an appointment from being completed or a
          clinical note from being saved, and an appointment that was already added to the package stays.
        </p>
        {PAYMENT_POLICY_OPTIONS.map((option) => {
          const selected = data?.payment_policy === option.value;
          return (
            <label
              key={option.value}
              className={`flex items-start gap-3 p-3 rounded-xl border cursor-pointer transition-colors ${
                selected ? 'border-teal-500 bg-teal-50/50' : 'border-gray-200 hover:bg-gray-50'
              } ${!canManage ? 'cursor-default' : ''}`}
            >
              <input
                type="radio"
                name="payment-policy"
                value={option.value}
                checked={selected}
                onChange={() => save.mutate({ payment_policy: option.value })}
                className="mt-0.5 h-4 w-4 text-teal-600 focus:ring-teal-500"
              />
              <span>
                <span className="block text-sm font-medium text-gray-900">{option.label}</span>
                <span className="block text-xs text-gray-500 mt-0.5">{option.description}</span>
              </span>
            </label>
          );
        })}
      </fieldset>

      {isLoading && (
        <p className="flex items-center gap-2 text-xs text-gray-500">
          <Loader2 className="w-3.5 h-3.5 animate-spin" /> Loading the rules…
        </p>
      )}
      {isError && <p className="text-xs text-red-600">Could not load the rules. Refresh the page and try again.</p>}
      {!canManage && (
        <p className="flex items-start gap-2 text-xs text-sky-800">
          <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" />
          Only an Owner or Branch Manager can change these rules.
        </p>
      )}
      <p className="text-xs text-gray-500">
        A no-show change applies to no-shows from now on, and a no-show that already happened keeps the rule it was given. A
        payment rule change applies to the next appointment added to a package.
        {data?.modified_by_name && (
          <> Last changed by {data.modified_by_name} on {format(new Date(data.updated_at), 'MMM d, yyyy, h:mm a')}.</>
        )}
      </p>
    </section>
  );
};
