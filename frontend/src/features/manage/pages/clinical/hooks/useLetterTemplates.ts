import { useState, useEffect, useCallback, useRef } from 'react';
import toast from 'react-hot-toast';
import { 
  getLetterTemplates, 
  createLetterTemplate as createAPI, 
  updateLetterTemplate as updateAPI, 
  archiveLetterTemplate as archiveAPI,
  duplicateLetterTemplate as duplicateAPI,
} from '@/features/clinical-documentation/api/letterTemplates.api';
import { templateErrorMessage } from '@/features/clinical-template/templateDuplicate.helpers';
import type { LetterTemplate } from '@/features/clinical-documentation/api/letterTemplates.api';

export const useLetterTemplates = () => {
  const [templates, setTemplates] = useState<LetterTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [duplicatingId, setDuplicatingId] = useState<number | null>(null);
  const duplicating = useRef(false);

  const fetchTemplates = useCallback(async () => {
    try {
      setLoading(true);
      const data = await getLetterTemplates();
      setTemplates(data);
    } catch (err) {
      toast.error('Failed to load letter templates');
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
  }, [fetchTemplates]);

  const createTemplate = async (data: Partial<LetterTemplate>) => {
    try {
      setSaving(true);
      await createAPI(data);
      toast.success('Letter Template created successfully');
      await fetchTemplates();
    } catch (err) {
      toast.error(templateErrorMessage(err, 'Failed to create letter template'));
      throw err;
    } finally {
      setSaving(false);
    }
  };

  const updateTemplate = async (id: number, data: Partial<LetterTemplate>) => {
    try {
      setSaving(true);
      await updateAPI(id, data);
      toast.success('Letter Template updated successfully');
      await fetchTemplates();
    } catch (err) {
      toast.error(templateErrorMessage(err, 'Failed to update letter template'));
      throw err;
    } finally {
      setSaving(false);
    }
  };

  const archiveTemplate = async (id: number) => {
    try {
      await archiveAPI(id);
      toast.success('Letter Template archived');
      await fetchTemplates();
    } catch (err) {
      toast.error('Failed to archive letter template');
      throw err;
    }
  };

  /**
   * Save a copy as "<name> Copy N" and put it at the top of the list. Resolves to the new template, or null when it could
   * not be made (the reason is shown). One copy at a time, so a double click cannot make two copies.
   */
  const duplicateTemplate = async (id: number): Promise<LetterTemplate | null> => {
    if (duplicating.current) return null;
    duplicating.current = true;
    setDuplicatingId(id);
    try {
      const created = await duplicateAPI(id);
      setTemplates((prev) => [created, ...prev]);
      toast.success(`Created "${created.name}"`);
      return created;
    } catch (err) {
      toast.error(templateErrorMessage(err, 'Failed to duplicate letter template'));
      return null;
    } finally {
      duplicating.current = false;
      setDuplicatingId(null);
    }
  };

  return {
    templates,
    loading,
    saving,
    duplicatingId,
    createTemplate,
    updateTemplate,
    archiveTemplate,
    duplicateTemplate,
    refreshTemplates: fetchTemplates
  };
};
