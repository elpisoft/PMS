import React, { useEffect, useEffectEvent, useId, useRef, useState } from 'react';
import axios from 'axios';
import { AlertCircle, Loader2, Printer, RotateCw, X } from 'lucide-react';
import { PrintDocumentError, canRetryPrint, printErrorMessage, type PrintErrorKind } from './printDocument';

export interface PrintPreviewModalProps {
  isOpen: boolean;
  onClose: () => void;
  /** Identifies the document shown; a different key loads a different document. */
  documentKey: string | number | null | undefined;
  /** Document-specific loader (for example `getPrintNoteHtml`). It must fetch through `fetchPrintHtml`. */
  loadHtml: (signal: AbortSignal) => Promise<string>;
  /** Used in messages, in lower case: "invoice", "clinical note". */
  documentLabel: string;
  title?: string;
  subtitle?: string;
  printLabel?: string;
}

/**
 * The sandbox has no `allow-scripts`: nothing in the document can run, so it cannot reach this page's state, storage
 * or sign-in token. `allow-same-origin` lets this page call `print()` on the frame and measure its height;
 * `allow-modals` lets the print dialog open. Never add `allow-scripts` here: together with `allow-same-origin` it
 * would give the document full access to the app. The server also sends `script-src 'none'` in a `<meta>` CSP.
 */
const PREVIEW_SANDBOX = 'allow-same-origin allow-modals';

type LoadState =
  | { status: 'loading' }
  | { status: 'ready'; html: string }
  | { status: 'error'; kind: PrintErrorKind };

/**
 * Shared print preview for backend-rendered documents (print remediation, Release 1, 2026-12-05). Loads the
 * document with the normal Authorization header, shows it in a sandboxed `srcdoc` frame and prints it from here.
 */
export const PrintPreviewModal: React.FC<PrintPreviewModalProps> = (props) => {
  if (!props.isOpen || props.documentKey === null || props.documentKey === undefined) return null;
  // Remounting per document clears the previous document and its state.
  return <PrintPreviewDialog key={String(props.documentKey)} {...props} />;
};

