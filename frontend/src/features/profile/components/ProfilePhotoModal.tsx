import React, { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { Camera, ImagePlus, Loader2, Trash2, X } from 'lucide-react';
import { UserAvatar } from '@/components/UserAvatar';
import { AVATAR_ACCEPT, AVATAR_PICK_MAX_MB, avatarFileProblem, type PhotoChange } from '../avatar.helpers';
import { CROP_OUTPUT_PX, centredCrop, type Crop } from '../crop.helpers';
import { PREPARE_FAILED, PhotoError, cropToJpeg, loadPhoto, type LoadedPhoto } from '../crop.image';
import { PhotoCropper } from './PhotoCropper';

interface ProfilePhotoModalProps {
  /** Link of the current photo, or null when there is none. */
  photoUrl:    string | null;
  name?:       string;
  isUploading: boolean;
  isRemoving:  boolean;
  onUpload:    (file: File) => Promise<PhotoChange>;
  onRemove:    () => Promise<PhotoChange>;
  onClose:     () => void;
}

const FOCUSABLE = 'button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

/** Click to choose, or drag and drop, one photo. Nothing is sent until a file is given. */
const PhotoDropZone: React.FC<{ onFile: (file: File) => void }> = ({ onFile }) => {
  const [isDragging, setIsDragging] = useState(false);
  // dragenter and dragleave also fire for the children of the zone; counting keeps the highlight from flickering.
  const dragDepth = useRef(0);

  const handleDragEnter = (e: React.DragEvent) => {
    e.preventDefault();
    dragDepth.current += 1;
    setIsDragging(true);
  };
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();   // required, or the browser refuses the drop
    e.dataTransfer.dropEffect = 'copy';
  };
  const handleDragLeave = () => {
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setIsDragging(false);
  };
  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    dragDepth.current = 0;
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];   // one photo only; extra files are ignored
    if (file) onFile(file);
  };
  const handleChoose = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';   // so the same file can be chosen again after a failure
    if (file) onFile(file);
  };

  return (
    <label
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`flex flex-col items-center justify-center gap-1 w-full rounded-xl border-2 border-dashed
                  px-4 py-7 text-center cursor-pointer transition-colors
                  focus-within:ring-2 focus-within:ring-sky-300 ${
                    isDragging
                      ? 'border-sky-500 bg-sky-50'
                      : 'border-gray-300 bg-gray-50 hover:border-sky-400 hover:bg-sky-50/60'
                  }`}
    >
      <span className="w-11 h-11 mb-1 rounded-full bg-sky-100 text-sky-600 flex items-center justify-center">
        <ImagePlus className="w-5 h-5" aria-hidden="true" />
      </span>
      <span className="text-sm font-semibold text-gray-800">
        {isDragging ? 'Drop your photo here' : 'Click to choose a photo'}
      </span>
      <span className="hidden sm:block text-xs text-gray-500">or drag and drop it here</span>
      <span className="text-xs text-gray-400 mt-1">JPG, PNG or WebP · max {AVATAR_PICK_MAX_MB} MB</span>
      <input
        type="file"
        accept={AVATAR_ACCEPT}
        className="sr-only"
        aria-label="Choose a profile photo"
        onChange={handleChoose}
      />
    </label>
  );
};

type View = 'choose' | 'preparing' | 'crop' | 'uploading' | 'confirm-remove';

/**
 * What opens from the camera button (client concern 3, 2026-12-24).
 *   No photo yet:  "Upload photo": drag or click to upload.
 *   Has a photo:   "Profile photo": upload a new one, or remove the current one.
 * A chosen photo is first cropped to a square: the person moves and zooms it inside a window, and what the window shows
 * is saved as a 1080 x 1080 picture. It is saved the moment "Save photo" is pressed. The dialog closes when it is
 * saved and stays open, with the reason, when not; the crop is kept so that the person can simply try again.
 */
