import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, ExternalLink, FileText, Inbox, Loader2, Mail, Search, ShieldCheck, Undo2, CircleX } from 'lucide-react';
import toast from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
import {
  approveEditRequest, cancelEditRequest, listEditRequests, rejectEditRequest,
} from '@/features/record-editing/record-editing.api';
import {
  REQUEST_STATUS_LABEL, REQUEST_STATUS_STYLE, describeDecision, formatWhen, readRefusal, recordLocation,
} from '@/features/record-editing/record-editing.helpers';
import type { RecordEditRequest, RecordKind, RequestListFilter } from '@/features/record-editing/record-editing.types';
import { ReasonDialog } from '@/features/record-editing/components/ReasonDialog';
import { RevisionPeriodCard } from '@/features/record-editing/components/RevisionPeriodCard';

const REQUESTS_KEY = ['record-edit-requests'] as const;
const PAGE_SIZE = 20;

type KindFilter = 'all' | RecordKind;
type Pending = { request: RecordEditRequest; action: 'approve' | 'reject' };

const KIND_TABS: { id: KindFilter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'note', label: 'Notes' },
  { id: 'letter', label: 'Letters' },
];

/** The line under a request that says how it ended, or what happens next. */
const outcomeLine = (r: RecordEditRequest): string => {
  switch (r.effective_status) {
    case 'PENDING':
      return 'Waiting for a decision';
    case 'APPROVED':
      return `${describeDecision(r)}${r.decided_at ? ` on ${formatWhen(r.decided_at)}` : ''}. The author can edit until ${formatWhen(r.expires_at)}.`;
    case 'EXPIRED':
      return `${describeDecision(r)}${r.decided_at ? ` on ${formatWhen(r.decided_at)}` : ''}. The access ended ${formatWhen(r.expires_at)}.`;
    default:
      return `${describeDecision(r)}${r.decided_at ? ` on ${formatWhen(r.decided_at)}` : ''}.`;
  }
};

/**
 * Manage → Communications → Editing Requests (client concern 12). Authors ask to edit a final note or letter after its
 * revision period; the Owner, or a Branch Manager with "Editing approvals" at Edit, approves or rejects. This page never
 * edits a record: approval only lets the author edit it for 24 hours, and every step is kept in the history.
 */