const PrintPreviewDialog: React.FC<PrintPreviewModalProps> = ({
  onClose,
  loadHtml,
  documentLabel,
  title = 'Print Preview',
  subtitle,
  printLabel = 'Print',
}) => {
  const [state, setState] = useState<LoadState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [frameReady, setFrameReady] = useState(false);
  const [frameHeight, setFrameHeight] = useState<number | null>(null);
  const [printFailed, setPrintFailed] = useState(false);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const titleId = useId();

  const load = useEffectEvent((signal: AbortSignal) => loadHtml(signal));

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(
      (html) => {
        if (!controller.signal.aborted) setState({ status: 'ready', html });
      },
      (error: unknown) => {
        if (controller.signal.aborted || axios.isCancel(error)) return;
        setState({ status: 'error', kind: error instanceof PrintDocumentError ? error.kind : 'server' });
      },
    );
    return () => controller.abort();
  }, [attempt]);

  // Printing is started here, on the frame's window: the frame cannot run scripts of its own.
  const handlePrint = () => {
    const frameWindow = frameRef.current?.contentWindow;
    if (!frameWindow) return;
    try {
      frameWindow.focus();
      frameWindow.print();
      setPrintFailed(false);
    } catch {
      setPrintFailed(true);
    }
  };

  // Escape closes; Ctrl/Cmd+P prints the document rather than the app page behind the dialog.
  const handleKeyDown = useEffectEvent((event: KeyboardEvent) => {
    if (event.key === 'Escape') {
      onClose();
    } else if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'p') {
      event.preventDefault();
      if (state.status === 'ready' && frameReady) handlePrint();
    }
  });

  // Focus moves into the dialog and returns afterwards.
  useEffect(() => {
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeButtonRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => handleKeyDown(event);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      previouslyFocused?.focus();
    };
  }, []);

  // Keys pressed while the document has focus (after Print, or a click inside it) reach the frame, not this page.
  // The listener belongs to this page, so it runs although the frame itself cannot run scripts.
  useEffect(() => {
    const frameDocument = frameReady ? frameRef.current?.contentDocument : null;
    if (!frameDocument) return;
    const onKeyDown = (event: KeyboardEvent) => handleKeyDown(event);
    frameDocument.addEventListener('keydown', onKeyDown);
    return () => frameDocument.removeEventListener('keydown', onKeyDown);
  }, [frameReady]);

  const retry = () => {
    setState({ status: 'loading' });
    setFrameReady(false);
    setFrameHeight(null);
    setAttempt((n) => n + 1);
  };

  // Size the frame to its document so a long document scrolls with the dialog, not inside a second scroll area.
  const handleFrameLoad = () => {
    const doc = frameRef.current?.contentDocument;
    if (!doc) return;
    const measure = () => setFrameHeight(Math.max(doc.documentElement.scrollHeight, doc.body?.scrollHeight ?? 0));
    measure();
    doc.fonts?.ready.then(measure).catch(() => undefined);
    setFrameReady(true);
  };

  const showSpinner = state.status === 'loading' || (state.status === 'ready' && !frameReady);

  return (
    <div className="fixed inset-0 z-[60] flex items-stretch justify-center sm:items-center sm:p-4">
      <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} aria-hidden="true" />

      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="relative flex h-full w-full flex-col overflow-hidden bg-slate-50 shadow-2xl sm:h-auto sm:max-h-[90vh] sm:max-w-4xl sm:rounded-xl"
      >
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 sm:px-6 sm:py-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="shrink-0 rounded-lg bg-slate-100 p-2">
              <Printer className="h-5 w-5 text-slate-700" />
            </div>
            <div className="min-w-0">
              <h2 id={titleId} className="text-lg font-bold text-slate-900">{title}</h2>
              {subtitle && <p className="truncate text-sm text-slate-500">{subtitle}</p>}
            </div>
          </div>
          <div className="flex items-center gap-2 sm:gap-3">
            <button
              type="button"
              onClick={handlePrint}
              disabled={state.status !== 'ready' || !frameReady}
              className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-indigo-700 disabled:opacity-50"
            >
              <Printer className="h-4 w-4" />
              {printLabel}
            </button>
            <button
              ref={closeButtonRef}
              type="button"
              onClick={onClose}
              aria-label="Close print preview"
              className="rounded-lg p-2 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
          {printFailed && (
            <p role="alert" className="w-full text-sm text-red-600">
              The browser did not open the print dialog. Please try again.
            </p>
          )}
        </div>

        <div className="flex-1 overflow-auto bg-slate-100/50 p-2 sm:p-5">
          <div
            className="relative mx-auto min-h-[60vh] w-full max-w-[210mm] rounded-sm bg-white shadow-sm ring-1 ring-slate-200"
            aria-busy={showSpinner}
          >
            {showSpinner && (
              <div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-white/80 backdrop-blur-sm" aria-live="polite">
                <Loader2 className="mb-3 h-8 w-8 animate-spin text-indigo-600" />
                <p className="font-medium text-slate-600">Preparing preview...</p>
              </div>
            )}

            {state.status === 'error' && (
              <div role="alert" className="absolute inset-0 z-10 flex items-center justify-center bg-white/90 p-5 text-center">
                <div className="max-w-sm">
                  <AlertCircle className="mx-auto mb-3 h-12 w-12 text-red-500" />
                  <p className="font-medium text-slate-900">{printErrorMessage(state.kind, documentLabel)}</p>
                  <div className="mt-4 flex justify-center gap-3">
                    {canRetryPrint(state.kind) && (
                      <button
                        type="button"
                        onClick={retry}
                        className="flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                      >
                        <RotateCw className="h-4 w-4" />
                        Try again
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={onClose}
                      className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
                    >
                      Close
                    </button>
                  </div>
                </div>
              </div>
            )}

            {state.status === 'ready' && (
              <iframe
                ref={frameRef}
                srcDoc={state.html}
                sandbox={PREVIEW_SANDBOX}
                referrerPolicy="no-referrer"
                title={`${title}: ${documentLabel}`}
                onLoad={handleFrameLoad}
                className="block w-full border-0"
                style={{ height: frameHeight ? `${frameHeight}px` : '297mm' }}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
