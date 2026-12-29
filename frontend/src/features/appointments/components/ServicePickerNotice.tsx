import React from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';
import {
  CLINIC_SERVICES_PATH, STAFF_PATH, otherDisciplinesSentence, type ServicePickerState,
} from '../servicePicker';

type NoticeState = Exclude<ServicePickerState, { kind: 'ready' }>;

type ServicePickerNoticeProps = {
  state: NoticeState;
  /** The practitioner whose discipline was used to match services, when there is one. */
  practitionerName?: string | null;
  /** The readable name of `state.discipline` (for example "Occupational Therapy"). */
  disciplineName?: string;
  /** False when the practitioner is set by the Diary (filter or column) and cannot be changed in this window. */
  canChangePractitioner?: boolean;
  onRetry?: () => void;
};

const Box: React.FC<{ kind: NoticeState['kind']; title: string; children: React.ReactNode }> = ({ kind, title, children }) => (
  <div className="bg-amber-50 border border-amber-200 rounded-xl p-4" data-service-notice={kind}>
    <div className="flex items-start gap-3">
      <AlertCircle className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
      <div className="space-y-1">
        <p className="text-sm font-semibold text-amber-800">{title}</p>
        {children}
      </div>
    </div>
  </div>
);

/** The Service part of the new-appointment window when there is no list of services to choose from. */
export const ServicePickerNotice: React.FC<ServicePickerNoticeProps> = ({
  state, practitionerName, disciplineName, canChangePractitioner = false, onRetry,
}) => {
  if (state.kind === 'loading') {
    return (
      <div className="flex items-center gap-2 py-2 text-sm text-gray-500" role="status" data-service-notice="loading">
        <div className="animate-spin rounded-full h-4 w-4 border-2 border-sky-600 border-t-transparent" />
        Loading services…
      </div>
    );
  }

  if (state.kind === 'failed') {
    return (
      <Box kind="failed" title="Could not load services">
        <p className="text-xs text-amber-700">Check your connection, then try again.</p>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1 text-xs text-sky-600 hover:text-sky-700 font-medium"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Try again
          </button>
        )}
      </Box>
    );
  }

  if (state.kind === 'no-services') {
    return (
      <Box kind="no-services" title="No services yet">
        <p className="text-xs text-amber-700">
          An Owner or Branch Manager can add services in <strong>{CLINIC_SERVICES_PATH}</strong>.
        </p>
      </Box>
    );
  }

  const discipline = disciplineName || state.discipline;
  const who = practitionerName ? `${practitionerName}'s` : "This practitioner's";
  return (
    <Box kind="none-for-discipline" title={`No services for ${discipline}`}>
      <p className="text-xs text-amber-700">
        {who} discipline is <strong>{discipline}</strong>. {otherDisciplinesSentence(state.activeCount)}
      </p>
      <p className="text-xs text-amber-700">
        An Owner or Branch Manager can add a service for {discipline} in <strong>{CLINIC_SERVICES_PATH}</strong>, or
        change the practitioner&rsquo;s discipline in <strong>{STAFF_PATH}</strong>.
        {canChangePractitioner && ' You can also choose another practitioner.'}
      </p>
    </Box>
  );
};
