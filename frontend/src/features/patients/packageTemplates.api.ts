import axiosInstance from '@/lib/axios';

/**
 * Clinic packages (client concern 8.A, 2026-12-26): the standard packages a clinic defines once under
 * Manage > Clinical > Clinic Packages. Staff add a Private Package Session for a patient from an active one, and the
 * patient's package keeps its own copy, so changing a clinic package never changes a package already given out.
 * Staff-only data: nothing here reaches online booking.
 */
const BASE_URL = '/package-templates/';

export interface PackageTemplateItem {
  id: number;
  service: number;
  service_name: string;
  service_color: string;
  /** The service's own price, shown for comparison. The package price is set separately. */
  service_price: string;
  quantity: number;
  /** False once the service was turned off or removed. */
  is_available: boolean;
}

export interface PackageTemplate {
  id: number;
  name: string;
  description: string;
  /**
   * Money. Client concern 8.G (2026-12-28): the server leaves it out for a person who is neither an Owner or Branch Manager
   * nor allowed to record payments (a Practitioner, a read-only user), so it is `undefined` there, never "0.00".
   */
  price?: string;
  validity_days: number | null;
  is_active: boolean;
  items: PackageTemplateItem[];
  total_sessions: number;
  /** Money, left out together with `price`: what the same sessions cost at the individual service prices. */
  regular_total?: string;
  /** How many patient packages were made from it. */
  assigned_count: number;
  unavailable_services: string[];
  created_by: number | null;
  created_by_name: string | null;
  modified_by: number | null;
  modified_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface PackageTemplateInput {
  name: string;
  description: string;
  price: string;
  validity_days: number | null;
  is_active: boolean;
  items: { service: number; quantity: number }[];
}

export const getPackageTemplates = async (params?: { is_active?: boolean }): Promise<PackageTemplate[]> => {
  const response = await axiosInstance.get(BASE_URL, { params });
  return response.data.results ?? response.data;
};

export const createPackageTemplate = async (data: PackageTemplateInput): Promise<PackageTemplate> => {
  const response = await axiosInstance.post(BASE_URL, data);
  return response.data;
};

export const updatePackageTemplate = async (
  id: number,
  data: Partial<PackageTemplateInput>,
): Promise<PackageTemplate> => {
  const response = await axiosInstance.patch(`${BASE_URL}${id}/`, data);
  return response.data;
};
