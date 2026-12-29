import { useQueryClient } from '@tanstack/react-query';
import React, { useState, useEffect, useMemo } from 'react';
import {
  X, Calendar, Clock, Timer, User, FileText, FolderKanban,
  AlertCircle, UserPlus, Stethoscope, Building2, Lock, Layers,
} from 'lucide-react';
import { format } from 'date-fns';
import { getPatients, createPatient, searchBookingPatients } from '@/features/patients/patient.api';
import { getPatientCases, createPatientCase } from '@/features/patients/patientCases.api';
import type { PatientCase } from '@/types/patient';
import { PatientModal } from '@/features/patients/components/PatientModal';
import { createAppointment } from '../appointment.api';
import { usePractitioners } from '@/features/clinics/hooks/usePractitioners';
import type { DutyDay, ShiftBlock } from '@/features/clinics/clinic.api';
import { useAppointmentServices } from '../hooks/useAppointmentServices';
import { servicePickerState } from '../servicePicker';
import { ServicePickerNotice } from './ServicePickerNotice';
import type { ClinicService } from '@/features/manage/services/clinic-services.api';
import { disciplineLabel as readableDiscipline } from '@/features/setup/disciplines.helpers';
import { useDisciplineOptions } from '@/features/setup/hooks/useDisciplineOptions';
import { useClinicBranches } from '@/features/clinics/hooks/useClinicBranches';   // ← ADD
import { useAuthStore } from '@/store/auth.store';
import type { Patient, CreateAppointmentData, CreatePatientData, Appointment } from '@/types';
import toast from 'react-hot-toast';

interface AppointmentModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreated?: (appointment: Appointment) => void;
  selectedSlot: {
    date: Date;
    time: string;
    hour: number;
    minutes: number;
    duration: number;
  } | null;
  selectedClinicBranchId?: number | null;
  /** Branch opened through "Other Branches' Diary" (edit): load its patients and open cases with the booking lookup. */
  bookingLookupBranchId?: number | null;
  /** Pre-select the practitioner from the active calendar filter. The user can still change it. */
  defaultPractitionerId?: number | null;
  /** Pre-select the patient from SelectOptionModal search. */
  defaultPatientId?: number | null;
}

interface FormData {
  patient: number | '';
  patient_case: number | '';
  practitioner: number | '';
  service: number | '';
}

const NO_SERVICES: ClinicService[] = [];

