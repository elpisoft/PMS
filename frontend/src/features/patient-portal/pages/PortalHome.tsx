import React, { useEffect, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { Search } from 'lucide-react';

import { createPortalConsent, fetchPortal, submitBooking, fetchActiveClinicConsent, fetchClinicConsentFile, createClinicConsentDocument, checkPortalEmail, type ClinicConsentFormData, type ClinicConsentDocumentPayload } from '../portal.api';
import { PortalSidebar }                     from '../components/PortalSidebar';
import { BranchStep }                        from '../components/BranchStep';
import { PractitionerStep }                  from '../components/PractitionerStep';
import { ServiceList }                       from '../components/ServiceList';
import { PortalAvailabilityCalendar }        from '../components/PortalAvailabilityCalendar';
import { PatientDetailsForm }                from '../components/PatientDetailsForm';
import { TermsAndConditionsModal }           from '../components/TermsAndConditionsModal';
import { ConsentFormModal }                  from '../components/ConsentFormModal';
import { ClinicConsentFormViewer }            from '../components/ClinicConsentFormViewer';
import { PortalFooterActions }               from '../components/PortalFooterActions';

import type {
  PortalData,
  PortalBranch,
  PortalPractitioner,
  PortalService,
  PortalCategory,
  BookingPayload,
} from '../types/portal';
import type { PatientFormData } from '../components/PatientDetailsForm';
import { validateEmailDetailed, validatePHPhoneDetailed, validateDOB, isMinorAge } from '@/utils/validation';

// ── After branch is picked, 4-step inner flow ─────────────────────────────────
type InnerStep = 'practitioner' | 'services' | 'datetime' | 'details';

const INNER_STEP_NUMBER: Record<InnerStep, number> = {
  practitioner: 2,
  services:     3,
  datetime:     4,
  details:      5,
};

const EMPTY_FORM: PatientFormData = {
  first_name:   '',
  last_name:    '',
  email:        '',
  phone:        '',
  notes:        '',
  date_of_birth: '',
};

export const PortalHome: React.FC = () => {
  const { token } = useParams<{ token: string }>();
  const navigate  = useNavigate();

  // ── Portal data ──────────────────────────────────────────────────────────
  const [portal,  setPortal]  = useState<PortalData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState<string | null>(null);

  // ── Branch gate ──────────────────────────────────────────────────────────
  const [selectedBranch, setSelectedBranch] = useState<PortalBranch | null>(null);

  // ── Inner step (only active after branch is chosen) ──────────────────────
  const [innerStep,            setInnerStep]            = useState<InnerStep>('practitioner');
  const [selectedPractitioner, setSelectedPractitioner] = useState<PortalPractitioner | null>(null);
  const [selectedService,      setSelectedService]      = useState<PortalService | null>(null);
  const [search,               setSearch]               = useState('');

  // ── Date / time ──────────────────────────────────────────────────────────
  const [selectedDate, setSelectedDate] = useState('');
  const [selectedSlot, setSelectedSlot] = useState('');

  // ── Patient form ─────────────────────────────────────────────────────────
  const [formData,   setFormData]   = useState<PatientFormData>(EMPTY_FORM);
  const [formError,  setFormError]  = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [acceptedTerms, setAcceptedTerms] = useState(false);
  const [acceptedConsent, setAcceptedConsent] = useState(false);
  const [signatureData, setSignatureData] = useState<string | null>(null);
  const [consentText, setConsentText] = useState<string>('');
  const [showTermsModal, setShowTermsModal] = useState(false);
  const [showConsentModal, setShowConsentModal] = useState(false);

  // Clinic consent form state
  const [clinicConsentForm, setClinicConsentForm] = useState<ClinicConsentFormData | null>(null);
  const [clinicConsentSignature, setClinicConsentSignature] = useState<string | null>(null);
  const [showClinicConsentModal, setShowClinicConsentModal] = useState(false);

  // ── Load portal ──────────────────────────────────────────────────────────
  useEffect(() => {
    if (!token) {
      setError('Please use the branch-specific booking link provided by your clinic.');
      setLoading(false);
      return;
    }
    
    fetchPortal(token)
      .then((data) => {
        setPortal(data);
        if (data.branches?.length) {
          // Auto-select the branch (since backend now restricts this to the current branch only)
          setSelectedBranch(data.branches[0]);
        }
      })
      .catch(() => setError('This booking page is unavailable or the link has expired.'))
      .finally(() => setLoading(false));

    // Also load the active clinic consent form (if any)
    fetchActiveClinicConsent(token)
      .then(setClinicConsentForm)
      .catch(() => {});
  }, [token]);

  // ── Branch selected → enter inner flow ───────────────────────────────────
  const handleSelectBranch = (branch: PortalBranch) => {
    setSelectedBranch(branch);
    // Reset downstream when re-choosing branch
    setSelectedPractitioner(null);
    setSelectedService(null);
    setSelectedDate('');
    setSelectedSlot('');
    setInnerStep('practitioner');
  };

  // ── Inner navigation ─────────────────────────────────────────────────────
  const handleSelectPractitioner = (p: PortalPractitioner) => {
    // Always reset service & date when practitioner changes (discipline may differ)
    setSelectedService(null);
    setSelectedDate('');
    setSelectedSlot('');
    setSelectedPractitioner(p);
  };

  const handleSelectService = (svc: PortalService) => {
    setSelectedService(svc);
    setSelectedDate('');
    setSelectedSlot('');
    setInnerStep('datetime'); // auto-advance to date/time picker
  };

  const handleInlineDateTimeConfirm = (date: string, slot: string) => {
    setSelectedDate(date);
    setSelectedSlot(slot);
    setInnerStep('details');
  };

  const handleContinue = () => {
    if (innerStep === 'practitioner' && selectedPractitioner) setInnerStep('services');
  };

  const handleBack = () => {
    if (innerStep === 'details')      { setInnerStep('datetime');     return; }
    if (innerStep === 'datetime')     { setInnerStep('services');     return; }
    if (innerStep === 'services')     { setInnerStep('practitioner'); return; }
    if (innerStep === 'practitioner') { setSelectedBranch(null);      return; }
  };

  // ── Submit ───────────────────────────────────────────────────────────────
  const handleSubmit = async () => {
    if (!token || !selectedService || !selectedDate || !selectedSlot) return;
    setFormError(null);

    if (!formData.is_returning_patient) {
      if (!formData.first_name.trim() || !formData.last_name.trim()) {
        setFormError('First and last name are required.'); return;
      }
      if (!formData.phone.trim()) {
        setFormError('Phone number is required.'); return;
      }
      if (!formData.phone.includes('*')) {
        const phoneErr = validatePHPhoneDetailed(formData.phone);
        if (phoneErr) { setFormError(phoneErr); return; }
      }
    }
    
    if (!formData.email.trim()) {
      setFormError('A valid email address is required.'); return;
    }
    const emailErr = validateEmailDetailed(formData.email);
    if (emailErr) { setFormError(emailErr); return; }
    const dobErr = validateDOB(formData.date_of_birth);
    if (dobErr) { setFormError(dobErr); return; }

    if (!formData.is_returning_patient && isMinorAge(formData.date_of_birth)) {
      if (!formData.emergency_contact_name?.trim()) {
        setFormError('Emergency Contact Name is required for minors.'); return;
      }
      if (!formData.emergency_contact_phone?.trim()) {
        setFormError('Emergency Contact Number is required for minors.'); return;
      }
      const ecPhoneErr = validatePHPhoneDetailed(formData.emergency_contact_phone);
      if (ecPhoneErr) { setFormError('Emergency Contact: ' + ecPhoneErr); return; }
      
      if (!formData.address_street?.trim() || !formData.address_barangay?.trim() || !formData.address_city?.trim() || !formData.address_province?.trim()) {
        setFormError('Complete Address (Street, Barangay, City, Province) is required for minors.'); return;
      }
    }

    const payload: BookingPayload = {
      service:               selectedService.id,
      branch:                selectedBranch?.id ?? null,
      practitioner:          selectedPractitioner?.id ?? null,
      patient_first_name:    formData.first_name,
      patient_last_name:     formData.last_name,
      patient_email:         formData.email,
      patient_phone:         formData.phone,
      patient_date_of_birth: formData.date_of_birth,
      notes:                 formData.notes,
      appointment_date:      selectedDate,
      appointment_time:      selectedSlot,
      is_returning_patient:  formData.is_returning_patient,
      patient_emergency_contact_name:  formData.emergency_contact_name,
      patient_emergency_contact_phone: formData.emergency_contact_phone,
      patient_address_street:          formData.address_street,
      patient_address_barangay:        formData.address_barangay,
      patient_address_city:            formData.address_city,
      patient_address_province:        formData.address_province,
    };

    if (!acceptedTerms || !acceptedConsent || !signatureData) {
      setFormError('Please complete Terms, Data Privacy Consent, and signature before booking.');
      return;
    }

    // If clinic has an active consent form, patient must sign it
    if (portal?.has_clinic_consent_form && clinicConsentForm && !clinicConsentSignature) {
      setFormError('Please complete the Clinic Consent Form before booking.');
      return;
    }

    setSubmitting(true);
    try {
      const fullName = formData.is_returning_patient 
        ? "Returning Patient" // Real name injected securely by backend
        : `${formData.first_name} ${formData.last_name}`.trim();

      const consent = await createPortalConsent(token, {
        full_name: fullName,
        email: formData.email,
        consent_text: consentText,
        signature: signatureData,
      });

      // If clinic has an active consent form, create the clinic consent document
      let clinicConsentDocId: number | undefined;
      if (clinicConsentForm && clinicConsentSignature) {
        const isPdfForm = clinicConsentForm.content_type === 'PDF';
        const clinicDocPayload: ClinicConsentDocumentPayload = {
          title: clinicConsentForm.title,
          // A PDF form sends no text: the server records the exact file the patient viewed.
          header_snapshot: isPdfForm ? '' : clinicConsentForm.header_content || '',
          body_snapshot: isPdfForm ? '' : clinicConsentForm.body_content,
          consent_file_id: isPdfForm ? clinicConsentForm.file_id : undefined,
          signature: clinicConsentSignature,
          consent_version: `v${clinicConsentForm.id}`,
          signer_full_name: fullName,
          signer_email: formData.email,
        };
        const clinicDocRes = await createClinicConsentDocument(token, clinicDocPayload);
        clinicConsentDocId = clinicDocRes.id;
      }

      const confirmation = await submitBooking(token, {
        ...payload,
        consent_id: consent.id,
        data_privacy_document_id: consent.document_id,
        clinic_consent_document_id: clinicConsentDocId,
      });
      navigate(`/portal/${token}/success`, { state: { confirmation } });
    } catch (err: unknown) {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const detail: string | undefined = (err as any).response?.data?.detail;
      if (detail && /updated its consent form/i.test(detail)) {
        // The clinic replaced its consent form while this page was open: get the new one and ask for a new signature.
        setClinicConsentSignature(null);
        fetchActiveClinicConsent(token).then(setClinicConsentForm);
      }
      setFormError(detail ?? 'Failed to submit booking. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const canContinue = innerStep === 'practitioner' && !!selectedPractitioner;

  // ── Filter practitioners by selected branch (real practitioners only — no "Any") ──
  const branchPractitioners = React.useMemo(() => {
    const all = portal?.practitioners ?? [];
    return all.filter((p: PortalPractitioner) => {
      if (p.id === null) return false; // exclude "Any Available"
      return p.branch_id === selectedBranch?.id;
    });
  }, [portal?.practitioners, selectedBranch]);

  // ── Filter services by selected practitioner's discipline + search ──────────
  const filteredCategories = React.useMemo(() => {
    const pracDiscipline = selectedPractitioner?.discipline ?? null;

    return (portal?.categories ?? [])
      .map((cat: PortalCategory) => ({
        ...cat,
        services: cat.services.filter((s: PortalService) => {
          // If no practitioner chosen yet → show nothing (handled by UI gate)
          if (!pracDiscipline) return false;
          // Match service discipline to practitioner discipline
          if (s.discipline !== pracDiscipline) return false;
          // Search filter
          if (
            search &&
            !s.name.toLowerCase().includes(search.toLowerCase()) &&
            !s.description.toLowerCase().includes(search.toLowerCase())
          ) return false;
          return true;
        }),
      }))
      .filter((cat: PortalCategory) => cat.services.length > 0);
  }, [portal?.categories, search, selectedPractitioner]);

  // ── Loading / error ───────────────────────────────────────────────────────
  if (loading) {
    return (
      <div className="min-h-screen bg-gray-100 flex items-center justify-center">
        <div className="animate-spin rounded-full h-12 w-12 border-2 border-transparent border-t-[#0575E6] border-r-[#5CDB95]" />
      </div>
    );
  }

  if (error || !portal) {
    return (
      <div className="min-h-screen bg-gray-100 flex items-center justify-center">
        <div className="text-center p-8">
          <p className="text-gray-600 text-lg">{error ?? 'Portal not found.'}</p>
        </div>
      </div>
    );
  }

  // ── GATE: Branch not yet selected → full-screen branch picker ────────────
  if (!selectedBranch) {
    return (
      <div className="min-h-screen bg-gray-50 flex flex-col">

        {/* Top header */}
        <div className="bg-white border-b border-gray-200 px-4 lg:px-8 py-4 lg:py-5 flex items-center gap-4">
          {portal.clinic_logo ? (
            <img
              src={portal.clinic_logo}
              alt={portal.clinic_name}
              className="w-10 h-10 rounded-xl object-cover border border-gray-200 shrink-0"
            />
          ) : (
            <div className="w-10 h-10 rounded-xl bg-primary-gradient flex items-center justify-center text-white font-bold text-base shrink-0">
              {portal.clinic_name.charAt(0)}
            </div>
          )}
          <div className="min-w-0">
            <h1 className="text-base lg:text-lg font-bold text-gray-900 truncate">
              {portal.heading || portal.clinic_name}
            </h1>
            {portal.description && (
              <p className="text-sm text-gray-500 truncate">{portal.description}</p>
            )}
          </div>
        </div>

        {/* Branch picker */}
        <div className="flex-1 overflow-y-auto p-4 lg:p-8 max-w-4xl mx-auto w-full">
          <BranchStep
            branches={portal.branches ?? []}
            selectedBranch={null}
            onSelect={handleSelectBranch}
          />
        </div>
      </div>
    );
  }

  // ── MAIN: Branch selected → sidebar + inner steps ─────────────────────────
  return (
    <div className="h-screen bg-gray-50 flex overflow-hidden">

      {/* Sidebar — desktop only (hidden on mobile/tablet) */}
      <div className="hidden lg:block">
        <PortalSidebar
          portal={portal}
          selectedPractitioner={selectedPractitioner}
          selectedService={selectedService}
          selectedDate={selectedDate}
          selectedSlot={selectedSlot}
          currentStep={INNER_STEP_NUMBER[innerStep]}
        />
      </div>

      {/* Main content */}
      <main className="flex-1 flex flex-col overflow-hidden">

        {/* Top bar */}
        <div className="sticky top-0 z-40 bg-white border-b border-gray-200 px-4 lg:px-8 py-3 lg:py-4 flex items-center gap-3 shadow-sm lg:shadow-none shrink-0">

          {/* Mobile/tablet: clinic logo + name + selected branch */}
          <div className="lg:hidden flex items-center gap-2.5 flex-1 min-w-0">
            {portal.clinic_logo ? (
              <img
                src={portal.clinic_logo}
                alt={portal.clinic_name}
                className="w-8 h-8 rounded-lg object-cover border border-gray-200 shrink-0"
              />
            ) : (
              <div className="w-8 h-8 rounded-lg bg-primary-gradient flex items-center justify-center text-white font-bold text-sm shrink-0">
                {portal.clinic_name.charAt(0)}
              </div>
            )}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-bold text-gray-900 leading-tight truncate">
                {portal.clinic_name}
              </p>
              {selectedBranch && (
                <p className="text-[11px] text-gray-500 leading-tight truncate">
                  {selectedBranch.name}
                </p>
              )}
            </div>
          </div>

          {/* Desktop: page heading */}
          <div className="hidden lg:block flex-1 min-w-0">
            <h1 className="text-xl font-bold text-gray-900">
              {portal.heading || portal.clinic_name}
            </h1>
            {portal.description && (
              <p className="text-sm text-gray-500">{portal.description}</p>
            )}
          </div>

          {/* Search bar — services step */}
          {innerStep === 'services' && (
            <div className="relative flex-1 lg:flex-none lg:w-64 min-w-0 max-w-xs lg:max-w-none">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search services..."
                className="w-full pl-9 pr-4 py-2 bg-gray-100 rounded-xl text-sm focus:outline-none focus:ring-2 focus:ring-[#0575E6]"
              />
            </div>
          )}
        </div>

        {/* Step content */}
        <div className="flex-1 overflow-y-auto p-4 lg:p-8">

          {innerStep === 'practitioner' && (
            <PractitionerStep
              practitioners={branchPractitioners}
              selectedPractitioner={selectedPractitioner}
              onSelect={handleSelectPractitioner}
            />
          )}

          {innerStep === 'services' && (
            <ServiceList
              categories={filteredCategories}
              selectedService={selectedService}
              selectedPractitioner={selectedPractitioner}
              onSelectService={handleSelectService}
            />
          )}

          {innerStep === 'datetime' && selectedService && token && (
            <PortalAvailabilityCalendar
              token={token}
              service={selectedService}
              practitioner={selectedPractitioner}
              onConfirm={handleInlineDateTimeConfirm}
              onClose={() => setInnerStep('services')}
            />
          )}

          {innerStep === 'details' && (
            <PatientDetailsForm
              formData={formData}
              formError={formError}
              onChange={setFormData}
              acceptedTerms={acceptedTerms}
              acceptedConsent={acceptedConsent}
              acceptedClinicConsent={Boolean(clinicConsentSignature)}
              signatureReady={Boolean(signatureData)}
              clinicConsentReady={Boolean(clinicConsentSignature)}
              hasClinicConsentForm={portal?.has_clinic_consent_form ?? false}
              onTermsChange={setAcceptedTerms}
              onOpenTerms={() => setShowTermsModal(true)}
              onOpenConsent={() => setShowConsentModal(true)}
              onOpenClinicConsent={() => setShowClinicConsentModal(true)}
              onCheckEmail={(email, dob) => checkPortalEmail(token!, { email, date_of_birth: dob })}
            />
          )}
        </div>

        {/* Footer actions — always visible above mobile bottom nav */}
        <div className="px-4 lg:px-8 pt-3 pb-24 lg:pb-6 bg-white border-t border-gray-200 shrink-0">
          <PortalFooterActions
            step={innerStep}
            canContinue={canContinue}
            submitting={submitting}
            onBack={handleBack}
            onContinue={handleContinue}
            onSubmit={handleSubmit}
          />
        </div>
      </main>

      {/* ── Mobile floating step indicator (hidden on desktop) ── */}
      <div className="lg:hidden fixed bottom-4 left-1/2 -translate-x-1/2 z-50 w-[calc(100%-2rem)] max-w-lg pointer-events-none">
        <div className="bg-white rounded-2xl shadow-xl border border-gray-100 px-4 py-3">
          <div className="flex items-center">
            {(
              [
                { number: 1, label: 'Location' },
                { number: 2, label: 'Provider' },
                { number: 3, label: 'Service'  },
                { number: 4, label: 'Date'     },
                { number: 5, label: 'Details'  },
              ] as { number: number; label: string }[]
            ).map((step, i, arr) => {
              const cur      = INNER_STEP_NUMBER[innerStep];
              const isActive = cur === step.number;
              const isDone   = cur > step.number;
              return (
                <React.Fragment key={step.number}>
                  <div className="flex flex-col items-center gap-0.5">
                    <div className={`w-2 h-2 rounded-full transition-all ${
                      isActive ? 'bg-[#0575E6] scale-125' : isDone ? 'bg-[#5CDB95]' : 'bg-gray-200'
                    }`} />
                    <span className={`text-[9px] leading-none whitespace-nowrap ${
                      isActive ? 'font-bold text-[#0575E6]' : isDone ? 'font-medium text-[#5CDB95]' : 'font-medium text-gray-300'
                    }`}>
                      {step.label}
                    </span>
                  </div>
                  {i < arr.length - 1 && (
                    <div className={`flex-1 h-px mx-2 transition-colors ${isDone ? 'bg-[#5CDB95]' : 'bg-gray-200'}`} />
                  )}
                </React.Fragment>
              );
            })}
          </div>
        </div>
      </div>

      <TermsAndConditionsModal
        isOpen={showTermsModal}
        onClose={() => setShowTermsModal(false)}
      />

      <ConsentFormModal
        isOpen={showConsentModal}
        patientFullName={`${formData.first_name} ${formData.last_name}`.trim()}
        patientEmail={formData.email}
        onClose={() => setShowConsentModal(false)}
        onSigned={(signature, legalText) => {
          setSignatureData(signature);
          setConsentText(legalText);
          setAcceptedConsent(true);
        }}
      />

      {portal?.has_clinic_consent_form && clinicConsentForm && (
        <ClinicConsentFormViewer
          isOpen={showClinicConsentModal}
          clinicName={portal?.clinic_name || ''}
          clinicLogo={portal?.clinic_logo || undefined}
          title={clinicConsentForm.title}
          headerContent={clinicConsentForm.header_content}
          bodyContent={clinicConsentForm.body_content}
          contentType={clinicConsentForm.content_type}
          loadPdf={() => fetchClinicConsentFile(token ?? '')}
          pdfName={clinicConsentForm.file_name}
          patientFullName={`${formData.first_name} ${formData.last_name}`.trim()}
          patientEmail={formData.email}
          onClose={() => setShowClinicConsentModal(false)}
          onSigned={(signature) => {
            setClinicConsentSignature(signature);
          }}
        />
      )}
    </div>
  );
};