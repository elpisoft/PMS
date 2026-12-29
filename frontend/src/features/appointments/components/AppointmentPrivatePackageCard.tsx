import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Package, CheckCircle2, CircleAlert, Info, RotateCcw } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
import type { Appointment } from '@/types';
import { getAppointment } from '../appointment.api';
import {
  assignAppointmentToPackage,
  getPrivatePackages,
  privatePackageErrorMessage,
  unassignAppointmentFromPackage,
} from '@/features/patients/privatePackages.api';
import { canManagePrivatePackages } from '@/features/patients/privatePackageRights';
import {
  appointmentSessionCopy,
  choosePackagesFor,
  noPackageMessage,
  packageChoiceLabel,
  removeFromPackageQuestion,
} from '@/features/patients/privatePackageSessions';
import type { AppointmentSessionCopy } from '@/features/patients/privatePackageSessions';

const TONE: Record<
  AppointmentSessionCopy['tone'],
  { box: string; title: string; text: string; icon: string; Icon: React.ElementType }
> = {
  held: { box: 'bg-sky-50 border-sky-200', title: 'text-sky-900', text: 'text-sky-800', icon: 'text-sky-600', Icon: Package },
  done: { box: 'bg-emerald-50 border-emerald-200', title: 'text-emerald-900', text: 'text-emerald-800', icon: 'text-emerald-600', Icon: CheckCircle2 },
  warn: { box: 'bg-amber-50 border-amber-200', title: 'text-amber-900', text: 'text-amber-800', icon: 'text-amber-600', Icon: CircleAlert },
  off: { box: 'bg-gray-50 border-gray-200', title: 'text-gray-900', text: 'text-gray-600', icon: 'text-gray-500', Icon: RotateCcw },
};

interface AppointmentPrivatePackageCardProps {
  appointment: Appointment;
  /** True once the appointment has an invoice (assignment is then locked). */
  hasInvoice: boolean;
  /** Receives the refreshed appointment after an assign / remove. */
  onChanged: (updated: Appointment) => void;
}

/**
 * Explicit, staff-controlled link between an appointment and one of the patient's Private Package Sessions (decision
 * D1). Nothing here happens automatically: adding the appointment books a session for it, and the session is used when
 * the appointment is marked Completed (client concern 8.D).
 */
