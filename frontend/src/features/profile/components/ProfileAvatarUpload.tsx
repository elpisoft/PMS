import React, { useRef, useState } from 'react';
import { Camera } from 'lucide-react';
import { UserAvatar } from '@/components/UserAvatar';
import { AVATAR_PICK_MAX_MB, type PhotoChange } from '../avatar.helpers';
import { ProfilePhotoModal } from './ProfilePhotoModal';

interface ProfileAvatarUploadProps {
  avatarUrl?:   string | null;
  /** Used for the picture's description. */
  name?:        string;
  isUploading:  boolean;
  isRemoving:   boolean;
  /** Saves the photo straight away. */
  onFileSelect: (file: File) => Promise<PhotoChange>;
  /** Removes the photo straight away. */
  onRemove:     () => Promise<PhotoChange>;
}

/**
 * The profile photo with a camera button that is always visible (client concern 3, 2026-12-24).
 * The camera button, or the photo itself, opens a dialog: "Upload photo" when there is no photo yet, or "Profile photo"
 * with Remove Photo and a new upload when there is one. Photos are saved at once; there is no "Edit Profile" step and
 * no separate Save.
 */
export const ProfileAvatarUpload: React.FC<ProfileAvatarUploadProps> = ({
  avatarUrl, name, isUploading, isRemoving, onFileSelect, onRemove,
}) => {
  const badgeRef = useRef<HTMLButtonElement>(null);
  const [isOpen, setIsOpen] = useState(false);

  const photoUrl = avatarUrl ?? null;
  const hasPhoto = photoUrl !== null;
  const isBusy   = isUploading || isRemoving;
  const label    = hasPhoto ? 'Change profile photo' : 'Upload profile photo';

  const open  = () => setIsOpen(true);
  const close = () => {
    setIsOpen(false);
    badgeRef.current?.focus();   // back to where the person started
  };

  return (
    <div className="flex flex-col items-center gap-4">

      {/* ── Avatar circle ── */}
      <div className="relative">
        {/* Mouse and touch users can click the photo itself; the camera button below is the keyboard and screen-reader way in. */}
        <button
          type="button"
          tabIndex={-1}
          aria-hidden="true"
          onClick={open}
          disabled={isBusy}
          className="group relative block w-36 h-36 rounded-full ring-4 ring-sky-100 overflow-hidden
                     bg-gradient-to-br from-sky-500 to-sky-700 shadow-lg enabled:cursor-pointer"
        >
          <UserAvatar avatarUrl={photoUrl} name={name} className="w-full h-full" />

          {/* Hover hint */}
          <span className="absolute inset-0 bg-black/45 flex flex-col items-center justify-center
                           opacity-0 group-hover:opacity-100 transition-opacity">
            <Camera className="w-8 h-8 text-white mb-1" />
            <span className="text-white text-xs font-semibold tracking-wide">
              {hasPhoto ? 'Change Photo' : 'Upload Photo'}
            </span>
          </span>
        </button>

        {/* Camera badge: always visible, so first-time users and touch screens (no hover) can find it */}
        <button
          ref={badgeRef}
          type="button"
          onClick={open}
          disabled={isBusy}
          aria-label={label}
          aria-haspopup="dialog"
          title={label}
          className="absolute bottom-1 right-1 w-10 h-10 bg-sky-600 hover:bg-sky-700
                     disabled:opacity-60 disabled:cursor-not-allowed rounded-full flex items-center
                     justify-center shadow-lg ring-2 ring-white transition-colors
                     focus:outline-none focus-visible:ring-4 focus-visible:ring-sky-300"
        >
          <Camera className="w-5 h-5 text-white" aria-hidden="true" />
        </button>
      </div>

      <p className="text-xs text-gray-400 text-center">
        JPG, PNG or WebP · max {AVATAR_PICK_MAX_MB} MB
      </p>

      {isOpen && (
        <ProfilePhotoModal
          photoUrl={photoUrl}
          name={name}
          isUploading={isUploading}
          isRemoving={isRemoving}
          onUpload={onFileSelect}
          onRemove={onRemove}
          onClose={close}
        />
      )}
    </div>
  );
};
