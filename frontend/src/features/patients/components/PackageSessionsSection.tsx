import React, { useMemo } from 'react';
import type { PrivatePackageUsedSession } from '../privatePackages.api';
import { NO_CASE_LABEL, formatSessionWhen, groupSessionsByCase, sessionBadge } from '../privatePackageSessions';
import type { SessionBadge } from '../privatePackageSessions';

const BADGE_STYLE: Record<SessionBadge['tone'], string> = {
  done: 'bg-emerald-100 text-emerald-800 border-emerald-200',
  counted: 'bg-amber-100 text-amber-800 border-amber-200',
  held: 'bg-sky-50 text-sky-800 border-sky-200',
  late: 'bg-red-50 text-red-700 border-red-200',
};

/** The clinical case of one session, with a note when it is closed; "no clinical case" when it has none. */
const CaseLabel: React.FC<{ row: PrivatePackageUsedSession }> = ({ row }) =>
  row.case ? (
    <div className="text-gray-900">
      {row.case.title}
      {(row.case.status === 'DISCHARGED' || row.case.is_archived) && (
        <span className="mt-1 block w-fit px-1.5 py-0.5 rounded-md bg-gray-100 text-gray-600 text-[11px] font-medium">
          {row.case.is_archived ? 'Archived' : 'Discharged'}
        </span>
      )}
    </div>
  ) : (
    <span className="text-gray-400">{NO_CASE_LABEL}</span>
  );

/** The service of one session with its colour dot. */
const SessionService: React.FC<{ row: PrivatePackageUsedSession }> = ({ row }) => (
  <span className="inline-flex items-center gap-2 text-gray-700">
    <span className="w-2 h-2 rounded-full shrink-0" style={{ background: row.service_color || '#0D9488' }} />
    {row.service_name}
  </span>
);

interface PackageSessionsSectionProps {
  rows: PrivatePackageUsedSession[];
  isLoading: boolean;
  error: string | null;
}

/**
 * The appointments that use a package (client concern 8.B and 8.F): which appointment holds or used each session, its
 * service, practitioner and clinical case. The package belongs to the patient, so the cases differ from row to row, a row
 * can have no case, and the sessions still left are not tied to any case. A session is Booked while its appointment waits
 * and Completed once the appointment is marked Completed (client concern 8.D). It carries no money, so every role that can
 * open the package sees the same list.
 */
export const PackageSessionsSection: React.FC<PackageSessionsSectionProps> = ({ rows, isLoading, error }) => {
  const byCase = useMemo(() => groupSessionsByCase(rows), [rows]);

  return (
    <div className="space-y-5">
      {isLoading && <p className="text-sm text-gray-500">Loading sessions…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}

      {!isLoading && !error && rows.length === 0 && (
        <div className="text-center py-6">
          <p className="text-sm font-medium text-gray-900">No appointment has been added to this package yet</p>
          <p className="text-xs text-gray-500 mt-1">
            Open an appointment for this patient and add it to the package. A session is booked for it and appears here with
            its clinical case. It is used when the appointment is marked Completed.
          </p>
        </div>
      )}

      {byCase.length > 0 && (
        <section aria-label="Sessions by clinical case">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-gray-500 mb-2">By clinical case</h4>
          <ul className="flex flex-wrap gap-2">
            {byCase.map((group) => (
              <li
                key={group.key}
                className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-white border border-gray-200 text-sm text-gray-800"
              >
                <span className={group.caseId === null ? 'text-gray-500' : 'font-medium'}>{group.title}</span>
                {group.isClosed && (
                  <span className="px-1.5 py-0.5 rounded-md bg-gray-100 text-gray-600 text-[11px] font-medium">Closed</span>
                )}
                <span className="px-2 py-0.5 rounded-full bg-sky-50 text-sky-700 text-xs font-semibold">
                  {group.sessions} session{group.sessions === 1 ? '' : 's'}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {rows.length > 0 && (
        <section aria-label="Appointments using this package">
          {/* A narrow screen: one card per appointment, so nothing needs a sideways scroll */}
          <ul className="sm:hidden border border-gray-200 rounded-xl divide-y divide-gray-100 text-sm">
            {rows.map((row) => {
              const badge = sessionBadge(row);
              return (
                <li key={row.id} className="px-3 py-2.5 space-y-1.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-gray-900">
                      {formatSessionWhen(row.appointment_date, row.appointment_start_time)}
                      <span className="ml-1.5 text-xs text-gray-400">#{row.appointment}</span>
                    </div>
                    <span
                      title={badge.hint}
                      className={`px-2 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${BADGE_STYLE[badge.tone]}`}
                    >
                      {badge.label}
                    </span>
                  </div>
                  <SessionService row={row} />
                  <div className="text-xs text-gray-400">Appointment: {row.appointment_status_display}</div>
                  <div className="text-xs text-gray-600">Practitioner: {row.practitioner_name || '—'}</div>
                  <div className="flex flex-wrap gap-x-1 text-xs text-gray-600">
                    <span>Clinical case:</span>
                    <CaseLabel row={row} />
                  </div>
                </li>
              );
            })}
          </ul>
          <div className="hidden sm:block border border-gray-200 rounded-xl overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-xs uppercase tracking-wide text-gray-500">
                <tr>
                  <th className="text-left font-semibold px-3 py-2.5">Appointment</th>
                  <th className="text-left font-semibold px-3 py-2.5">Service</th>
                  <th className="text-left font-semibold px-3 py-2.5">Session</th>
                  <th className="text-left font-semibold px-3 py-2.5">Practitioner</th>
                  <th className="text-left font-semibold px-3 py-2.5">Clinical case</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {rows.map((row) => {
                  const badge = sessionBadge(row);
                  return (
                    <tr key={row.id} className="align-top">
                      <td className="px-3 py-2.5 whitespace-nowrap text-gray-900">
                        {formatSessionWhen(row.appointment_date, row.appointment_start_time)}
                        <div className="text-xs text-gray-400">#{row.appointment}</div>
                      </td>
                      <td className="px-3 py-2.5">
                        <SessionService row={row} />
                      </td>
                      <td className="px-3 py-2.5">
                        <span
                          title={badge.hint}
                          className={`px-2 py-0.5 rounded-full text-xs font-semibold border whitespace-nowrap ${BADGE_STYLE[badge.tone]}`}
                        >
                          {badge.label}
                        </span>
                        <div className="text-xs text-gray-400 mt-1">Appointment: {row.appointment_status_display}</div>
                      </td>
                      <td className="px-3 py-2.5 text-gray-700">{row.practitioner_name || '—'}</td>
                      <td className="px-3 py-2.5">
                        <CaseLabel row={row} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
};
