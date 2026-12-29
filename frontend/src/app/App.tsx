import { Suspense, useEffect, useRef, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { useAuthStore } from '@/store/auth.store';
// Removed SidebarProvider
import { ProtectedRoute, PublicRoute, ClinicMemberRoute, ClinicSetupRoute, ChangePasswordRoute, ResetPasswordRoute, OnboardingPasswordRoute } from './router';
import { LogoutConfirmModal } from '@/components/modals/LogoutConfirmModal';
import { lazyWithRecovery } from './chunkLoadRecovery';
import { RouteChunkBoundary } from './RouteChunkBoundary';

import { useLogoutConfirm } from '@/hooks/useLogoutConfirm';
import { useInactivityLogout } from '@/hooks/useInactivityLogout';

//vercel web analytics
import { Analytics } from "@vercel/analytics/react";

// Route pages load on demand (A2-1, 2026-12-07); only the landing page is in the main bundle.
// lazyWithRecovery reloads once if a chunk is missing after a deploy (A2-2).

// Public Pages
import { LandingPage }            from '@/features/landing/LandingPage';
const UserManualPage = lazyWithRecovery(() => import('@/features/landing/UserManualPage').then((m) => ({ default: m.UserManualPage })));
const DemoPage = lazyWithRecovery(() => import('@/features/landing/DemoPage').then((m) => ({ default: m.DemoPage })));
const Login = lazyWithRecovery(() => import('@/features/auth/Login').then((m) => ({ default: m.Login })));
const AdminRegister = lazyWithRecovery(() => import('@/features/auth/AdminRegister').then((m) => ({ default: m.AdminRegister })));
const RegisterSuccess = lazyWithRecovery(() => import('@/features/auth/RegisterSuccess').then((m) => ({ default: m.RegisterSuccess })));
const SetOnboardingPasswordPage = lazyWithRecovery(() => import('@/features/auth/SetOnboardingPasswordPage').then((m) => ({ default: m.SetOnboardingPasswordPage })));
const ForgotPassword = lazyWithRecovery(() => import('@/features/auth/ForgotPassword').then((m) => ({ default: m.ForgotPassword })));
const ForgotPasswordOTP = lazyWithRecovery(() => import('@/features/auth/ForgotPasswordOTP').then((m) => ({ default: m.ForgotPasswordOTP })));
const ResetPasswordPage = lazyWithRecovery(() => import('@/features/auth/ResetPasswordPage').then((m) => ({ default: m.ResetPasswordPage })));
const ChangePasswordPage = lazyWithRecovery(() => import('@/features/auth/ChangePasswordPage').then((m) => ({ default: m.ChangePasswordPage })));
const PortalHome = lazyWithRecovery(() => import('@/features/patient-portal/pages/PortalHome').then((m) => ({ default: m.PortalHome })));
const BookAppointmentSuccess = lazyWithRecovery(() => import('@/features/patient-portal/pages/BookAppointmentSuccess').then((m) => ({ default: m.BookAppointmentSuccess })));
const ClientFormPublicPage = lazyWithRecovery(() => import('@/features/patients/pages/ClientFormPublicPage').then((m) => ({ default: m.ClientFormPublicPage })));
const RebookPage = lazyWithRecovery(() => import('@/features/appointments/RebookPage').then((m) => ({ default: m.RebookPage })));
const AppointmentConfirmPage = lazyWithRecovery(() => import('@/features/appointments/AppointmentConfirmPage').then((m) => ({ default: m.AppointmentConfirmPage })));
const AppointmentCancelPage = lazyWithRecovery(() => import('@/features/appointments/AppointmentCancelPage').then((m) => ({ default: m.AppointmentCancelPage })));


// Footer Pages - Product
const Features = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Product/Features').then((m) => ({ default: m.Features })));
const Pricing = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Product/Pricing').then((m) => ({ default: m.Pricing })));
const Roadmap = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Product/Roadmap').then((m) => ({ default: m.Roadmap })));
const Security = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Product/Security').then((m) => ({ default: m.Security })));

// Footer Pages - Company
const About = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Company/About').then((m) => ({ default: m.About })));
const Blog = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Company/Blog').then((m) => ({ default: m.Blog })));
const Contact = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Company/Contact').then((m) => ({ default: m.Contact })));

// Footer Pages - Legal
const PrivacyPolicy = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Legal/PrivacyPolicy').then((m) => ({ default: m.PrivacyPolicy })));
const TermsOfServices = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Legal/TermsOfServices').then((m) => ({ default: m.TermsOfServices })));
const OWASPCompliance = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Legal/OWASPCompliance').then((m) => ({ default: m.OWASPCompliance })));
const CookiePolicy = lazyWithRecovery(() => import('@/features/landing/components/footer-pages/Legal/CookiePolicy').then((m) => ({ default: m.CookiePolicy })));

// Protected Pages
const Dashboard = lazyWithRecovery(() => import('@/features/dashboard/Dashboard').then((m) => ({ default: m.Dashboard })));
const Diary = lazyWithRecovery(() => import('@/features/appointments/Diary').then((m) => ({ default: m.Diary })));
const Clients = lazyWithRecovery(() => import('@/features/patients/Clients').then((m) => ({ default: m.Clients })));
const Contacts = lazyWithRecovery(() => import('@/features/contacts/Contacts').then((m) => ({ default: m.Contacts })));
const Reports = lazyWithRecovery(() => import('@/features/reports/Reports').then((m) => ({ default: m.Reports })));
const Manage = lazyWithRecovery(() => import('@/features/manage/Manage').then((m) => ({ default: m.Manage })));
const Setup = lazyWithRecovery(() => import('@/features/setup/Setup').then((m) => ({ default: m.Setup })));
const Profile = lazyWithRecovery(() => import('@/features/profile/Profile').then((m) => ({ default: m.Profile })));
const PatientProfileLayout = lazyWithRecovery(() => import('@/features/patients/PatientProfileLayout'));
const PatientProfilePage = lazyWithRecovery(() => import('@/features/patients/PatientProfilePage'));
const PatientAppointmentsPage = lazyWithRecovery(() => import('@/features/patients/PatientAppointmentsPage').then((m) => ({ default: m.PatientAppointmentsPage })));
const PatientInvoicesPage = lazyWithRecovery(() => import('@/features/patients/pages/PatientInvoicesPage'));
const PatientPrivatePackagesPage = lazyWithRecovery(() => import('@/features/patients/pages/PatientPrivatePackagesPage'));
const PatientCasesPage = lazyWithRecovery(() => import('@/features/patients/PatientCasesPage'));
const ClinicalDocumentationWorkspace = lazyWithRecovery(() => import('@/features/clinical-documentation/ClinicalDocumentationWorkspace'));
const OutcomeQuestionnairePage = lazyWithRecovery(() => import('@/features/outcomes/OutcomeQuestionnairePage'));
const MeasureBuilderPage = lazyWithRecovery(() => import('@/features/outcomes/builder/MeasureBuilderPage'));
const PatientDocumentsPage = lazyWithRecovery(() => import('@/features/patients/PatientDocumentsPage').then((m) => ({ default: m.PatientDocumentsPage })));
const PatientCommunicationHistoryPage = lazyWithRecovery(() => import('@/features/patients/PatientCommunicationHistoryPage').then((m) => ({ default: m.PatientCommunicationHistoryPage })));
const AppointmentCaseResolution = lazyWithRecovery(() => import('@/features/appointments/components/AppointmentCaseResolution').then((m) => ({ default: m.AppointmentCaseResolution })));
const ClientSettings = lazyWithRecovery(() => import('@/features/patients/ClientSettings'));
const ClinicalNoteRedirect = lazyWithRecovery(() => import('@/features/clinical-documentation/components/ClinicalNoteRedirect').then((m) => ({ default: m.ClinicalNoteRedirect })));
const PatientProfile = lazyWithRecovery(() => import('@/features/patients/PatientProfile').then((m) => ({ default: m.PatientProfile })));
const NoteEditor = lazyWithRecovery(() => import('@/features/clinical-template/pages/NoteEditor').then((m) => ({ default: m.NoteEditor })));
const GenerateNewInvoice = lazyWithRecovery(() => import('@/features/billing/generateNewInvoice').then((m) => ({ default: m.GenerateNewInvoice })));
import { FloatingNotificationsContainer } from '@/features/notifications/components/FloatingNotificationsContainer';
import { FeatureAccessGuard } from '@/components/auth/FeatureAccessGuard';
// ── NEW: Clinic Setup ─────────────────────────────────────────────────────────
const ClinicSetupPage = lazyWithRecovery(() => import('@/features/clinic-setup/ClinicSetupPage').then((m) => ({ default: m.ClinicSetupPage })));

// ── NEW: Subscription ─────────────────────────────────────────────────────────
import { SubscriptionEndedModal } from '@/features/setup/components/modals/SubscriptionEndedModal';
const SubscriptionInvoicePage = lazyWithRecovery(() => import('@/features/setup/pages/account/SubscriptionInvoicePage').then((m) => ({ default: m.SubscriptionInvoicePage })));

// ─── Routes where internal components should NOT appear ────────────────────────────
const PUBLIC_PATHS = ['/login', '/register', '/portal', '/clinic-setup', '/book', '/client-form', '/public', '/user-manual', '/demo'];

const FloatingNotificationsGuard = () => {
  const location = useLocation();
  const isPublicPage = PUBLIC_PATHS.some(p => location.pathname.startsWith(p));
  if (isPublicPage) return null;
  return <FloatingNotificationsContainer />;
};

const GlobalLogoutModal = () => {
  const { isOpen, close } = useLogoutConfirm();
  const { logout }        = useAuthStore();
  const [showSuccess, setShowSuccess] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleConfirm = () => {
    close();
    logout();
    setShowSuccess(true);
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setShowSuccess(false), 4000);
  };

  useEffect(() => () => { if (timerRef.current) clearTimeout(timerRef.current); }, []);

  return (
    <>
      <LogoutConfirmModal isOpen={isOpen} onConfirm={handleConfirm} onCancel={close} />

      {/* ── Logout success notification ── */}
      <div
        className={`fixed top-5 right-5 z-99999 transition-all duration-500 ${
          showSuccess ? 'opacity-100 translate-y-0' : 'opacity-0 -translate-y-3 pointer-events-none'
        }`}
      >
        <div className="flex items-start gap-3 bg-white rounded-2xl shadow-2xl border border-gray-100 px-5 py-4 min-w-70 max-w-sm">
          {/* Indicator lights */}
          <div className="flex flex-col items-center gap-1.5 pt-0.5">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-pulse" />
            <span className="w-2 h-2 rounded-full bg-emerald-300" />
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-100" />
          </div>

          {/* Message */}
          <div className="flex-1 min-w-0">
            <p className="text-sm font-semibold text-gray-900 leading-snug">Logged out successfully</p>
            <p className="text-xs text-gray-500 mt-0.5">You have been securely signed out of Malasakit.</p>
          </div>

          {/* Close */}
          <button
            onClick={() => setShowSuccess(false)}
            className="p-1 rounded-lg text-gray-400 hover:text-gray-600 hover:bg-gray-100 transition-colors shrink-0"
            aria-label="Dismiss"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Auto-dismiss progress bar */}
        <div className="absolute bottom-0 left-0 right-0 h-0.5 rounded-full overflow-hidden">
          <div
            className={`h-full bg-emerald-400 origin-left ${
              showSuccess ? 'animate-[shrink_4s_linear_forwards]' : ''
            }`}
            style={showSuccess ? { animation: 'shrink 4s linear forwards' } : {}}
          />
        </div>
      </div>
    </>
  );
};

