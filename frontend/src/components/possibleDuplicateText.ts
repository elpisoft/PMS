import type { PossibleDuplicateNoticeData } from '../types/patient';

/** The sentence staff read. The existing client is named only when the server says this user may see them. */
export const possibleDuplicateText = (notice: PossibleDuplicateNoticeData): string => {
  const who = notice.other_full_name
    ? `${notice.other_full_name}${notice.other_patient_number ? ` (${notice.other_patient_number})` : ''}`
    : 'a client of your clinic';
  const matching = notice.matched ? ` Matching details: ${notice.matched}.` : '';
  return `This client was created from an online booking and may already be registered as ${who}.${matching} If they are the same person, merge them from Clients.`;
};