export const AppointmentModal: React.FC<AppointmentModalProps> = ({
  isOpen,
  onClose,
  onCreated,
  selectedSlot,
  selectedClinicBranchId,
  defaultPractitionerId,
  defaultPatientId, bookingLookupBranchId = null,
}) => {
  const { user } = useAuthStore();

  const [patients, setPatients] = useState<Patient[]>([]);
  // Open cases returned with the booking lookup (the case API is limited to the user's own branches).
  const [lookupCases, setLookupCases] = useState<Record<number, PatientCase[]>>({});
  const [loadingPatients, setLoadingPatients] = useState(true);
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const queryClient = useQueryClient();
  const [showPatientModal, setShowPatientModal] = useState(false);
  const [chiefComplaint, setChiefComplaint] = useState('');
  const [notes, setNotes] = useState('');
  const [patientNotes, setPatientNotes] = useState('');
  const [patientCases, setPatientCases] = useState<PatientCase[]>([]);
  const [loadingCases, setLoadingCases] = useState(false);
  const [isCreatingInlineCase, setIsCreatingInlineCase] = useState(false);
  const [inlineCaseData, setInlineCaseData] = useState({
    title: '',
    status: 'OPEN' as any,
    payer: '' as any,
    referredBy: '',
    referralInfo: '',
  });

  const [formData, setFormData] = useState<FormData>({
    patient: '',
    patient_case: '',
    practitioner: '',
    service: '',
  });

  // Filter practitioners by selected branch
  const { practitioners, loading: loadingPractitioners } = usePractitioners({
    clinicBranchId: selectedClinicBranchId ?? null,   // ← ADD: filter by branch
  });

  // Only PRACTITIONER-role users are bookable in appointment forms.
  const bookablePractitioners = useMemo(
    () => practitioners.filter(p =>
      (p.roles ?? []).includes('PRACTITIONER') || p.role === 'PRACTITIONER'
    ),
    [practitioners],
  );
  // Derive discipline from the selected practitioner (handles locked practitioner case)
  const selectedPractitionerObj = useMemo(
    () => practitioners.find(p => p.id == formData.practitioner) ?? null,
    [practitioners, formData.practitioner],
  );

  // Compute effective discipline for service filtering.
  // Priority: locked practitioner's discipline > selected practitioner's discipline.
  // This ensures discipline filtering works even while practitioners are still loading.
  const effectiveDiscipline = useMemo(() => {
    if (defaultPractitionerId) {
      // Use loose equality to handle string/number ID mismatch from API
      const lockedPrac = practitioners.find(p => p.id == defaultPractitionerId);
      if (lockedPrac?.discipline) return lockedPrac.discipline;
    }
    return selectedPractitionerObj?.discipline ?? null;
  }, [defaultPractitionerId, practitioners, selectedPractitionerObj]);

  // Load all services, then filter locally by discipline (same pattern as Patient Portal)
  const {
    services: allServices, loading: loadingServices, refreshing: refreshingServices,
    error: servicesError, refetch: refetchServices,
  } = useAppointmentServices();
  const { knownOptions: knownDisciplines } = useDisciplineOptions();

  // What the Service part shows: the matching services, or why there are none (see servicePicker.ts).
  const servicePicker = useMemo(() => servicePickerState({
    services: allServices,
    discipline: effectiveDiscipline,
    loading: loadingServices,
    refreshing: refreshingServices,
    failed: servicesError !== null,
  }), [allServices, effectiveDiscipline, loadingServices, refreshingServices, servicesError]);
  const filteredServices = servicePicker.kind === 'ready' ? servicePicker.services : NO_SERVICES;

  const selectedService = filteredServices.find(s => s.id === Number(formData.service));
  const effectiveDuration = selectedService?.duration_minutes ?? selectedSlot?.duration ?? 60;

  // Resolve branch name for display
  const { branches } = useClinicBranches();
  const selectedBranchName = branches.find(b => b.id === selectedClinicBranchId)?.name ?? null;

  // Locked practitioner (auto-assigned from calendar filter)
  const isPractitionerLocked = useMemo(() => {
    if (!defaultPractitionerId) return false;
    if (loadingPractitioners) return false;
    return practitioners.some(p => p.id == defaultPractitionerId);
  }, [defaultPractitionerId, practitioners, loadingPractitioners]);

  const lockedPractitioner = useMemo(
    () => (isPractitionerLocked ? practitioners.find(p => p.id == defaultPractitionerId) ?? null : null),
    [isPractitionerLocked, practitioners, defaultPractitionerId],
  );

  const selectedPatientObj = useMemo(
    () => patients.find(p => p.id == formData.patient) ?? null,
    [patients, formData.patient]
  );

  useEffect(() => {
    if (isOpen) {
      loadPatients();
      // This window stays mounted in the Diary while closed, so read the services again on every opening: a service
      // added since (in Manage, another tab or by a colleague) is offered without reloading the page.
      void refetchServices();
      setFormData({
        patient: defaultPatientId ?? '',
        patient_case: '',
        practitioner: defaultPractitionerId ?? '',
        service: '',
      });
      setIsCreatingInlineCase(false);
      setInlineCaseData({
        title: '',
        status: 'OPEN',
        payer: '',
        referredBy: '',
        referralInfo: '',
      });
      setChiefComplaint('');
      setNotes('');
      setPatientNotes('');
      setErrors({});
    }
  }, [isOpen]); // eslint-disable-line react-hooks/exhaustive-deps

  // If defaultPatientId changes after patients are loaded, update formData
  useEffect(() => {
    if (defaultPatientId && patients.length > 0) {
      setFormData(prev => ({ ...prev, patient: defaultPatientId }));
    }
  }, [defaultPatientId, patients]);

  const loadPatients = async () => {
    setLoadingPatients(true);
    try {
      if (bookingLookupBranchId) {
        const found = await searchBookingPatients(bookingLookupBranchId, defaultPatientId ? { patient: Number(defaultPatientId) } : {});
        setLookupCases(Object.fromEntries(
          found.map((p) => [p.id, p.cases.map((c) => ({ id: c.id, title: c.title, status: 'OPEN' }) as unknown as PatientCase)]),
        ));
        setPatients(found as unknown as Patient[]);
      } else {
        const response = await getPatients({ is_active: true, page_size: 1000 });
        setPatients(response.results || []);
      }
    } catch {
      toast.error('Failed to load patients');
    } finally {
      setLoadingPatients(false);
    }
  };

  useEffect(() => {
    const fetchCases = async () => {
      if (!formData.patient) {
        setPatientCases([]);
        setFormData(prev => ({ ...prev, patient_case: '' }));
        return;
      }
      setLoadingCases(true);
      try {
        const cases: PatientCase[] = bookingLookupBranchId
          ? (lookupCases[Number(formData.patient)] ?? [])
          : await getPatientCases(Number(formData.patient));
        const activeCases = cases.filter(c => c.status !== 'DISCHARGED');
        setPatientCases(activeCases);
        setFormData(prev => ({ ...prev, patient_case: '' }));
      } catch (err) {
        toast.error('Failed to load patient cases');
      } finally {
        setLoadingCases(false);
      }
    };
    fetchCases();
  }, [formData.patient, bookingLookupBranchId, lookupCases]);

  const handleSelectChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const { name, value } = e.target;
    const parsedValue = value === '' ? '' : Number(value);

    if (name === 'practitioner' && formData.service) {
      const newPracId = parsedValue === '' ? null : parsedValue;
      const newPractitioner = practitioners.find(p => p.id == newPracId);
      const currentService = allServices.find(s => s.id === Number(formData.service));
      if (
        newPractitioner &&
        currentService &&
        newPractitioner.discipline !== undefined &&
        currentService.discipline !== newPractitioner.discipline
      ) {
        setFormData(prev => ({ ...prev, [name as keyof FormData]: parsedValue, service: '' }));
        setErrors(prev => ({ ...prev, service: '' }));
        return;
      }
    }

    setFormData(prev => ({ ...prev, [name as keyof FormData]: parsedValue }));
    if (errors[name]) setErrors(prev => ({ ...prev, [name]: '' }));
  };

  const handleCaseChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    if (e.target.value === '__create__') {
      setIsCreatingInlineCase(true);
      setFormData(prev => ({ ...prev, patient_case: '' }));
      return;
    }
    handleSelectChange(e);
  };


  const validate = (): boolean => {
    const errs: Record<string, string> = {};
    if (!formData.patient) errs.patient = 'Please select a patient.';
    if (isCreatingInlineCase) {
      if (!inlineCaseData.title.trim()) errs.patient_case = 'Please enter a case title.';
    } else {
      if (!formData.patient_case) errs.patient_case = 'Please assign this appointment to a case.';
    }
    if (!formData.service) errs.service = 'Please select a service / appointment type.';

    // Practitioner availability end time check:
    if (selectedSlot && selectedPractitionerObj?.availability) {
      const startH = selectedSlot.hour;
      const startM = selectedSlot.minutes;
      const slotMins = startH * 60 + startM;
      const slotEndMins = slotMins + effectiveDuration;
      const avail = selectedPractitionerObj.availability;
      const dayNames: DutyDay[] = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
      const dayName = dayNames[selectedSlot.date.getDay()];

      if (slotMins < 6 * 60 || slotEndMins > 21 * 60) {
        errs.service = 'Appointment extends outside clinic operating hours (6:00 AM – 9:00 PM).';
      } else if (avail.duty_schedule && avail.duty_schedule[dayName]) {
        const blocks: ShiftBlock[] = avail.duty_schedule[dayName] || [];
        if (blocks.length > 0) {
          const fits = blocks.some((b: ShiftBlock) => {
            const [bsh, bsm] = b.start.split(':').map(Number);
            const [beh, bem] = b.end.split(':').map(Number);
            return slotMins >= bsh * 60 + bsm && slotEndMins <= beh * 60 + bem;
          });
          if (!fits) {
            errs.service = `Appointment duration (${effectiveDuration} min) extends beyond practitioner's available duty hours.`;
          }
        }
      } else if (avail.duty_start_time && avail.duty_end_time) {
        const [dsh, dsm] = avail.duty_start_time.split(':').map(Number);
        const [deh, dem] = avail.duty_end_time.split(':').map(Number);
        if (slotMins < dsh * 60 + dsm || slotEndMins > deh * 60 + dem) {
          errs.service = `Appointment duration (${effectiveDuration} min) extends beyond practitioner's duty end time.`;
        }
      }
    }

    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!validate() || !selectedSlot || !user?.clinic) return;

    setSaving(true);
    try {
      const startH = selectedSlot.hour;
      const startM = selectedSlot.minutes;
      const endMin = startH * 60 + startM + effectiveDuration;
      const endH = Math.floor(endMin / 60);
      const endMm = endMin % 60;

      // ── Derive clinic/branch from selected practitioner first,
      //    then fall back to the active diary branch tab,
      //    then fall back to user's own clinic. ──────────────────────────────
      const selectedPractitionerForSubmit = formData.practitioner
        ? practitioners.find(p => p.id == formData.practitioner)
        : null;

      const clinicId =
        selectedPractitionerForSubmit?.clinic_branch_id   // practitioner's assigned branch
        ?? selectedClinicBranchId                   // active diary tab branch
        ?? user.clinic;                             // user's clinic fallback

      let finalCaseId = Number(formData.patient_case);

      if (isCreatingInlineCase) {
        try {
          const savedCase = await createPatientCase({
            patient: Number(formData.patient),
            title: inlineCaseData.title,
            status: inlineCaseData.status,
            primary_practitioner: formData.practitioner ? Number(formData.practitioner) : undefined,
            payer: inlineCaseData.payer || undefined,
            referred_by: inlineCaseData.referredBy || undefined,
            referral_info: inlineCaseData.referralInfo || undefined,
          });
          setPatientCases(prev => [...prev, savedCase]);
          finalCaseId = savedCase.id;
          queryClient.invalidateQueries({ queryKey: ['patient-cases', Number(formData.patient)] });
        } catch (err: any) {
          toast.error(err.response?.data?.error || 'Failed to create case');
          setSaving(false);
          return;
        }
      }

      const data: CreateAppointmentData = {
        clinic: clinicId,
        patient: Number(formData.patient),
        patient_case: finalCaseId,
        service: Number(formData.service),
        ...(formData.practitioner && { practitioner: Number(formData.practitioner) }),
        appointment_type: 'INITIAL',
        date: format(selectedSlot.date, 'yyyy-MM-dd'),
        start_time: `${String(startH).padStart(2, '0')}:${String(startM).padStart(2, '0')}`,
        end_time: `${String(endH).padStart(2, '0')}:${String(endMm).padStart(2, '0')}`,
        duration_minutes: effectiveDuration,
        chief_complaint: chiefComplaint,
        notes,
        patient_notes: patientNotes,
      };

      const created = await createAppointment(data);
      toast.success('Appointment created successfully!');
      onCreated?.(created);
      handleClose();
    } catch (err: any) {
      const resData = err.response?.data;
      let errorMsg = 'Failed to create appointment';
      if (typeof resData === 'string') {
        errorMsg = resData;
      } else if (resData?.detail) {
        errorMsg = resData.detail;
      } else if (resData?.message) {
        errorMsg = resData.message;
      } else if (resData && typeof resData === 'object') {
        const firstKey = Object.keys(resData)[0];
        const firstVal = resData[firstKey];
        if (Array.isArray(firstVal) && firstVal.length > 0) {
          errorMsg = firstVal[0];
        } else if (typeof firstVal === 'string') {
          errorMsg = firstVal;
        }
      }
      toast.error(errorMsg);
    } finally {
      setSaving(false);
    }
  };

  const handleClose = () => {
    setFormData({ patient: '', patient_case: '', practitioner: '', service: '' });
    setChiefComplaint('');
    setNotes('');
    setPatientNotes('');
    setErrors({});
    onClose();
  };

  const handlePatientSave = async (data: CreatePatientData) => {
    const newPatient = await createPatient(data);
    setPatients(prev => [...prev, newPatient]);
    setFormData(prev => ({ ...prev, patient: newPatient.id }));
  };

  const handleCreatePatient = () => {
    setShowPatientModal(true);
  };

  if (!isOpen || !selectedSlot) return null;

  const fmt12 = (h: number, m: number) => {
    const h12 = h > 12 ? h - 12 : h || 12;
    return `${h12}:${String(m).padStart(2, '0')} ${h >= 12 ? 'PM' : 'AM'}`;
  };
  const endMin = selectedSlot.hour * 60 + selectedSlot.minutes + effectiveDuration;
  const endH = Math.floor(endMin / 60);
  const endMm = endMin % 60;

  const fmtDuration = (min: number) => {
    if (min < 60) return `${min} min`;
    const h = Math.floor(min / 60);
    const m = min % 60;
    return m === 0 ? `${h}h` : `${h}h ${m}m`;
  };

  const inputBase = 'w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-sky-500 focus:border-transparent';
  const inputError = 'border-red-300 bg-red-50';

  return (
    <>
      <div
        className="fixed inset-0 bg-black/50 z-50 backdrop-blur-md transition-opacity duration-300"
        onClick={handleClose}
      />

      <div className="fixed inset-0 z-50 flex items-center justify-center p-4 pointer-events-none">
        <div
          className="bg-white rounded-2xl shadow-2xl w-full max-w-6xl pointer-events-auto max-h-[90vh] overflow-hidden flex flex-col"
          onClick={e => e.stopPropagation()}
        >
          {/* ── Header ── */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-gray-200 flex-shrink-0">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 bg-sky-600 rounded-xl flex items-center justify-center flex-shrink-0">
                <Calendar className="w-5 h-5 text-white" />
              </div>
              <div>
                <h2 className="text-base font-bold text-gray-900">
                  {selectedPatientObj ? `${selectedPatientObj.full_name} >> Creating Appointment` : 'Creating Appointment'}
                </h2>
                <p className="text-xs text-gray-500">
                  {selectedBranchName
                    ? <>Scheduling at <span className="font-semibold text-sky-600">{selectedBranchName}</span></>
                    : 'Schedule a new appointment'
                  }
                </p>
              </div>
            </div>
            <button onClick={handleClose} className="p-2 hover:bg-gray-100 rounded-lg transition-colors" aria-label="Close modal">
              <X className="w-4 h-4 text-gray-500" />
            </button>
          </div>

          {/* ── Body ── */}
          <div className="flex-1 overflow-y-auto">
            <form onSubmit={handleSubmit} className="px-6 py-5 space-y-5">

              {/* Slot summary */}
              <div className="bg-sky-50 border border-sky-100 rounded-xl p-4">
                <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                  <div className="flex items-center gap-2 text-sky-700">
                    <Calendar className="w-4 h-4 flex-shrink-0" />
                    <span className="text-sm font-medium">{format(selectedSlot.date, 'EEEE, MMMM d, yyyy')}</span>
                  </div>
                  <div className="flex items-center gap-2 text-sky-700">
                    <Clock className="w-4 h-4 flex-shrink-0" />
                    <span className="text-sm font-medium">{fmt12(selectedSlot.hour, selectedSlot.minutes)} – {fmt12(endH, endMm)}</span>
                  </div>
                  <div className="flex items-center gap-2 text-sky-700">
                    <Timer className="w-4 h-4 flex-shrink-0" />
                    <span className="text-sm font-medium">{fmtDuration(effectiveDuration)}</span>
                  </div>
                </div>

                {/* Branch indicator */}
                {selectedBranchName && (
                  <div className="mt-3 pt-3 border-t border-sky-100 flex items-center gap-2 text-sky-600">
                    <Building2 className="w-4 h-4 flex-shrink-0" />
                    <span className="text-xs font-semibold">{selectedBranchName}</span>
                  </div>
                )}
              </div>

              {/* ── 2-Column Grid ── */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                {/* ── Left Column ── */}
                <div className="space-y-5">
                  {/* ── Patient ── */}
                  {!defaultPatientId && (
                    <div>
                      <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                        Patient / Client <span className="text-red-500">*</span>
                      </label>
                      {loadingPatients ? (
                        <div className="flex items-center justify-center py-4">
                          <div className="animate-spin rounded-full h-6 w-6 border-2 border-sky-600 border-t-transparent" />
                        </div>
                      ) : patients.length === 0 ? (
                        <div className="bg-amber-50 border border-amber-200 rounded-xl p-4">
                          <div className="flex items-start gap-3">
                            <AlertCircle className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
                            <div>
                              <p className="text-sm font-semibold text-amber-800 mb-1">No patients found</p>
                              <p className="text-xs text-amber-700 mb-3">Create a patient before scheduling an appointment.</p>
                              <button type="button" onClick={handleCreatePatient} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-amber-600 text-white rounded-lg hover:bg-amber-700 transition-colors">
                                <UserPlus className="w-3.5 h-3.5" />
                                Create New Patient
                              </button>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <>
                          <div className="relative">
                            <User className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                            <select name="patient" value={formData.patient} onChange={handleSelectChange} className={`${inputBase} pl-9 ${errors.patient ? inputError : ''}`}>
                              <option value="">Select a patient…</option>
                              {patients.map(p => (
                                <option key={p.id} value={p.id}>{p.full_name} — {p.patient_number}</option>
                              ))}
                            </select>
                          </div>
                          {errors.patient && <p className="mt-1 text-xs text-red-600">{errors.patient}</p>}
                          <button type="button" onClick={handleCreatePatient} className="mt-2 inline-flex items-center gap-1 text-xs text-sky-600 hover:text-sky-700 font-medium">
                            <UserPlus className="w-3.5 h-3.5" />
                            Create new patient
                          </button>
                        </>
                      )}
                    </div>
                  )}

                  {/* ── Case (Required) ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                      Assigned Case <span className="text-red-500">*</span>
                    </label>
                    {!formData.patient ? (
                      <div className="bg-gray-50 border border-gray-200 rounded-lg p-3 text-sm text-gray-500">
                        Please select a patient first to view their cases.
                      </div>
                    ) : loadingCases ? (
                      <div className="flex items-center justify-center py-4">
                        <div className="animate-spin rounded-full h-6 w-6 border-2 border-sky-600 border-t-transparent" />
                      </div>
                    ) : isCreatingInlineCase ? (
                      <div className="bg-sky-100 border border-sky-200 rounded-xl p-4 space-y-4 shadow-sm">
                        <div className="flex items-center justify-between">
                          <h4 className="text-sm font-semibold text-gray-900">Create New Case</h4>
                          <button
                            type="button"
                            onClick={() => {
                              setIsCreatingInlineCase(false);
                              setInlineCaseData({
                                title: '',
                                status: 'OPEN',
                                payer: '',
                                referredBy: '',
                                referralInfo: '',
                              });
                            }}
                            className="text-xs font-medium text-gray-500 hover:text-gray-700"
                          >
                            Cancel
                          </button>
                        </div>
                        <div>
                          <label className="block text-xs font-semibold text-gray-700 mb-1">Case Title <span className="text-red-500">*</span></label>
                          <input type="text" value={inlineCaseData.title} onChange={e => setInlineCaseData({ ...inlineCaseData, title: e.target.value })} className={`${inputBase} ${errors.patient_case ? inputError : ''}`} placeholder="e.g. Low Back Pain" />
                          {errors.patient_case && <p className="mt-1 text-xs text-red-600">{errors.patient_case}</p>}
                        </div>
                        <div className="grid grid-cols-2 gap-3">
                          <div>
                            <label className="block text-xs font-semibold text-gray-700 mb-1">Status</label>
                            <select value={inlineCaseData.status} onChange={e => setInlineCaseData({ ...inlineCaseData, status: e.target.value })} className={inputBase}>
                              <option value="OPEN">Active</option>
                              <option value="DISCHARGED">Discharged</option>
                            </select>
                          </div>
                          <div>
                            <label className="block text-xs font-semibold text-gray-700 mb-1">Payer</label>
                            <select value={inlineCaseData.payer} onChange={e => setInlineCaseData({ ...inlineCaseData, payer: e.target.value })} className={inputBase}>
                              <option value="">Self-Pay</option>
                              <option value="HMO">HMO / Insurance</option>
                              <option value="CORPORATE">Corporate</option>
                            </select>
                          </div>
                        </div>
                        <div className="grid grid-cols-2 gap-3">
                          <div>
                            <label className="block text-xs font-semibold text-gray-700 mb-1">Referred By</label>
                            <input type="text" value={inlineCaseData.referredBy} onChange={e => setInlineCaseData({ ...inlineCaseData, referredBy: e.target.value })} className={inputBase} placeholder="Doctor Name" />
                          </div>
                          <div>
                            <label className="block text-xs font-semibold text-gray-700 mb-1">Referral Info</label>
                            <input type="text" value={inlineCaseData.referralInfo} onChange={e => setInlineCaseData({ ...inlineCaseData, referralInfo: e.target.value })} className={inputBase} placeholder="Hospital/Clinic" />
                          </div>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="relative">
                          <FolderKanban className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                          <select name="patient_case" value={formData.patient_case} onChange={handleCaseChange} className={`${inputBase} pl-9 ${errors.patient_case ? inputError : ''}`}>
                            <option value="">Select a case…</option>
                            {patientCases.map(c => (
                              <option key={c.id} value={c.id}>
                                {c.title} — {c.status}
                              </option>
                            ))}
                            <option value="__create__">+ Create New Case</option>
                          </select>
                        </div>
                        {errors.patient_case && <p className="mt-1 text-xs text-red-600">{errors.patient_case}</p>}
                      </>
                    )}
                  </div>

                  {/* ── Service ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                      Service / Consultation Type <span className="text-red-500">*</span>
                    </label>
                    {servicePicker.kind !== 'ready' ? (
                      <ServicePickerNotice
                        state={servicePicker}
                        practitionerName={(lockedPractitioner?.discipline ? lockedPractitioner : selectedPractitionerObj)?.name ?? null}
                        disciplineName={servicePicker.kind === 'none-for-discipline'
                          ? readableDiscipline(servicePicker.discipline, knownDisciplines)
                          : undefined}
                        canChangePractitioner={!isPractitionerLocked}
                        onRetry={() => { void refetchServices(); }}
                      />
                    ) : (
                      <div className="relative">
                        <Layers className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                        <select
                          name="service"
                          value={formData.service}
                          onChange={handleSelectChange}
                          className={`${inputBase} pl-9 ${errors.service ? inputError : ''}`}
                        >
                          <option value="">— Select a service —</option>
                          {filteredServices.map(s => (
                            <option key={s.id} value={s.id}>
                              {s.name}
                              {s.duration_minutes ? ` (${fmtDuration(s.duration_minutes)})` : ''}
                              {s.price && parseFloat(s.price) > 0 ? ` - ₱${parseFloat(s.price).toLocaleString()}` : ''}
                            </option>
                          ))}
                        </select>
                      </div>
                    )}
                  </div>
                </div>

                {/* ── Right Column ── */}
                <div className="space-y-5">
                  {/* ── Practitioner ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                      Assigned Practitioner
                      {isPractitionerLocked ? (
                        <span className="ml-2 inline-flex items-center gap-1 text-xs font-normal text-sky-600">
                          <Lock className="w-3 h-3" />
                          Auto-assigned from filter
                        </span>
                      ) : (
                        <span className="ml-2 text-xs font-normal text-gray-400">Select to Assign</span>
                      )}
                    </label>
                    {loadingPractitioners ? (
                      <div className="flex items-center justify-center py-4">
                        <div className="animate-spin rounded-full h-6 w-6 border-2 border-sky-600 border-t-transparent" />
                      </div>
                    ) : isPractitionerLocked && lockedPractitioner ? (
                      /* ── Read-only display when auto-filled from calendar filter ── */
                      <div className="relative flex items-center gap-3 px-3 py-2.5 bg-sky-50 border border-sky-200 rounded-lg">
                        <Stethoscope className="w-4 h-4 text-sky-500 shrink-0" />
                        <span className="flex-1 text-sm font-medium text-sky-900">
                          {lockedPractitioner.name}
                          {lockedPractitioner.specialization && (
                            <span className="ml-1 font-normal text-sky-600">— {lockedPractitioner.specialization}</span>
                          )}
                        </span>
                        <Lock className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                      </div>
                    ) : (
                      <div className="relative">
                        <Stethoscope className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                        <select name="practitioner" value={formData.practitioner} onChange={handleSelectChange} className={`${inputBase} pl-9`}>
                          <option value="">Unassigned</option>
                          {bookablePractitioners.map(p => (
                            <option key={p.id} value={p.id}>{p.name}{p.specialization && ` — ${p.specialization}`}</option>
                          ))}
                        </select>
                      </div>
                    )}
                    <p className="mt-1 text-xs text-gray-400">
                      {isPractitionerLocked
                        ? 'Practitioner is set by the active calendar filter.'
                        : bookablePractitioners.length === 0
                          ? selectedClinicBranchId
                            ? 'No practitioners assigned to this branch.'
                            : 'No practitioners available. Contact the Owner to add practitioners.'
                          : 'Select a practitioner or leave unassigned to assign later.'}
                    </p>
                  </div>

                  {/* ── Chief Complaint ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">Chief Complaint</label>
                    <textarea value={chiefComplaint} onChange={e => setChiefComplaint(e.target.value)} rows={2} className={`${inputBase} resize-none`} placeholder="Primary reason for visit…" />
                  </div>

                  {/* ── Internal Notes ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                      Internal Notes <span className="ml-2 text-xs font-normal text-gray-400">(Staff only)</span>
                    </label>
                    <div className="relative">
                      <FileText className="absolute left-3 top-2.5 w-4 h-4 text-gray-400" />
                      <textarea value={notes} onChange={e => setNotes(e.target.value)} rows={2} className={`${inputBase} pl-9 resize-none`} placeholder="Internal notes for staff…" />
                    </div>
                  </div>

                  {/* ── Patient Notes ── */}
                  <div>
                    <label className="block text-sm font-semibold text-gray-700 mb-1.5">
                      Patient Notes <span className="ml-2 text-xs font-normal text-gray-400">(Visible to patient)</span>
                    </label>
                    <textarea value={patientNotes} onChange={e => setPatientNotes(e.target.value)} rows={2} className={`${inputBase} resize-none`} placeholder="Notes for patient…" />
                  </div>
                </div>
              </div>

              {user && (
                <div className="bg-gray-50 border border-gray-200 rounded-xl p-3">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-gray-500">Created by: <span className="font-medium text-gray-700">{user.first_name} {user.last_name}</span></span>
                    <span className="text-gray-400">{format(new Date(), 'MMM d, yyyy h:mm a')}</span>
                  </div>
                </div>
              )}
            </form>
          </div>

          {/* ── Footer ── */}
          <div className="flex items-center justify-end gap-2 px-6 py-4 border-t border-gray-200 bg-gray-50 flex-shrink-0">
            <button type="button" onClick={handleClose} disabled={saving} className="px-4 py-2 text-sm font-medium text-gray-700 bg-white border border-gray-300 rounded-lg hover:bg-gray-50 transition-colors">Cancel</button>
            <button
              type="submit"
              onClick={handleSubmit}
              disabled={saving || filteredServices.length === 0 || patients.length === 0}
              className="inline-flex items-center gap-2 px-4 py-2 text-sm font-medium text-white bg-sky-600 rounded-lg hover:bg-sky-700 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {saving ? (
                <><div className="animate-spin rounded-full h-3.5 w-3.5 border-2 border-white border-t-transparent" />Saving…</>
              ) : (
                <><Calendar className="w-3.5 h-3.5" />Create Appointment</>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* ── Inline Create Patient ── */}
      {showPatientModal && (
        <PatientModal
          isOpen={showPatientModal}
          onClose={() => setShowPatientModal(false)}
          onSave={handlePatientSave}
          mode="create"
        />
      )}


    </>
  );
};