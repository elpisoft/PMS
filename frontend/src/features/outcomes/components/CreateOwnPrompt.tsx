import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';

/** The way into the builder, at the end of the Outcomes tab list. The builder returns to this screen. */
export const CreateOwnPrompt: React.FC<{ returnState?: unknown }> = ({ returnState }) => {
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <div className="rounded-xl border border-dashed border-sky-300 bg-sky-50/60 p-4">
      <div>
        <p className="text-sm font-semibold text-slate-800">Can't find what you're looking for?</p>
        <p className="mt-0.5 text-xs text-slate-600">Create your own outcome measure.</p>
      </div>
      <button
        type="button"
        onClick={() => navigate('/outcome-measures/builder', { state: { returnTo: location.pathname, returnState } })}
        className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-700 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
      >
        <Plus className="h-3.5 w-3.5" /> Create measure
      </button>
    </div>
  );
};
