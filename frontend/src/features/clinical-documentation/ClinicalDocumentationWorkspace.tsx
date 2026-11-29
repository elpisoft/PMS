import { useEffect } from 'react';
import { useNavigate, useParams, useLocation } from 'react-router-dom';
import { usePatientProfileContext } from '@/features/patients/context/PatientProfileContext';
import { ClinicalWorkspaceProvider, useClinicalWorkspace } from './context/ClinicalWorkspaceContext';
import { WorkspaceTemplatesPanel } from './components/WorkspaceTemplatesPanel';
import { WorkspaceRightPanel } from './components/WorkspaceRightPanel';
import { WorkspaceLettersPanel } from './components/WorkspaceLettersPanel';
import { ClinicalLetterEditor } from './components/ClinicalLetterEditor';
import { ClinicalNoteEditor } from './components/ClinicalNoteEditor';
import { ViewClinicalLetterModal } from './components/ViewClinicalLetterModal';
import { WorkspaceOutcomesPanel } from '@/features/outcomes/components/WorkspaceOutcomesPanel';
import { usePermissions } from '@/hooks/usePermissions';

const ClinicalWorkspaceLayout = () => {
  const navigate = useNavigate();
  const { caseId } = useParams();
  const { cases, patient } = usePatientProfileContext();
  const { selectedCaseId, setSelectedCaseId, editorContext, activeLeftTab, setActiveLeftTab } = useClinicalWorkspace();
  const location = useLocation();
  const { canView } = usePermissions();
  const state = location.state as { appointmentId?: number; leftTab?: string } | null;
  // Coming back from the outcome measure builder opens the tab the person left from.
  useEffect(() => {
    if (state?.leftTab === 'outcomes') setActiveLeftTab('outcomes');
  }, [state?.leftTab, setActiveLeftTab]);

  const currentCase = cases.find(c => c.id === Number(caseId));

  // Sync context with URL caseId
  useEffect(() => {
    if (caseId && Number(caseId) !== selectedCaseId) {
      setSelectedCaseId(Number(caseId));
    }
  }, [caseId, selectedCaseId, setSelectedCaseId]);


  const isNoteEditorActive = editorContext.type === 'NEW_NOTE' || editorContext.type === 'COPY_NOTE' || editorContext.type === 'EDIT_NOTE';
  const isLetterEditorActive = editorContext.type === 'NEW_LETTER' || editorContext.type === 'EDIT_LETTER';
  const isEditorActive = isNoteEditorActive || isLetterEditorActive;

  return (
    <>
      <div className="absolute inset-0 bg-white flex flex-col overflow-hidden">
        <div className="px-6 py-4 bg-slate-50 border-b border-slate-200 flex-shrink-0 flex items-center gap-2">
          <button
            onClick={() => navigate(`/patients/${patient?.id}/cases`)}
            className="text-gray-500 hover:text-gray-700"
          >
            Clinical Notes
          </button>
          <span className="text-gray-400">»</span>
          <h1 className="text-base lg:text-xl font-bold text-slate-900">
            {patient ? `${patient.first_name} ${patient.last_name}` : 'Patient'}
            {currentCase && <span className="text-sky-600 font-medium ml-2">({currentCase.title})</span>}
          </h1>
        </div>

        <div className="flex-1 min-h-0 flex flex-row">
          {/* Left Panel: Templates / Letters / Editor */}
          <div className="w-[30%] 2xl:w-1/2 bg-white border-r border-slate-200 overflow-hidden flex flex-col min-h-0 transition-all duration-300">
            {isEditorActive ? (
              isLetterEditorActive ? (
                <ClinicalLetterEditor initialAppointmentId={state?.appointmentId} />
              ) : (
                <ClinicalNoteEditor initialAppointmentId={state?.appointmentId} />
              )
            ) : (
              <>
                {/* Left Panel Tabs */}
                <div className="flex border-b border-slate-200 bg-slate-50 overflow-x-auto hide-scrollbar flex-shrink-0">
                  <button
                    onClick={() => setActiveLeftTab('templates')}
                    className={`flex-1 min-w-[100px] py-2.5 text-sm font-semibold transition-colors ${activeLeftTab === 'templates' ? 'bg-white border-t-2 border-t-sky-600 text-sky-600' : 'text-slate-500 hover:text-slate-700'
                      }`}
                  >
                    Templates
                  </button>
                  <button
                    onClick={() => setActiveLeftTab('letters')}
                    className={`flex-1 min-w-[100px] py-2.5 text-sm font-semibold transition-colors ${activeLeftTab === 'letters' ? 'bg-white border-t-2 border-t-sky-600 text-sky-600' : 'text-slate-500 hover:text-slate-700'
                      }`}
                  >
                    Letters
                  </button>
                  {canView('outcome_measures') && (
                    <button
                      onClick={() => setActiveLeftTab('outcomes')}
                      className={`flex-1 min-w-[100px] py-2.5 text-sm font-semibold transition-colors ${activeLeftTab === 'outcomes' ? 'bg-white border-t-2 border-t-sky-600 text-sky-600' : 'text-slate-500 hover:text-slate-700'
                        }`}
                    >
                      Outcomes
                    </button>
                  )}
                </div>
                <div className="flex-1 overflow-y-auto">
                  {activeLeftTab === 'templates' ? <WorkspaceTemplatesPanel /> : activeLeftTab === 'letters' ? <WorkspaceLettersPanel /> : <WorkspaceOutcomesPanel />}
                </div>
              </>
            )}
          </div>

          {/* Right Panel: Content Feed */}
          <div className="w-[70%] 2xl:w-1/2 bg-white overflow-hidden flex flex-col min-h-0 transition-all duration-300">
            <WorkspaceRightPanel />
          </div>
        </div>
      </div>

      {editorContext.type === 'VIEW_LETTER' && editorContext.letterId && (
        <ViewClinicalLetterModal letterId={editorContext.letterId} />
      )}
    </>
  );
};

export const ClinicalDocumentationWorkspace = () => {
  const { caseId } = useParams();
  return (
    <ClinicalWorkspaceProvider initialCaseId={caseId ? Number(caseId) : undefined}>
      <ClinicalWorkspaceLayout />
    </ClinicalWorkspaceProvider>
  );
};

export default ClinicalDocumentationWorkspace;
