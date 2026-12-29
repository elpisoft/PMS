import React, { useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useQuery } from '@tanstack/react-query';
import { History, Loader2, X } from 'lucide-react';
import { useEditor, EditorContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { Table } from '@tiptap/extension-table';
import TableRow from '@tiptap/extension-table-row';
import Image from '@tiptap/extension-image';
import TextAlign from '@tiptap/extension-text-align';
import Color from '@tiptap/extension-color';
import { TextStyle } from '@tiptap/extension-text-style';
import Underline from '@tiptap/extension-underline';
import { CustomTableHeader } from '@/features/manage/pages/clinical/components/editor/CustomTableHeader';
import { CustomTableCell } from '@/features/manage/pages/clinical/components/editor/CustomTableCell';
import { CustomOrderedList } from '@/features/manage/pages/clinical/components/editor/CustomOrderedList';
import { CustomBulletList } from '@/features/manage/pages/clinical/components/editor/CustomBulletList';
import { Indent } from '@/features/manage/pages/clinical/components/editor/Indent';
import { FontSize } from '@/features/manage/pages/clinical/components/editor/FontSize';
import { MergeField } from '@/features/manage/pages/clinical/components/editor/MergeField';
import { getLetterVersions } from '../record-editing.api';
import { formatWhen, readRefusal } from '../record-editing.helpers';
import type { LetterVersion } from '../record-editing.types';

interface LetterVersionHistoryModalProps {
  letterId: number;
  onClose: () => void;
}

const STATUS_LABEL: Record<LetterVersion['status'], string> = { DRAFT: 'Draft', FINAL: 'Final', SENT: 'Sent' };

/** The text under a version: why it was saved. The first state of a letter has no reason; it is the original. */
const versionReason = (version: LetterVersion): string =>
  version.amendment_reason.trim() || 'Original, as issued';

/** Read-only view of one saved state. TipTap rebuilds the HTML from its own schema, so nothing stored can run. */
const VersionPreview: React.FC<{ html: string }> = ({ html }) => {
  const editor = useEditor({
    extensions: [
      StarterKit.configure({ orderedList: false, bulletList: false }),
      CustomOrderedList, CustomBulletList, Indent,
      Table.configure({ resizable: false }), TableRow, CustomTableHeader, CustomTableCell,
      Image.configure({ inline: true, allowBase64: true }),
      TextAlign.configure({ types: ['heading', 'paragraph'] }),
      Color, TextStyle, FontSize, Underline, MergeField,
    ],
    editable: false,
    content: html || '<p></p>',
    editorProps: { attributes: { class: 'prose prose-sm max-w-none focus:outline-none' } },
  });

  useEffect(() => {
    if (editor) editor.commands.setContent(html || '<p></p>');
  }, [editor, html]);

  return <EditorContent editor={editor} className="clinical-letter-document" />;
};

/**
 * Every saved state of a final letter, newest first: the original as issued, then each change with its reason, who made
 * it and when (client concern 12). Anyone who can see the letter can read this; nobody can change it.
 */
export const LetterVersionHistoryModal: React.FC<LetterVersionHistoryModalProps> = ({ letterId, onClose }) => {
  const titleId = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const { data: versions, isLoading, error } = useQuery({
    queryKey: ['letter-versions', letterId],
    queryFn: () => getLetterVersions(letterId),
  });
  const [chosenId, setChosenId] = useState<number | null>(null);
  const chosen = useMemo(
    () => versions?.find((v) => v.id === chosenId) ?? versions?.[0] ?? null,
    [versions, chosenId],
  );

  useEffect(() => {
    const previous = document.activeElement;
    dialogRef.current?.focus();
    return () => { if (previous instanceof HTMLElement) previous.focus(); };
  }, []);

  return createPortal(
    <div
      className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="relative w-full max-w-5xl h-[85vh] flex flex-col bg-white rounded-2xl shadow-2xl border border-gray-100 overflow-hidden outline-none"
      >
        <div className="shrink-0 px-6 py-4 border-b border-gray-100 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-sky-50 flex items-center justify-center shrink-0">
              <History className="w-5 h-5 text-sky-600" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h3 id={titleId} className="text-base font-bold text-gray-900">Letter history</h3>
              <p className="text-xs text-gray-500">Every saved state of this letter, newest first. Nothing here can be changed.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="p-1.5 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100 transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {isLoading && (
          <div className="flex-1 flex items-center justify-center text-gray-500">
            <Loader2 className="w-6 h-6 animate-spin mr-2" aria-hidden="true" /> Loading history...
          </div>
        )}

        {!isLoading && error && (
          <div role="alert" className="m-6 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
            {readRefusal(error).message}
          </div>
        )}

        {!isLoading && !error && versions && versions.length === 0 && (
          <div className="flex-1 flex items-center justify-center px-8 text-center text-sm text-gray-500">
            This letter has not been changed since it was issued, so there is only one state to show.
          </div>
        )}

        {!isLoading && !error && versions && versions.length > 0 && chosen && (
          <div className="flex-1 min-h-0 flex flex-col md:flex-row">
            <ul className="md:w-80 shrink-0 max-h-52 md:max-h-none overflow-y-auto border-b md:border-b-0 md:border-r border-gray-100 divide-y divide-gray-100">
              {versions.map((v) => {
                const active = v.id === chosen.id;
                return (
                  <li key={v.id}>
                    <button
                      type="button"
                      onClick={() => setChosenId(v.id)}
                      aria-current={active ? 'true' : undefined}
                      className={`w-full text-left px-4 py-3 transition-colors ${active ? 'bg-sky-50' : 'hover:bg-gray-50'}`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-gray-900">Version {v.version_number}</span>
                        <span className="text-[10px] font-semibold uppercase tracking-wider text-gray-500">{STATUS_LABEL[v.status]}</span>
                      </div>
                      <p className="text-xs text-gray-500 mt-0.5">
                        {formatWhen(v.created_at)}{v.created_by_name ? ` by ${v.created_by_name}` : ''}
                      </p>
                      <p className="text-xs text-gray-700 mt-1 line-clamp-2">{versionReason(v)}</p>
                    </button>
                  </li>
                );
              })}
            </ul>

            <div className="flex-1 min-w-0 overflow-y-auto bg-slate-100 p-4 sm:p-6">
              <div className="mx-auto max-w-[794px] bg-white shadow-md rounded-sm p-8 sm:p-12">
                <p className="text-xs font-semibold uppercase tracking-wider text-gray-400">Subject</p>
                <h4 className="text-base font-bold text-gray-900 mb-1">{chosen.subject}</h4>
                <p className="text-xs text-gray-500 mb-6">
                  Version {chosen.version_number}: {versionReason(chosen)}
                </p>
                <VersionPreview html={chosen.content_html} />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
};