/** Inactivity guard — renders the session-expiry warning modal when the user
 *  has been idle for nearly 2 hours, and logs them out on timeout. */
const SessionGuard = () => {
  useInactivityLogout();
  return null;
};

const Unauthorized = () => (
  <div className="min-h-screen flex items-center justify-center">
    <div className="text-center">
      <h1 className="text-4xl font-bold text-red-600">403</h1>
      <p className="text-gray-600 mt-2">You don't have permission to access this page</p>
    </div>
  </div>
);

const LoadingScreen = () => (
  <div className="min-h-screen flex items-center justify-center bg-linear-to-br from-sky-50 to-blue-50">
    <div className="text-center">
      <div className="animate-spin rounded-full h-16 w-16 border-b-4 border-sky-600 mx-auto mb-4"></div>
      <p className="text-gray-600 text-lg font-medium">Loading...</p>
    </div>
  </div>
);

function App() {
  const { verifyAuth }       = useAuthStore();
  const [isInitializing, setIsInitializing] = useState(true);

  useEffect(() => {
    const initAuth = async () => {
      await verifyAuth();
      setIsInitializing(false);
    };
    initAuth();
  }, [verifyAuth]);

  if (isInitializing) return <LoadingScreen />;

  return (
    <>
      <BrowserRouter>
        <Toaster
          position="top-right"
          toastOptions={{
            duration: 4000,
            style: {
              background: '#fff', color: '#363636',
              padding: '16px', borderRadius: '12px',
              boxShadow: '0 10px 15px -3px rgba(0,0,0,0.1)',
            },
            success: { iconTheme: { primary: '#10b981', secondary: '#fff' } },
            error:   { iconTheme: { primary: '#ef4444', secondary: '#fff' } },
          }}
        />

        <RouteChunkBoundary>
        <Suspense fallback={<LoadingScreen />}>
        <Routes>
          {/* ── Public ─────────────────────────────────────────────── */}
          <Route path="/"                 element={<PublicRoute><LandingPage /></PublicRoute>} />
          <Route path="/user-manual"      element={<PublicRoute><UserManualPage /></PublicRoute>} />
          <Route path="/demo"             element={<PublicRoute><DemoPage /></PublicRoute>} />
          <Route path="/login"            element={<PublicRoute><Login /></PublicRoute>} />
          <Route path="/register"         element={<PublicRoute><AdminRegister /></PublicRoute>} />
          <Route path="/register/success" element={<PublicRoute><RegisterSuccess /></PublicRoute>} />
          <Route
            path="/register/set-password"
            element={
              <OnboardingPasswordRoute>
                <SetOnboardingPasswordPage />
              </OnboardingPasswordRoute>
            }
          />
          <Route path="/forgot-password" element={<PublicRoute><ForgotPassword /></PublicRoute>} />
          <Route path="/forgot-password/otp" element={<PublicRoute><ForgotPasswordOTP /></PublicRoute>} />
          <Route
            path="/reset-password"
            element={
              <ResetPasswordRoute>
                <ResetPasswordPage />
              </ResetPasswordRoute>
            }
          />

          {/* ── Mandatory first-login password change ───────────────── */}
          <Route
            path="/change-password"
            element={
              <ChangePasswordRoute>
                <ChangePasswordPage />
              </ChangePasswordRoute>
            }
          />

          {/* ── Footer Pages - Product ──────────────────────────────── */}
          <Route path="/features"  element={<PublicRoute><Features /></PublicRoute>} />
          <Route path="/pricing"   element={<PublicRoute><Pricing /></PublicRoute>} />
          <Route path="/roadmap"   element={<PublicRoute><Roadmap /></PublicRoute>} />
          <Route path="/security"  element={<PublicRoute><Security /></PublicRoute>} />

          {/* ── Footer Pages - Company ──────────────────────────────── */}
          <Route path="/about"     element={<PublicRoute><About /></PublicRoute>} />
          <Route path="/blog"      element={<PublicRoute><Blog /></PublicRoute>} />
          <Route path="/contact"   element={<PublicRoute><Contact /></PublicRoute>} />

          {/* ── Footer Pages - Legal ────────────────────────────────── */}
          <Route path="/privacy-policy"    element={<PublicRoute><PrivacyPolicy /></PublicRoute>} />
          <Route path="/terms-of-service"  element={<PublicRoute><TermsOfServices /></PublicRoute>} />
          <Route path="/owasp-compliance"  element={<PublicRoute><OWASPCompliance /></PublicRoute>} />
          <Route path="/cookie-policy"     element={<PublicRoute><CookiePolicy /></PublicRoute>} />

          {/* ── Patient Portal ──────────────────────────────────────── */}
          <Route path="/book/:token"         element={<PortalHome />} />
          <Route path="/book/:token/success" element={<BookAppointmentSuccess />} />
          <Route path="/book"                element={<PortalHome />} />
          
          {/* Legacy Fallbacks */}
          <Route path="/portal/:token"         element={<PortalHome />} />
          <Route path="/portal/:token/success" element={<BookAppointmentSuccess />} />
          {/* ── Public Client Form ──────────────────────────────────── */}
          <Route path="/client-form/:token" element={<ClientFormPublicPage />} />
          {/* ── Rebooking (DNA follow-up secure link) ───────────────── */}
          <Route path="/rebook/:token" element={<RebookPage />} />
          {/* ── Email appointment confirmation ───────────────────────── */}
          <Route path="/confirm/:token" element={<AppointmentConfirmPage />} />
          <Route path="/cancel/:token" element={<AppointmentCancelPage />} />
          {/* ── Clinic Setup (first-login admin only) ───────────────── */}
          <Route
            path="/clinic-setup"
            element={
              <ClinicSetupRoute>
                <ClinicSetupPage />
              </ClinicSetupRoute>
            }
          />

          {/* ── Misc ────────────────────────────────────────────────── */}
          <Route path="/unauthorized" element={<Unauthorized />} />

          {/* ── Protected ───────────────────────────────────────────── */}
          <Route path="/dashboard" element={<ProtectedRoute><FeatureAccessGuard feature="dashboard" featureLabel="Dashboard"><Dashboard /></FeatureAccessGuard></ProtectedRoute>} />
          <Route path="/diary"     element={<ProtectedRoute><FeatureAccessGuard feature="diary" featureLabel="Diary"><Diary /></FeatureAccessGuard></ProtectedRoute>} />
          <Route path="/clients"   element={<ProtectedRoute><FeatureAccessGuard feature="patients" featureLabel="Clients"><Clients /></FeatureAccessGuard></ProtectedRoute>} />
          <Route path="/contacts"  element={<ProtectedRoute><FeatureAccessGuard feature="contacts" featureLabel="Contacts"><Contacts /></FeatureAccessGuard></ProtectedRoute>} />
          <Route path="/reports"   element={<ProtectedRoute><Reports /></ProtectedRoute>} />
          <Route path="/profile"   element={<ProtectedRoute><Profile /></ProtectedRoute>} />

          {['/outcome-measures/builder', '/outcome-measures/builder/:code'].map((path) => (
            <Route
              key={path}
              path={path}
              element={<ProtectedRoute><FeatureAccessGuard feature="outcome_measures" featureLabel="Outcome Measures" required="edit"><MeasureBuilderPage /></FeatureAccessGuard></ProtectedRoute>}
            />
          ))}

          <Route
            path="/patients/:patientId/cases/:caseId/outcome-measures/:definitionId"
            element={<ProtectedRoute><FeatureAccessGuard feature="outcome_measures" featureLabel="Outcome Measures" required="edit"><OutcomeQuestionnairePage /></FeatureAccessGuard></ProtectedRoute>}
          />

          <Route
            path="/patients/:patientId"
            element={<ProtectedRoute><FeatureAccessGuard feature="patients" featureLabel="Clients"><PatientProfileLayout /></FeatureAccessGuard></ProtectedRoute>}
          >
            <Route index element={<Navigate to="profile" replace />} />
            <Route path="profile" element={<PatientProfilePage />} />
            <Route path="appointments" element={<PatientAppointmentsPage />} />
            <Route path="cases" element={<PatientCasesPage />} />
            <Route path="clinical/*" element={<ClinicalNoteRedirect />} />
            <Route path="cases/:caseId/clinical-documentation/*" element={<ClinicalDocumentationWorkspace />} />
            <Route path="cases/:caseId" element={<Navigate to="clinical-documentation" replace />} />
            <Route path="invoices" element={<PatientInvoicesPage />} />
            <Route path="private-packages" element={<PatientPrivatePackagesPage />} />
            <Route path="notes" element={<Navigate to="../clinical/notes" replace />} />
            <Route path="documents" element={<PatientDocumentsPage />} />
            <Route path="communications" element={<PatientCommunicationHistoryPage />} />
            <Route path="settings"  element={<ClientSettings />} />
          </Route>

          <Route path="/clients/:id"         element={<ProtectedRoute><PatientProfile /></ProtectedRoute>} />

          <Route path="/clinical-notes"         element={<ProtectedRoute><NoteEditor /></ProtectedRoute>} />
          <Route path="/clinical-notes/:noteId" element={<ProtectedRoute><NoteEditor /></ProtectedRoute>} />

          <Route path="/appointments/:appointmentId/case-resolution" element={<ProtectedRoute><AppointmentCaseResolution /></ProtectedRoute>} />

          <Route path="/billing/generate-invoice/:appointmentId" element={<ProtectedRoute><GenerateNewInvoice /></ProtectedRoute>} />

          <Route path="/manage" element={<ClinicMemberRoute><Manage /></ClinicMemberRoute>} />
          <Route path="/setup"  element={<ClinicMemberRoute><Setup /></ClinicMemberRoute>} />

          <Route path="/setup/subscription/invoice" element={<ClinicMemberRoute><SubscriptionInvoicePage /></ClinicMemberRoute>} />

          {/* ── 404 ─────────────────────────────────────────────────── */}
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
        </RouteChunkBoundary>

        <FloatingNotificationsGuard />
        <GlobalLogoutModal />
        <SubscriptionEndedModal />
        <SessionGuard />
        <Analytics />
      </BrowserRouter>
    </>
  );
}

export default App;