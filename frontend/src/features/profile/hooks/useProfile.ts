import { useState, useCallback } from 'react';
import {
  getMyProfile,
  updateMyProfile,
  uploadAvatar,
  removeAvatar,
  resetPassword,
  updatePassword,
  type UpdateProfileData,
  type PasswordRotation,
} from '../services/profile.api';
import { avatarErrorMessage, type PhotoChange } from '../avatar.helpers';
import { forgetCachedAvatars } from '../avatarCaches';
import type { User } from '@/types/auth';
import { useAuthStore } from '@/store/auth.store';
import toast from 'react-hot-toast';

export const useProfile = (initialUser: User | null) => {
  const [user,              setUser]              = useState<User | null>(initialUser);
  const [isSaving,          setIsSaving]          = useState(false);
  const [isResettingPw,     setIsResettingPw]     = useState(false);
  const [isUpdatingPw,      setIsUpdatingPw]      = useState(false);
  const [isUploadingAvatar, setIsUploadingAvatar] = useState(false);
  const [isRemovingAvatar,  setIsRemovingAvatar]  = useState(false);

  /* ── helper: persist user everywhere ── */
  const syncUser = useCallback((updated: User) => {
    setUser(updated);
    localStorage.setItem('user', JSON.stringify(updated));
    // auth.store exposes updateUser, not setUser
    useAuthStore.getState().updateUser(updated);
  }, []);

  /* ── Refresh from server ── */
  const refresh = useCallback(async () => {
    try {
      const fresh = await getMyProfile();
      syncUser(fresh);
    } catch {
      toast.error('Failed to refresh profile');
    }
  }, [syncUser]);

  /* ── Update name and phone ── */
  const saveProfile = useCallback(async (data: UpdateProfileData) => {
    setIsSaving(true);
    try {
      const updated = await updateMyProfile(data);
      syncUser(updated);
      toast.success('Profile updated successfully');
      return true;
    } catch (err: unknown) {
      const error = err as { response?: { data?: unknown } };
      const msg =
        error?.response?.data instanceof Object
          ? Object.values(error?.response?.data ?? {})?.[0]
          : 'Failed to update profile';
      console.error('saveProfile error:', error?.response?.data ?? err);
      toast.error(String(msg));
      return false;
    } finally {
      setIsSaving(false);
    }
  }, [syncUser]);

  /* ── Profile photo: saved the moment it is chosen or removed (no "Edit Profile" needed) ──
   * Success is announced with a toast. A failure is handed back as a message, because the photo dialog is open and
   * shows it next to the photo. */
  const runAvatarChange = useCallback(async (
    send: () => Promise<User>,
    setBusy: (busy: boolean) => void,
    messages: { success: string; failure: string },
  ): Promise<PhotoChange> => {
    setBusy(true);
    try {
      syncUser(await send());
      forgetCachedAvatars();
      toast.success(messages.success);
      return { saved: true };
    } catch (err: unknown) {
      return { saved: false, message: avatarErrorMessage(err, messages.failure) };
    } finally {
      setBusy(false);
    }
  }, [syncUser]);

  const uploadPhoto = useCallback((file: File) => runAvatarChange(
    () => uploadAvatar(file),
    setIsUploadingAvatar,
    { success: 'Profile photo updated', failure: 'Could not upload your photo. Please try again.' },
  ), [runAvatarChange]);

  const removePhoto = useCallback(() => runAvatarChange(
    () => removeAvatar(),
    setIsRemovingAvatar,
    { success: 'Profile photo removed', failure: 'Could not remove your photo. Please try again.' },
  ), [runAvatarChange]);

  /* ── Reset password ── */
  const doResetPassword = useCallback(async (): Promise<boolean> => {
    setIsResettingPw(true);
    try {
      const refreshToken = localStorage.getItem('refresh_token') ?? undefined;
      const res = await resetPassword({ refresh_token: refreshToken });

      if (res.email_sent) {
        toast.success(
          'New password sent to your email. You will be logged out.',
          { duration: 4000 }
        );
      } else {
        toast.error(res.detail);
        return false;
      }

      setTimeout(() => {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        localStorage.removeItem('user');
        localStorage.removeItem('auth-storage');
        window.location.href = '/login';
      }, 2500);

      return true;
    } catch (err: unknown) {
      const error = err as { response?: { data?: unknown } };
      console.error('doResetPassword error:', error?.response?.data ?? err);
      const msg = error?.response?.data instanceof Object
        ? (error?.response?.data as { detail?: string })?.detail
        : 'Password reset failed';
      toast.error(msg || 'Password reset failed');
      return false;
    } finally {
      setIsResettingPw(false);
    }
  }, []);

  /* ── Account-settings password update (auto or manual + rotation) ── */
  const doUpdatePassword = useCallback(async (
    type: 'auto' | 'manual',
    password: string | undefined,
    rotation: PasswordRotation,
  ): Promise<boolean> => {
    setIsUpdatingPw(true);
    try {
      await updatePassword({ type, password, rotation });
      if (type === 'auto') {
        toast.success('New password sent to your email. You will be logged out.', { duration: 4000 });
        // Auto logout after 5 seconds — user must re-login with new temp password
        setTimeout(() => {
          localStorage.removeItem('access_token');
          localStorage.removeItem('refresh_token');
          localStorage.removeItem('user');
          localStorage.removeItem('auth-storage');
          window.location.href = '/login';
        }, 5000);
      } else {
        toast.success('Password updated successfully.');
        await refresh();
      }
      return true;
    } catch (err: unknown) {
      const error = err as { response?: { data?: unknown } };
      const msg = error?.response?.data instanceof Object
        ? (error?.response?.data as { detail?: string })?.detail
        : 'Password update failed';
      toast.error(msg || 'Password update failed');
      return false;
    } finally {
      setIsUpdatingPw(false);
    }
  }, [refresh]);

  return {
    user,
    isSaving,
    isUploadingAvatar,
    isRemovingAvatar,
    isResettingPw,
    isUpdatingPw,
    refresh,
    syncUser,
    saveProfile,
    uploadPhoto,
    removePhoto,
    doResetPassword,
    doUpdatePassword,
  };
};