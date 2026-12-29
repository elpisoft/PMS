import React, { useState } from 'react';
import { format } from 'date-fns';
import type { PrivatePackageHistoryEntry } from '../privatePackages.api';
import { describeHistoryEntry } from '../privatePackageHistory';
import {
  HISTORY_FILTER_LABEL,
  emptyHistoryText,
  filterHistory,
  historyCounts,
  historyFilters,
} from '../privatePackageDashboard';
import type { HistoryFilter } from '../privatePackageDashboard';

interface PackageHistorySectionProps {
  entries: PrivatePackageHistoryEntry[];
  isLoading: boolean;
  error: string | null;
  /** The server sends the payment, refund and adjustment entries only to a person who may see the money. */
  showMoney: boolean;
}

/**
 * Everything that happened to a package, newest first: the session deductions and reversals, the appointments added and
 * removed, the payments, refunds and adjustments (for a person who may see the money), and the edits of the package
 * itself, each with who did it and when (client concern 8.F). The chips only narrow what is shown; nothing is hidden by
 * them that the server has not already left out.
 */
export const PackageHistorySection: React.FC<PackageHistorySectionProps> = ({ entries, isLoading, error, showMoney }) => {
  const [filter, setFilter] = useState<HistoryFilter>('ALL');
  const counts = historyCounts(entries);
  const shown = filterHistory(entries, filter);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter the history">
        {historyFilters(showMoney).map((value) => (
          <button
            key={value}
            type="button"
            onClick={() => setFilter(value)}
            aria-pressed={filter === value}
            className={`whitespace-nowrap text-xs px-3 py-1.5 rounded-lg font-medium transition-colors ${
              filter === value ? 'bg-sky-600 text-white' : 'bg-white border border-gray-200 text-gray-600 hover:bg-gray-50'
            }`}
          >
            {HISTORY_FILTER_LABEL[value]}{' '}
            <span className={`ml-0.5 ${filter === value ? 'text-sky-100' : 'text-gray-400'}`}>{counts[value]}</span>
          </button>
        ))}
      </div>

      {isLoading && <p className="text-sm text-gray-500">Loading history…</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {!isLoading && !error && shown.length === 0 && <p className="text-sm text-gray-500">{emptyHistoryText(filter)}</p>}

      <ol className="space-y-4">
        {shown.map((entry) => {
          const lines = describeHistoryEntry(entry);
          return (
            <li key={entry.id} className="border-l-2 border-sky-200 pl-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="text-sm font-semibold text-gray-900">{entry.action_display}</span>
                <span className="text-xs text-gray-500">
                  {format(new Date(entry.created_at), 'MMM d, yyyy h:mm a')} · {entry.user_name || 'Unknown user'}
                </span>
              </div>
              {lines.map((line, i) => (
                <p key={i} className="text-sm text-gray-600 mt-0.5">
                  {line}
                </p>
              ))}
              {entry.reason && <p className="text-xs text-gray-500 mt-1 italic">Reason: {entry.reason}</p>}
            </li>
          );
        })}
      </ol>
    </div>
  );
};
