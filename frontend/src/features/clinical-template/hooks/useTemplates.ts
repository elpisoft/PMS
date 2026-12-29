import { useState, useEffect, useCallback, useRef } from 'react';
import {
  getTemplates,
  createTemplate as apiCreateTemplate,
  updateTemplate as apiUpdateTemplate,
  archiveTemplate as apiArchiveTemplate,
  createTemplateVersion as apiCreateVersion,
  duplicateTemplate as apiDuplicateTemplate,
} from '../clinical-templates.api';
import { templateErrorMessage } from '../templateDuplicate.helpers';
import type { ClinicalTemplate } from '@/types/clinicalTemplate';
import toast from 'react-hot-toast';

export const useTemplates = () => {
  const [templates, setTemplates] = useState<ClinicalTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [duplicatingId, setDuplicatingId] = useState<number | null>(null);
  const duplicating = useRef(false);

  const fetchTemplates = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getTemplates();
      setTemplates(data);
    } catch (err: any) {
      toast.error(err.response?.data?.detail || 'Failed to load templates');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchTemplates();
  }, [fetchTemplates]);

  const createTemplate = async (data: Partial<ClinicalTemplate>) => {
    setSaving(true);
    try {
      const created = await apiCreateTemplate(data);
      setTemplates((prev) => [created, ...prev]);
      toast.success('Template created');
      return created;
    } catch (err: any) {
      toast.error(templateErrorMessage(err, 'Failed to create template'));
      throw err;
    } finally {
      setSaving(false);
    }
  };

  const updateTemplate = async (id: number, data: Partial<ClinicalTemplate>) => {
    setSaving(true);
    try {
      const updated = await apiUpdateTemplate(id, data);
      setTemplates((prev) => prev.map((t) => (t.id === id ? updated : t)));
      toast.success('Template updated');
      return updated;
    } catch (err: any) {
      toast.error(templateErrorMessage(err, 'Failed to update template'));
      throw err;
    } finally {
      setSaving(false);
    }
  };

  const archiveTemplate = async (id: number) => {
    try {
      await apiArchiveTemplate(id);
      setTemplates((prev) =>
        prev.map((t) => (t.id === id ? { ...t, is_archived: true, is_active: false } : t))
      );
      toast.success('Template archived');
    } catch (err: any) {
      toast.error(err.response?.data?.detail || 'Failed to archive template');
      throw err;
    }
  };

  const createVersion = async (id: number) => {
    try {
      const newVersion = await apiCreateVersion(id);
      setTemplates((prev) => [newVersion, ...prev]);
      toast.success(`Version ${newVersion.version} created`);
      return newVersion;
    } catch (err: any) {
      toast.error(err.response?.data?.detail || 'Failed to create version');
      throw err;
    }
  };

  /**
   * Save a copy as "<name> Copy N" and put it at the top of the list. Resolves to the new template, or null when it could
   * not be made (the reason is shown). One copy at a time: a second click while one is being made does nothing, so a
   * double click cannot make two copies.
   */
  const duplicateTemplate = async (id: number): Promise<ClinicalTemplate | null> => {
    if (duplicating.current) return null;
    duplicating.current = true;
    setDuplicatingId(id);
    try {
      const created = await apiDuplicateTemplate(id);
      setTemplates((prev) => [created, ...prev]);
      toast.success(`Created "${created.name}"`);
      return created;
    } catch (err) {
      toast.error(templateErrorMessage(err, 'Failed to duplicate template'));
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
    createVersion,
    duplicateTemplate,
    refetch: fetchTemplates,
  };
};