export const EditingRequests: React.FC = () => {
  const queryClient = useQueryClient();
  const meId = useAuthStore((s) => s.user?.id ?? null);

  const [filter, setFilter] = useState<RequestListFilter>('pending');
  const [kind, setKind] = useState<KindFilter>('all');
  const [searchInput, setSearchInput] = useState('');
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [pending, setPending] = useState<Pending | null>(null);

  const kindParam = kind === 'all' ? undefined : kind;
  const list = useQuery({
    queryKey: [...REQUESTS_KEY, 'list', filter, kind, search, page],
    queryFn: () => listEditRequests({ filter, kind: kindParam, search, page, pageSize: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  // The badge on the "Waiting" tab: one row is enough, the server reports the total.
  const waiting = useQuery({
    queryKey: [...REQUESTS_KEY, 'waiting-count'],
    queryFn: () => listEditRequests({ filter: 'pending', pageSize: 1 }),
    refetchInterval: 60_000,
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: REQUESTS_KEY });

  const withdraw = useMutation({
    mutationFn: (id: number) => cancelEditRequest(id),
    onSuccess: () => { toast.success('Request withdrawn.'); refresh(); },
    onError: (err) => toast.error(readRefusal(err).message),
  });

  const changeFilter = (next: RequestListFilter) => { setFilter(next); setPage(1); };
  const changeKind = (next: KindFilter) => { setKind(next); setPage(1); };
  const submitSearch = (e: React.FormEvent) => { e.preventDefault(); setSearch(searchInput.trim()); setPage(1); };

  const rows = list.data?.results ?? [];
  const total = list.data?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const waitingCount = waiting.data?.count ?? 0;

  return (
    <div className="h-full flex flex-col bg-white overflow-hidden rounded-lg shadow-sm border border-gray-200">
      <div className="p-4 border-b border-gray-200 bg-gray-50/50 space-y-4">
        <div>
          <h2 className="text-xl font-bold text-gray-900">Editing Requests</h2>
          <p className="text-sm text-gray-600 mt-0.5">
            Authors can only edit their own final notes and letters. After the revision period they ask for access here.
            You decide; you never edit another clinician's record.
          </p>
        </div>

        <RevisionPeriodCard />

        <div className="flex flex-col lg:flex-row lg:items-center gap-3">
          <div role="tablist" aria-label="Request status" className="inline-flex rounded-lg border border-gray-300 bg-white p-0.5">
            {(['pending', 'history'] as const).map((id) => {
              const active = filter === id;
              return (
                <button
                  key={id}
                  role="tab"
                  type="button"
                  aria-selected={active}
                  onClick={() => changeFilter(id)}
                  className={`px-3.5 py-1.5 text-sm font-medium rounded-md transition-colors ${
                    active ? 'bg-sky-600 text-white' : 'text-gray-600 hover:bg-gray-100'}`}
                >
                  {id === 'pending' ? 'Waiting' : 'History'}
                  {id === 'pending' && waitingCount > 0 && (
                    <span className={`ml-2 inline-flex min-w-5 justify-center rounded-full px-1.5 text-xs font-semibold ${
                      active ? 'bg-white/25 text-white' : 'bg-amber-100 text-amber-800'}`}>
                      {waitingCount}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          <div role="group" aria-label="Kind of record" className="inline-flex rounded-lg border border-gray-300 bg-white p-0.5">
            {KIND_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                aria-pressed={kind === tab.id}
                onClick={() => changeKind(tab.id)}
                className={`px-3 py-1.5 text-sm font-medium rounded-md transition-colors ${
                  kind === tab.id ? 'bg-gray-800 text-white' : 'text-gray-600 hover:bg-gray-100'}`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <form onSubmit={submitSearch} className="flex-1 relative">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" aria-hidden="true" />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by client, author or reason, then press Enter"
              aria-label="Search requests"
              className="w-full pl-9 pr-3 py-2 bg-white border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-sky-500 focus:border-sky-500"
            />
          </form>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto">
        {list.isLoading ? (
          <div className="h-full flex items-center justify-center py-16">
            <Loader2 className="w-8 h-8 text-sky-600 animate-spin" aria-label="Loading requests" />
          </div>
        ) : list.isError ? (
          <div role="alert" className="m-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {readRefusal(list.error).message}
          </div>
        ) : rows.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-gray-500 p-8 py-16">
            <Inbox className="w-12 h-12 mb-3 text-gray-300" aria-hidden="true" />
            <p className="text-lg font-medium text-gray-900 mb-1">
              {filter === 'pending' ? 'Nothing is waiting' : 'No earlier requests'}
            </p>
            <p className="text-sm text-center max-w-md">
              {search
                ? 'No request matches that search.'
                : filter === 'pending'
                  ? 'When an author asks to correct a final note or letter, it appears here and you are notified.'
                  : 'Approved, rejected, expired and withdrawn requests are kept here.'}
            </p>
          </div>
        ) : (
          <ul className="divide-y divide-gray-100">
            {rows.map((r) => {
              const mine = meId !== null && r.requested_by === meId;
              const KindIcon = r.kind === 'note' ? FileText : Mail;
              return (
                <li key={r.id} className="p-4 sm:px-6 hover:bg-gray-50/60">
                  <div className="flex flex-col lg:flex-row lg:items-start gap-4">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <KindIcon className="w-4 h-4 text-gray-400 shrink-0" aria-hidden="true" />
                        <span className="text-sm font-semibold text-gray-900">{r.patient_name}</span>
                        <span className="text-xs text-gray-400" aria-hidden="true">•</span>
                        <span className="text-sm text-gray-700">{r.record_label}</span>
                        <span className={`ml-1 inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${REQUEST_STATUS_STYLE[r.effective_status]}`}>
                          {REQUEST_STATUS_LABEL[r.effective_status]}
                        </span>
                        {r.self_approved && (
                          <span className="inline-flex items-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
                            Approved by the author
                          </span>
                        )}
                      </div>

                      <p className="text-xs text-gray-500 mt-1">
                        Requested by <span className="font-medium text-gray-700">{mine ? 'you' : r.requested_by_name || 'someone'}</span>
                        {' '}on {formatWhen(r.created_at)} · {r.clinic_name}
                      </p>

                      <blockquote className="mt-2 border-l-4 border-sky-200 bg-sky-50/50 rounded-r-lg px-3 py-2 text-sm text-gray-800 whitespace-pre-wrap break-words">
                        {r.reason}
                      </blockquote>

                      <p className="text-xs text-gray-500 mt-2">{outcomeLine(r)}</p>
                      {r.decision_note && (
                        <p className="text-xs text-gray-600 mt-1">
                          <span className="font-semibold">Note from {r.decided_by_name || 'the decider'}:</span> {r.decision_note}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-wrap lg:flex-col lg:items-stretch gap-2 lg:w-44 shrink-0">
                      {r.can_decide && (
                        <>
                          <button
                            type="button"
                            onClick={() => setPending({ request: r, action: 'approve' })}
                            className="inline-flex items-center justify-center gap-2 px-3.5 py-2 text-sm font-semibold text-white bg-emerald-600 hover:bg-emerald-700 rounded-lg transition-colors"
                          >
                            <ShieldCheck className="w-4 h-4" aria-hidden="true" /> Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => setPending({ request: r, action: 'reject' })}
                            className="inline-flex items-center justify-center gap-2 px-3.5 py-2 text-sm font-semibold text-red-700 bg-white border border-red-200 hover:bg-red-50 rounded-lg transition-colors"
                          >
                            <CircleX className="w-4 h-4" aria-hidden="true" /> Reject
                          </button>
                        </>
                      )}
                      {mine && r.effective_status === 'PENDING' && (
                        <button
                          type="button"
                          disabled={withdraw.isPending}
                          onClick={() => withdraw.mutate(r.id)}
                          className="inline-flex items-center justify-center gap-2 px-3.5 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 hover:bg-gray-50 rounded-lg transition-colors disabled:opacity-50"
                        >
                          <Undo2 className="w-4 h-4" aria-hidden="true" /> Withdraw
                        </button>
                      )}
                      <Link
                        to={recordLocation(r)}
                        className="inline-flex items-center justify-center gap-2 px-3.5 py-2 text-sm font-medium text-sky-700 bg-sky-50 border border-sky-100 hover:bg-sky-100 rounded-lg transition-colors"
                      >
                        <ExternalLink className="w-4 h-4" aria-hidden="true" /> Open record
                      </Link>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {total > PAGE_SIZE && (
        <div className="shrink-0 px-6 py-3 border-t border-gray-200 bg-gray-50/50 flex items-center justify-between text-sm text-gray-600">
          <span>Page {page} of {pages} · {total} requests</span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 px-3 py-1.5 border border-gray-300 rounded-lg bg-white hover:bg-gray-50 disabled:opacity-40"
            >
              <ChevronLeft className="w-4 h-4" aria-hidden="true" /> Previous
            </button>
            <button
              type="button"
              disabled={page >= pages}
              onClick={() => setPage((p) => Math.min(pages, p + 1))}
              className="inline-flex items-center gap-1 px-3 py-1.5 border border-gray-300 rounded-lg bg-white hover:bg-gray-50 disabled:opacity-40"
            >
              Next <ChevronRight className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      )}

      {pending?.action === 'approve' && (
        <ReasonDialog
          title="Approve editing access"
          subtitle={`${pending.request.patient_name}: ${pending.request.record_label}`}
          icon={ShieldCheck}
          label="Note for the author (optional)"
          placeholder="For example: please correct the side only."
          required={false}
          confirmLabel="Approve"
          busyLabel="Approving..."
          helper={(
            <>
              <strong>{pending.request.requested_by_name || 'The author'}</strong> will be able to edit only this{' '}
              {pending.request.kind}, for 24 hours. Every change they make is kept in its history with their reason.
              You do not edit it yourself.
            </>
          )}
          onSubmit={async (note) => {
            await approveEditRequest(pending.request.id, note);
            toast.success('Approved. The author has been notified.');
            refresh();
          }}
          onClose={() => setPending(null)}
        />
      )}
      {pending?.action === 'reject' && (
        <ReasonDialog
          title="Reject request"
          subtitle={`${pending.request.patient_name}: ${pending.request.record_label}`}
          icon={CircleX}
          tone="danger"
          label="Why is it rejected?"
          placeholder="The author will see this."
          required
          confirmLabel="Reject"
          busyLabel="Rejecting..."
          helper="The record stays locked. The author sees your reason and may send a new request."
          onSubmit={async (note) => {
            await rejectEditRequest(pending.request.id, note);
            toast.success('Rejected. The author has been notified.');
            refresh();
          }}
          onClose={() => setPending(null)}
        />
      )}
    </div>
  );
};
