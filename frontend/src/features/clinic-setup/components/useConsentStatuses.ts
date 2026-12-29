import { useCallback, useEffect, useState } from 'react';
import { getBranchConsentForm } from '@/features/clinics/clinic.api';
import type { ConsentRow } from './consentForm.helpers';

/**
 * Loads every branch's consent status for a list. `loaded` is true once every branch has answered; a branch
 * that could not be loaded is `null` in `rows`. Call `reload()` after a save.
 */
export const useConsentStatuses = (branchIds: number[]) => {
  const [rows, setRows] = useState<Record<number, ConsentRow | null>>({});
  const [loaded, setLoaded] = useState(false);
  const [tick, setTick] = useState(0);
  const key = branchIds.join(',');

  useEffect(() => {
    if (!key) return;
    let cancelled = false;
    const ids = key.split(',').map(Number);
    Promise.all(
      ids.map(async (id): Promise<[number, ConsentRow | null]> => {
        try {
          const form = await getBranchConsentForm(id);
          return [id, {
            status: form.status,
            is_active: form.is_active,
            content_type: form.content_type,
            file_name: form.file_name,
            created_at: form.created_at,
            updated_at: form.updated_at,
            created_by_name: form.created_by_name,
            updated_by_name: form.updated_by_name,
          }];
        } catch (e) {
          console.error('Failed to load consent form status for branch', id, e);
          return [id, null];
        }
      }),
    ).then((entries) => {
      if (cancelled) return;
      setRows((prev) => ({ ...prev, ...Object.fromEntries(entries) }));
      setLoaded(true);
    });
    return () => { cancelled = true; };
  }, [key, tick]);

  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { rows, loaded, reload };
};