export const ProfilePhotoModal: React.FC<ProfilePhotoModalProps> = ({
  photoUrl, name, isUploading, isRemoving, onUpload, onRemove, onClose,
}) => {
  const titleId   = useId();
  const dialogRef = useRef<HTMLDivElement>(null);
  const isMounted = useRef(false);
  // The temporary picture links are kept in refs as well, so they can be released when the dialog goes away.
  const chosenRef  = useRef<LoadedPhoto | null>(null);
  const previewRef = useRef<string | null>(null);

  const [chosen,           setChosen]           = useState<LoadedPhoto | null>(null);
  const [crop,             setCrop]             = useState<Crop>(centredCrop);
  const [preview,          setPreview]          = useState<string | null>(null);
  const [isPreparing,      setIsPreparing]      = useState(false);
  const [error,            setError]            = useState<string | null>(null);
  const [confirmingRemove, setConfirmingRemove] = useState(false);

  const hasPhoto = photoUrl !== null;
  const busy     = isUploading || isRemoving || isPreparing;
  const view: View = isUploading ? 'uploading'
    : isPreparing ? 'preparing'
    : confirmingRemove ? 'confirm-remove'
    : chosen ? 'crop'
    : 'choose';

  useEffect(() => {
    isMounted.current = true;
    return () => {
      isMounted.current = false;
      if (chosenRef.current) URL.revokeObjectURL(chosenRef.current.url);
      if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    };
  }, []);

  // The button that had keyboard focus disappears whenever the view changes; keep focus inside the dialog.
  // (The crop view puts it on the crop area, and the confirm view on "Keep photo".)
  useEffect(() => {
    if (view === 'choose' || view === 'preparing' || view === 'uploading') dialogRef.current?.focus();
  }, [view]);

  const keepChosen = (next: LoadedPhoto | null) => {
    if (chosenRef.current) URL.revokeObjectURL(chosenRef.current.url);
    chosenRef.current = next;
    setChosen(next);
  };
  const keepPreview = (next: string | null) => {
    if (previewRef.current) URL.revokeObjectURL(previewRef.current);
    previewRef.current = next;
    setPreview(next);
  };

  /** A photo was chosen or dropped: check it, open it, and go to the crop view. */
  const choose = async (file: File) => {
    setError(null);
    const problem = avatarFileProblem(file);
    if (problem) {
      setError(problem);
      return;
    }

    setIsPreparing(true);
    try {
      const loaded = await loadPhoto(file);
      if (!isMounted.current) {
        URL.revokeObjectURL(loaded.url);
        return;
      }
      setCrop(centredCrop());
      keepChosen(loaded);
    } catch (e) {
      if (isMounted.current) setError(e instanceof PhotoError ? e.message : PREPARE_FAILED);
    } finally {
      if (isMounted.current) setIsPreparing(false);
    }
  };

  const chooseAnother = () => {
    setError(null);
    keepChosen(null);
  };

  /** Cut the chosen square out, and send it. */
  const save = async () => {
    if (!chosen) return;
    setError(null);
    setIsPreparing(true);

    let file: File;
    try {
      file = await cropToJpeg(chosen, crop);
    } catch (e) {
      setIsPreparing(false);
      setError(e instanceof PhotoError ? e.message : PREPARE_FAILED);
      return;
    }

    keepPreview(URL.createObjectURL(file));
    // onUpload marks the upload as running before it first waits, so the two views hand over without a flash.
    const pending = onUpload(file);
    setIsPreparing(false);
    const result = await pending;
    if (result.saved) {
      onClose();
      return;
    }
    keepPreview(null);
    setError(result.message);   // the photo and crop are kept, so "Save photo" can simply be pressed again
  };

  const remove = async () => {
    setError(null);
    const result = await onRemove();
    if (result.saved) {
      onClose();
      return;
    }
    setConfirmingRemove(false);
    setError(result.message);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key === 'Escape' && !busy) {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== 'Tab') return;

    // Keep Tab inside the dialog while it is open.
    const items = Array.from(dialogRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (items.length === 0) return;
    const first = items[0];
    const last  = items[items.length - 1];
    const active = document.activeElement;
    if (e.shiftKey && (active === first || active === dialogRef.current)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && active === last) {
      e.preventDefault();
      first.focus();
    }
  };

  // Non-breaking spaces keep "1080 × 1080" together when the line wraps.
  const squareSize = `${CROP_OUTPUT_PX}\u00a0×\u00a0${CROP_OUTPUT_PX}`;
  const title = chosen ? 'Crop your photo' : hasPhoto ? 'Profile photo' : 'Upload photo';
  const subtitle = chosen
    ? `Drag to position and zoom to fit. Saved as a ${squareSize} square.`
    : hasPhoto
      ? 'Upload a new photo or remove the current one.'
      : 'Add a photo so your colleagues can recognise you.';

  return createPortal(
    <div
      className="fixed inset-0 z-[100] bg-black/60 backdrop-blur-xs flex items-center justify-center p-4"
      onKeyDown={handleKeyDown}
      // A photo dropped just outside the zone must not make the browser open it in place of Malasakit.
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => e.preventDefault()}
      // Not while cropping: a stray click must not throw away the position the person has just set up.
      onMouseDown={(e) => {
        if (e.target !== e.currentTarget || busy || view === 'crop') return;
        // Without this the browser moves focus to the page right after the dialog has handed it back to the camera button.
        e.preventDefault();
        onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="relative w-full max-w-md max-h-[calc(100dvh-2rem)] flex flex-col bg-white rounded-2xl
                   shadow-2xl border border-gray-100 overflow-hidden outline-none"
      >
        {/* Header */}
        <div className="shrink-0 px-6 py-4 border-b border-gray-100 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-10 h-10 rounded-xl bg-sky-50 flex items-center justify-center shrink-0">
              <Camera className="w-5 h-5 text-sky-600" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <h3 id={titleId} className="text-base font-bold text-gray-900">{title}</h3>
              <p className="text-xs text-gray-500">{subtitle}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            aria-label="Close"
            className="p-1.5 text-gray-400 hover:text-gray-600 rounded-lg hover:bg-gray-100
                       transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 space-y-5 overflow-y-auto">
          {error && (
            <div role="alert" className="flex items-start gap-2 bg-red-50 border border-red-200 rounded-xl px-4 py-3">
              <span aria-hidden="true" className="text-red-500 text-base leading-none mt-0.5">⚠</span>
              <p className="text-xs text-red-600 font-medium leading-relaxed">{error}</p>
            </div>
          )}

          {/* The cropped photo is being sent: show it, with progress */}
          {view === 'uploading' && (
            <div className="flex flex-col items-center gap-3 py-2" role="status">
              <div className="relative w-28 h-28 rounded-full overflow-hidden ring-4 ring-sky-100 shadow-lg">
                <UserAvatar avatarUrl={preview ?? photoUrl} name={name} className="w-full h-full" />
                <span className="absolute inset-0 bg-black/45 flex items-center justify-center">
                  <Loader2 className="w-8 h-8 text-white animate-spin" aria-hidden="true" />
                </span>
              </div>
              <p className="text-sm font-semibold text-gray-700">Uploading your photo…</p>
            </div>
          )}

          {/* Opening the chosen file, or cutting the square out of it */}
          {view === 'preparing' && (
            <div className="flex flex-col items-center gap-3 py-10" role="status">
              <Loader2 className="w-8 h-8 text-sky-600 animate-spin" aria-hidden="true" />
              <p className="text-sm font-semibold text-gray-700">Preparing your photo…</p>
            </div>
          )}

          {/* Positioning the photo */}
          {view === 'crop' && chosen && (
            <>
              <PhotoCropper photo={chosen} crop={crop} onChange={setCrop} />
              <div className="flex justify-end gap-2.5 pt-1">
                <button
                  type="button"
                  onClick={chooseAnother}
                  className="px-4 py-2 text-sm font-semibold text-gray-600 bg-white border border-gray-200
                             rounded-xl hover:bg-gray-50 transition-colors"
                >
                  Choose another
                </button>
                <button
                  type="button"
                  onClick={save}
                  className="px-5 py-2 text-sm font-semibold text-white bg-sky-600 hover:bg-sky-700
                             rounded-xl transition-colors"
                >
                  Save photo
                </button>
              </div>
            </>
          )}

          {/* Asking before a photo is removed */}
          {view === 'confirm-remove' && (
            <div className="flex flex-col items-center gap-4 text-center">
              <UserAvatar avatarUrl={photoUrl} name={name}
                          className="w-28 h-28 ring-4 ring-sky-100 shadow-lg" />
              <div>
                <p className="text-sm font-semibold text-gray-900">Remove your profile photo?</p>
                <p className="text-xs text-gray-500 mt-1">
                  Your colleagues will see the default picture instead. You can upload a new photo at any time.
                </p>
              </div>
              <div className="flex gap-2.5">
                <button
                  type="button"
                  autoFocus
                  onClick={() => setConfirmingRemove(false)}
                  disabled={isRemoving}
                  className="px-4 py-2 text-sm font-semibold text-gray-600 bg-white border border-gray-200
                             rounded-xl hover:bg-gray-50 transition-colors disabled:opacity-50"
                >
                  Keep photo
                </button>
                <button
                  type="button"
                  onClick={remove}
                  disabled={isRemoving}
                  className="flex items-center gap-2 px-4 py-2 text-sm font-semibold text-white bg-red-600
                             hover:bg-red-700 rounded-xl transition-colors disabled:opacity-70"
                >
                  {isRemoving
                    ? <><Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />Removing…</>
                    : 'Yes, remove'}
                </button>
              </div>
            </div>
          )}

          {/* The choices */}
          {view === 'choose' && (
            <>
              {hasPhoto && (
                <div className="flex justify-center">
                  <UserAvatar avatarUrl={photoUrl} name={name}
                              className="w-28 h-28 ring-4 ring-sky-100 shadow-lg" />
                </div>
              )}

              <PhotoDropZone onFile={choose} />

              {hasPhoto && (
                <div className="pt-1 border-t border-gray-100 flex justify-center">
                  <button
                    type="button"
                    onClick={() => { setError(null); setConfirmingRemove(true); }}
                    className="mt-4 flex items-center gap-2 px-4 py-2 text-xs font-semibold text-red-500
                               bg-red-50 hover:bg-red-100 border border-red-200 rounded-xl transition-colors"
                  >
                    <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    Remove Photo
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
};
