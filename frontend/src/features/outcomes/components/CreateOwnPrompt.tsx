import React from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Plus } from 'lucide-react';

interface Props {
  returnState?: unknown;
  /** One row, for beside a search box: the question on the left of the button, with no box around them. */
  inline?: boolean;
}

/** The way into the builder, offered wherever measures are chosen. The builder returns to this screen. */
export const CreateOwnPrompt: React.FC<Props> = ({ returnState, inline = false }) => {
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <div className={inline ? 'flex flex-wrap items-center gap-x-4 gap-y-2 sm:justify-end sm:text-right' : 'rounded-xl border border-dashed border-sky-300 bg-sky-50/60 p-4'}>
      <div>
        <p className="text-sm font-semibold text-slate-800">Can't find what you're looking for?</p>
        <p className="mt-0.5 text-xs text-slate-600">Create your own outcome measure.</p>
      </div>
      <button
        type="button"
        onClick={() => navigate('/outcome-measures/builder', { state: { returnTo: location.pathname, returnState } })}
        className={`inline-flex items-center gap-1.5 rounded-lg font-semibold text-white focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 ${
          inline ? 'h-10 bg-care-blue px-4 text-sm hover:brightness-90' : 'mt-3 bg-sky-600 px-3 py-1.5 text-xs hover:bg-sky-700'
        }`}
      >
        <Plus className={inline ? 'h-4 w-4' : 'h-3.5 w-3.5'} /> Create measure
      </button>
    </div>
  );
};
