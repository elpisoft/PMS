import { useMutation, useQueryClient } from '@tanstack/react-query';
import toast from 'react-hot-toast';
import { apiErrorLines, deleteCustomMeasure } from '../outcomes.api';

/** Delete a custom measure after the person confirms. Saved results are kept. */
export const useDeleteMeasure = () => {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: deleteCustomMeasure,
    onSuccess: () => {
      toast.success('Outcome measure deleted');
      void queryClient.invalidateQueries({ queryKey: ['outcomes'] });
    },
    onError: (err) => toast.error(apiErrorLines(err).join(' ')),
  });
  return {
    busy: mutation.isPending,
    remove: (code: string, name: string) => {
      if (window.confirm(`Delete "${name}"? It can no longer be used for new results. Results already recorded stay in patients' histories.`)) {
        mutation.mutate(code);
      }
    },
  };
};
