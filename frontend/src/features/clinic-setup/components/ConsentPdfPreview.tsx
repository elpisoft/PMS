import React, { useEffect, useState } from 'react';
import { AlertCircle, ExternalLink, Loader2 } from 'lucide-react';

type Loaded = { attempt: number; url: string | null };

/**
 * Shows a PDF in the page. The caller fetches the file (staff with their sign-in, patients through the public
 * booking link) and it is shown from a temporary browser address, so it works across the site and API domains.
 * Phones often show only the first page inline, so "Open PDF in a new tab" is always offered.
 */
export const ConsentPdfPreview: React.FC<{
  load: () => Promise<Blob>;
  name?: string | null;
  heightClass?: string;
}> = ({ load, name, heightClass = 'h-[55vh]' }) => {
  const [attempt, setAttempt] = useState(0);
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;
    load()
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(new Blob([blob], { type: 'application/pdf' }));
        setLoaded({ attempt, url: objectUrl });
      })
      .catch(() => {
        if (!cancelled) setLoaded({ attempt, url: null });
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // `load` is a new function on every render of the parent; only "Try again" should fetch the file again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt]);

  if (loaded?.attempt !== attempt) {
    return (
      <div className={`flex items-center justify-center ${heightClass} rounded-lg border border-gray-200 bg-gray-50`}>
        <Loader2 className="w-6 h-6 animate-spin text-blue-500" aria-label="Loading the PDF" />
      </div>
    );
  }
  if (!loaded.url) {
    return (
      <div className={`flex flex-col items-center justify-center gap-2 ${heightClass} rounded-lg border border-red-200 bg-red-50 text-sm text-red-700`}>
        <AlertCircle className="w-5 h-5" />
        <span>The PDF could not be loaded.</span>
        <button type="button" onClick={() => setAttempt((n) => n + 1)} className="underline font-medium">
          Try again
        </button>
      </div>
    );
  }
  return (
    <div className="space-y-2">
      <iframe
        src={loaded.url}
        title={name ? `Consent form: ${name}` : 'Consent form PDF'}
        className={`w-full ${heightClass} rounded-lg border border-gray-200 bg-white`}
      />
      <a
        href={loaded.url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-blue-600 hover:text-blue-700"
      >
        <ExternalLink className="w-4 h-4" /> Open PDF in a new tab{name ? ` (${name})` : ''}
      </a>
    </div>
  );
};
