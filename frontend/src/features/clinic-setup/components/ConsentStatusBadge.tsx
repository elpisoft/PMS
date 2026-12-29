import React from 'react';
import { CheckCircle2, CircleDashed, MinusCircle } from 'lucide-react';
import type { ClinicConsentFormStatus } from '@/features/clinics/clinic.api';
import { STATUS_LABEL } from './consentForm.helpers';

const STYLE: Record<ClinicConsentFormStatus, { box: string; icon: React.ReactNode }> = {
  NOT_CONFIGURED: {
    box: 'bg-amber-50 text-amber-800 border-amber-200',
    icon: <CircleDashed className="w-3.5 h-3.5" aria-hidden />,
  },
  ENABLED: {
    box: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    icon: <CheckCircle2 className="w-3.5 h-3.5" aria-hidden />,
  },
  DISABLED: {
    box: 'bg-gray-50 text-gray-600 border-gray-200',
    icon: <MinusCircle className="w-3.5 h-3.5" aria-hidden />,
  },
};

/** One badge for the three states, used on every screen that shows a consent form's status. */
export const ConsentStatusBadge: React.FC<{ status: ClinicConsentFormStatus }> = ({ status }) => (
  <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium border ${STYLE[status].box}`}>
    {STYLE[status].icon}
    {STATUS_LABEL[status]}
  </span>
);
