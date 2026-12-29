import { queryClient } from '@/lib/queryClient';
import { resetClinicUsersCache } from '@/features/appointments/hooks/useClinicUsers';
import { diaryKeys } from '@/features/appointments/hooks/diaryQueries';

/**
 * Other screens keep lists that include a person's photo link: the Diary's appointments and the staff pickers.
 * The old photo file is deleted when the photo changes, so a kept list would show the default picture until it was
 * reloaded. Dropping those lists makes the next visit fetch the new link.
 */
export const forgetCachedAvatars = () => {
  resetClinicUsersCache();
  void queryClient.invalidateQueries({ queryKey: diaryKeys.all });
};
