import { useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '@/store/auth.store';
import { getPackageTemplates, type PackageTemplate } from '../packageTemplates.api';

/** Every clinic-package query starts with this, so one `invalidateQueries` refreshes them all. */
export const PACKAGE_TEMPLATES_QUERY_KEY = ['package-templates'] as const;

interface UsePackageTemplatesOptions {
  /** Only the packages staff can add to a client right now. Used by the Add Private Package Session screen. */
  activeOnly?: boolean;
  /** Hold the request until it is needed, for example until a dialog is opened. */
  enabled?: boolean;
}

/**
 * The clinic's standard packages (client concern 8.A, 2026-12-26), read from the server. Every signed-in user of the clinic
 * may read them; only an Owner or Branch Manager can change them, and the server enforces that.
 *
 * `refresh()` reloads every clinic-package list after a package is added, edited, turned on or off.
 */
export const usePackageTemplates = ({ activeOnly = false, enabled = true }: UsePackageTemplatesOptions = {}) => {
  const queryClient = useQueryClient();
  const isSignedIn = useAuthStore((state) => !!state.user);

  const query = useQuery<PackageTemplate[]>({
    queryKey: [...PACKAGE_TEMPLATES_QUERY_KEY, activeOnly ? 'active' : 'all'],
    queryFn: () => getPackageTemplates(activeOnly ? { is_active: true } : undefined),
    enabled: isSignedIn && enabled,
    staleTime: 15_000,
  });

  const refresh = useCallback(
    () => queryClient.invalidateQueries({ queryKey: PACKAGE_TEMPLATES_QUERY_KEY }),
    [queryClient],
  );

  return {
    templates: query.data ?? [],
    isLoading: query.isLoading,
    isError: query.isError,
    refresh,
  };
};
