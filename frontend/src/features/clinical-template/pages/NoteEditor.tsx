import React, { useState, useEffect, useCallback } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { DashboardLayout } from '@/features/dashboard/components/DashboardLayout';
import { DynamicFormRenderer } from '../components/DynamicFormRenderer';
import { Save, FileSignature, AlertCircle, Printer } from 'lucide-react';
import { useClinicalNote } from '../hooks/useClinicalNote';
import { useAutoSave } from '../hooks/useAutoSave';
import { getPrintNoteHtml } from '../clinical-templates.api';
import { PrintPreviewModal } from '@/components/print/PrintPreviewModal';
import toast from 'react-hot-toast';
import { isChoiceType, isUnspecifiedOther } from '../otherOption.helpers';
import { EditAccessNotice } from '@/features/record-editing/components/EditAccessNotice';
import { canEditRecord } from '@/features/record-editing/record-editing.helpers';

export const NoteEditor: React.FC = () => {
  const { noteId } = useParams<{ noteId: string }>();
  const navigate = useNavigate();
  const isNewNote = noteId === 'new';

  const { note, template, loading, saving, saveNote } = useClinicalNote(
    isNewNote ? null : Number(noteId)
  );

  const [formValues, setFormValues] = useState<Record<string, any>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [isSigning, setIsSigning] = useState(false);
  const [isPrintOpen, setIsPrintOpen] = useState(false);
  // Only the author may edit a note (client concern 12); anyone else reads it. The server refuses a save either way.
  const mayEdit = canEditRecord(note?.edit_access);

  useEffect(() => {
    if (note?.decrypted_content) {
      const mergedValues = { ...note.decrypted_content };
      if (note.chart_annotation_data) {
        Object.entries(note.chart_annotation_data).forEach(([fieldId, annotationData]: [string, any]) => {
          mergedValues[fieldId] = {
            canvas_image: mergedValues[fieldId] || null,
            doodle_data: annotationData.doodle_data || [],
          };
        });
      }
      setFormValues(mergedValues);
    }
  }, [note]);

  const { lastSaved, isAutoSaving } = useAutoSave({
    data: formValues,
    onSave: async (data) => {
      if (!isNewNote && note?.status !== 'finalized' && mayEdit) {
        await saveNote({ content: data }, true);
      }
    },
    interval: 30000,
    enabled: !isNewNote && note?.status !== 'finalized' && mayEdit,
  });

  const handleFieldChange = useCallback((fieldId: string, value: any) => {
    setFormValues((prev) => ({
      ...prev,
      [fieldId]: value,
    }));
    
    setErrors((prev) => {
      const newErrors = { ...prev };
      delete newErrors[fieldId];
      return newErrors;
    });
  }, []);

  const validateForm = (): boolean => {
    const newErrors: Record<string, string> = {};

    template?.structure.sections.forEach((section) => {
      section.fields.forEach((field) => {
        if (field.required && !formValues[field.id]) {
          newErrors[field.id] = `${field.label} is required`;
        } else if (field.required && isChoiceType(field.type) && isUnspecifiedOther(formValues[field.id])) {
          // A required choice answered only with "Other (please specify)" needs the specifying text (client concern 11).
          newErrors[field.id] = `Please specify your answer for ${field.label}`;
        }
      });
    });

    setErrors(newErrors);
    return Object.keys(newErrors).length === 0;
  };

  const handleSave = async () => {
    if (!validateForm()) {
      toast.error('Please fill in all required fields');
      return;
    }

    try {
      await saveNote({ content: formValues });
      toast.success('Note saved successfully');
    } catch (error) {
      toast.error('Failed to save note');
    }
  };

  const handleSign = async () => {
    if (!validateForm()) {
      toast.error('Please fill in all required fields before signing');
      return;
    }

    setIsSigning(true);
    try {
      await saveNote({ content: formValues });
      toast.success('Note signed successfully');
      navigate('/clinical-notes');
    } catch (error) {
      toast.error('Failed to sign note');
    } finally {
      setIsSigning(false);
    }
  };

  if (loading) {
    return (
      <DashboardLayout>
        <div className="flex items-center justify-center h-full">
          <div className="text-gray-600">Loading...</div>
        </div>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout>
      <div className="h-full flex flex-col overflow-hidden bg-gray-50">
        {/* Header */}
        <div className="flex-shrink-0 bg-white border-b border-gray-200 p-4">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold text-gray-900">
                {isNewNote ? 'New Clinical Note' : 'Edit Clinical Note'}
              </h1>
              <p className="text-sm text-gray-600 mt-1">
                {note?.patient_name} • {template?.name}
              </p>
            </div>

            <div className="flex items-center gap-2">
              {/* Auto-save indicator */}
              {note?.status !== 'finalized' && mayEdit && lastSaved && (
                <div className="text-sm text-gray-500">
                  {isAutoSaving ? 'Saving...' : `Saved ${lastSaved}`}
                </div>
              )}

              {/* Save Button */}
              {note?.status !== 'finalized' && mayEdit && (
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="px-4 py-2 bg-sky-600 text-white rounded-lg hover:bg-sky-700 transition-colors disabled:opacity-50 flex items-center gap-2"
                >
                  <Save className="w-4 h-4" />
                  {saving ? 'Saving...' : 'Save Draft'}
                </button>
              )}

              {/* Sign Button */}
              {note?.status !== 'finalized' && mayEdit && (
                <button
                  onClick={handleSign}
                  disabled={isSigning || saving}
                  className="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 transition-colors disabled:opacity-50 flex items-center gap-2"
                >
                  <FileSignature className="w-4 h-4" />
                  {isSigning ? 'Signing...' : 'Sign & Finalize'}
                </button>
              )}

              {/* Signed Badge */}
              {note?.status === 'finalized' && (
                <div className="px-4 py-2 bg-green-100 text-green-700 rounded-lg flex items-center gap-2">
                  <FileSignature className="w-4 h-4" />
                  Signed
                </div>
              )}

              {/* Print Button - only show for existing notes */}
              {!isNewNote && note && (
                <button
                  onClick={() => setIsPrintOpen(true)}
                  className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg hover:bg-gray-200 transition-colors flex items-center gap-2"
                  title="Print Clinical Note"
                >
                  <Printer className="w-4 h-4" />
                  Print
                </button>
              )}
            </div>
          </div>

          {!isNewNote && note && note.status !== 'finalized' && (
            <EditAccessNotice
              kind="note"
              recordId={note.id}
              access={note.edit_access}
              onRequested={() => undefined /* only drafts show the notice here, and a draft needs no request */}
              className="mt-4"
            />
          )}

          {/* Warning for signed notes */}
          {note?.status === 'finalized' && (
            <div className="mt-4 bg-amber-50 border border-amber-200 rounded-lg p-3 flex items-start gap-2">
              <AlertCircle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
              <div className="text-sm text-amber-800">
                This note has been signed and cannot be edited. Signed on{' '}
                {new Date(note.signed_at!).toLocaleDateString()}.
              </div>
            </div>
          )}
        </div>

        {/* Form Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {template && (
            <DynamicFormRenderer
              sections={template.structure.sections}
              values={formValues}
              onChange={handleFieldChange}
              errors={errors}
              disabled={note?.status === 'finalized' || !mayEdit}
            />
          )}
        </div>
      </div>

      {/* Print preview with header authentication; no token in any address (print remediation, 2026-12-05). */}
      {note && (
        <PrintPreviewModal
          isOpen={isPrintOpen}
          onClose={() => setIsPrintOpen(false)}
          documentKey={note.id}
          loadHtml={(signal) => getPrintNoteHtml(note.id, signal)}
          documentLabel="clinical note"
          subtitle={note.template_name || 'Clinical note'}
          printLabel="Print Note"
        />
      )}
    </DashboardLayout>
  );
};