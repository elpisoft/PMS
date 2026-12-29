import axiosInstance from '@/lib/axios';

/**
 * One discipline of the signed-in user's clinic, as the server lists it (client concern 6, 2026-12-25): the six built-in
 * ones, then the ones the clinic added. A clinic's own disciplines belong to the main clinic and are shared by all of
 * its branches; another clinic never sees them.
 */
export interface DisciplineRow {
  /** null for the six built-in disciplines, which are not rows. */
  id: number | null;
  /** The code saved on practitioners and services. It never changes, even when the discipline is renamed. */
  value: string;
  /** The name people read. */
  label: string;
  is_custom: boolean;
  /** A hidden discipline is not offered for new choices but stays valid wherever it is already saved. */
  is_active: boolean;
  practitioner_count: number;
  service_count: number;
  /** Only a discipline the clinic added, and that nothing uses. Hiding is always possible. */
  can_delete: boolean;
}

export const clinicDisciplineApi = {
  /** Anyone signed in may read the list. */
  list: async (): Promise<DisciplineRow[]> => {
    const res = await axiosInstance.get('/clinic-disciplines/');
    return res.data;
  },

  /** Owner and Branch Manager only. */
  create: async (label: string): Promise<DisciplineRow> => {
    const res = await axiosInstance.post('/clinic-disciplines/', { label });
    return res.data;
  },

  /** Rename or hide / show. The code is never changed. */
  update: async (id: number, changes: { label?: string; is_active?: boolean }): Promise<DisciplineRow> => {
    const res = await axiosInstance.patch(`/clinic-disciplines/${id}/`, changes);
    return res.data;
  },

  /** Only while nothing uses it. */
  remove: async (id: number): Promise<void> => {
    await axiosInstance.delete(`/clinic-disciplines/${id}/`);
  },
};