export const AppointmentPrivatePackageCard: React.FC<AppointmentPrivatePackageCardProps> = ({
  appointment,
  hasInvoice,
  onChanged,
}) => {
  const { user } = useAuthStore();
  const queryClient = useQueryClient();
  const canManage = canManagePrivatePackages(user);
  const [selectedPackage, setSelectedPackage] = useState<string>('');

  const isAssigned = !!appointment.private_package_id;
  const isCancelled = appointment.status === 'CANCELLED';

  const { data: packages = [] } = useQuery({
    queryKey: ['private-packages', appointment.patient],
    queryFn: () => getPrivatePackages(appointment.patient),
    enabled: !isAssigned,
  });

  // A package can be used only for the services it includes, while it has a session left and has not expired. A patient
  // can hold several (even two purchases of the same package), so the oldest purchase is listed first (client concern 8.B).
  const activePackages = packages.filter((p) => p.status === 'ACTIVE');
  const choices = choosePackagesFor(packages, appointment.service);
  const eligible = choices.eligible;

  const refresh = async () => {
    const updated = await getAppointment(appointment.id);
    onChanged(updated);
    queryClient.invalidateQueries({ queryKey: ['private-packages', appointment.patient] });
    queryClient.invalidateQueries({ queryKey: ['private-package-used-sessions'] });
    queryClient.invalidateQueries({ queryKey: ['appointments'] });
    queryClient.invalidateQueries({ queryKey: ['diary-appointments'] });
  };

  const assign = useMutation({
    mutationFn: () => assignAppointmentToPackage(Number(selectedPackage), appointment.id),
    onSuccess: async () => {
      toast.success('Appointment added to the Private Package Session');
      setSelectedPackage('');
      await refresh();
    },
    onError: (err) => toast.error(privatePackageErrorMessage(err, 'Could not add the appointment to the package.')),
  });

  const unassign = useMutation({
    mutationFn: () => unassignAppointmentFromPackage(appointment.private_package_id as number, appointment.id),
    onSuccess: async () => {
      toast.success('Appointment removed from the package');
      await refresh();
    },
    onError: (err) => toast.error(privatePackageErrorMessage(err, 'Could not remove the appointment from the package.')),
  });

  // Already part of a package
  if (isAssigned) {
    const copy = appointmentSessionCopy(appointment.private_package_session_state) ?? appointmentSessionCopy('BOOKED')!;
    const tone = TONE[copy.tone];
    const keepsSession = ['BOOKED', 'COMPLETED', 'NO_SHOW_USED'].includes(appointment.private_package_session_state ?? 'BOOKED');
    return (
      <div className={`border rounded-xl p-4 ${tone.box}`}>
        <div className="flex items-start justify-between gap-3 flex-wrap">
          <div className="flex items-start gap-3 min-w-0">
            <tone.Icon className={`w-5 h-5 mt-0.5 shrink-0 ${tone.icon}`} />
            <div className="min-w-0">
              <p className={`text-sm font-semibold ${tone.title}`}>{copy.title}</p>
              <p className={`text-xs truncate ${tone.text}`}>{appointment.private_package_title}</p>
              <p className={`text-xs mt-0.5 ${tone.text}`}>{copy.detail}</p>
              {keepsSession && <p className={`text-xs mt-0.5 ${tone.text}`}>This appointment has no service charge.</p>}
            </div>
          </div>
          {canManage && (
            <button
              type="button"
              onClick={() => {
                if (window.confirm(removeFromPackageQuestion(appointment.private_package_session_state))) {
                  unassign.mutate();
                }
              }}
              disabled={hasInvoice || unassign.isPending}
              title={hasInvoice ? 'This appointment already has an invoice' : undefined}
              className="px-3 py-1.5 text-xs font-medium text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {unassign.isPending ? 'Removing…' : 'Remove from package'}
            </button>
          )}
        </div>
        {hasInvoice && (
          <p className={`mt-2 text-xs flex items-start gap-1.5 ${tone.text}`}>
            <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" />
            An invoice exists for this appointment, so the package assignment can no longer be removed.
          </p>
        )}
      </div>
    );
  }

  // Not assigned: only show the card when it could be useful
  if (isCancelled || activePackages.length === 0) return null;

  return (
    <div className="bg-white border border-gray-200 rounded-xl p-4">
      <div className="flex items-center gap-2 mb-2">
        <Package className="w-4 h-4 text-sky-600" />
        <p className="text-sm font-semibold text-gray-900">Private Package Session</p>
      </div>

      {hasInvoice ? (
        <p className="text-xs text-gray-500 flex items-start gap-1.5">
          <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" />
          This appointment already has an invoice and can no longer be added to a package.
        </p>
      ) : !canManage ? (
        <p className="text-xs text-gray-500">
          This patient has an active package. Front desk, a Branch Manager or the Owner can add this appointment to it.
        </p>
      ) : eligible.length === 0 ? (
        <p className="text-xs text-gray-500">{noPackageMessage(choices, appointment.service_name)}</p>
      ) : (
        <div className="flex flex-col sm:flex-row gap-2">
          <select
            value={selectedPackage}
            onChange={(e) => setSelectedPackage(e.target.value)}
            className="flex-1 px-3 py-2 border border-gray-300 rounded-xl text-sm focus:ring-2 focus:ring-sky-500 focus:border-sky-500 outline-none"
            aria-label="Private Package Session"
          >
            <option value="">Not part of a package</option>
            {eligible.map((p) => (
              <option key={p.id} value={p.id}>
                {packageChoiceLabel(p, appointment.service)}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => assign.mutate()}
            disabled={!selectedPackage || assign.isPending}
            className="px-4 py-2 text-sm font-medium text-white bg-sky-600 rounded-xl hover:bg-sky-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {assign.isPending ? 'Adding…' : 'Add to package'}
          </button>
        </div>
      )}
      {/* Packages the clinic's payment rule holds back (client concern 8.E): said out loud, so a package that is simply
          missing from the list does not look like a fault. */}
      {!hasInvoice && canManage && choices.awaitingPayment.length > 0 && (
        <ul className="mt-2 space-y-1.5" aria-label="Packages waiting for payment">
          {choices.awaitingPayment.map((p) => (
            <li
              key={p.id}
              className="text-xs text-orange-900 bg-orange-50 border border-orange-200 rounded-lg px-3 py-2 flex items-start gap-1.5"
            >
              <Info className="w-3.5 h-3.5 mt-0.5 shrink-0 text-orange-600" />
              <span>
                <span className="font-semibold">{p.title}</span> is waiting for payment.{' '}
                {p.payment_block_reason ?? "The clinic's payment rule holds it back until the payment is recorded."}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-gray-400">
        Nothing is applied automatically. Adding this appointment books one session and removes its service charge. The
        session is used when the appointment is marked Completed, and given back if it is cancelled.
      </p>
    </div>
  );
};
