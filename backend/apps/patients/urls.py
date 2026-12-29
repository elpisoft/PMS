from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .package_views import PrivatePackageSessionViewSet
from .package_template_views import PackageSettingsView, PackageTemplateViewSet
from .views import (
    PatientViewSet, IntakeFormViewSet, PortalBookingDiaryView,
    ServiceCategoryViewSet, PortalServiceViewSet,
    PortalLinkViewSet, PortalBookingAdminViewSet,
    PublicPortalView, PublicPortalBookView, PublicAvailableSlotsView,
    PublicPortalCheckEmailView,
    PublicPortalConsentCreateView, PublicClinicConsentDocumentCreateView,
    PublicClinicConsentFormView,
    PublicClinicConsentFileView,
    PublicClientFormView, PublicClientFormVerifyView, PublicClientFormSubmitView,
    PatientCaseViewSet,
    PatientMergePreviewView, PatientMergeExecuteView,
    BookingPatientLookupView,
)

router = DefaultRouter()
router.register(r'patients',           PatientViewSet,           basename='patient')
router.register(r'intake-forms',       IntakeFormViewSet,        basename='intake-form')
router.register(r'service-categories', ServiceCategoryViewSet,   basename='service-category')
router.register(r'portal-services',    PortalServiceViewSet,     basename='portal-service')
router.register(r'portal-links',       PortalLinkViewSet,        basename='portal-link')
router.register(r'portal-bookings',    PortalBookingAdminViewSet, basename='portal-booking')
router.register(r'patient-cases',      PatientCaseViewSet,       basename='patient-case')
router.register(r'private-packages',   PrivatePackageSessionViewSet, basename='private-package')
router.register(r'package-templates',  PackageTemplateViewSet, basename='package-template')

urlpatterns = [
    # Must come before the router: 'patients/<pk>/' would otherwise swallow it.
    path('patients/booking-lookup/', BookingPatientLookupView.as_view(), name='patient-booking-lookup'),
    path('package-settings/', PackageSettingsView.as_view(), name='package-settings'),
    path('', include(router.urls)),
    
    # Patient Merge APIs
    path('merge/preview/', PatientMergePreviewView.as_view(), name='patient-merge-preview'),
    path('merge/execute/', PatientMergeExecuteView.as_view(), name='patient-merge-execute'),

    path(
        'public/portal/<str:token_or_slug>/',
        PublicPortalView.as_view(),
        name='public-portal',
    ),
    path(
        'public/portal/<str:token_or_slug>/check-email/',
        PublicPortalCheckEmailView.as_view(),
        name='public-portal-check-email',
    ),
    path(
        'public/portal/<str:token_or_slug>/book/',
        PublicPortalBookView.as_view(),
        name='public-portal-book',
    ),
    path(
        'public/portal/<str:token_or_slug>/consent/',
        PublicPortalConsentCreateView.as_view(),
        name='public-portal-consent',
    ),
    path(
        'public/portal/<str:token_or_slug>/clinic_consent/',
        PublicClinicConsentDocumentCreateView.as_view(),
        name='public-portal-clinic-consent',
    ),
    path(
        'public/portal/<str:token_or_slug>/clinic_consent/form/',
        PublicClinicConsentFormView.as_view(),
        name='public-portal-clinic-consent-form',
    ),
    path(
        'public/portal/<str:token_or_slug>/clinic_consent/file/',
        PublicClinicConsentFileView.as_view(),
        name='public-portal-clinic-consent-file',
    ),
    path(
        'public/portal/<str:token_or_slug>/slots/',
        PublicAvailableSlotsView.as_view(),
        name='public-portal-slots',
    ),
    path('portal-bookings/diary/', PortalBookingDiaryView.as_view(), name='portal-bookings-diary'),

    # ── Public Client Form (token-gated, no auth) ─────────────────────────
    path(
        'public/client-form/<uuid:token>/',
        PublicClientFormView.as_view(),
        name='public-client-form',
    ),
    path(
        'public/client-form/<uuid:token>/verify/',
        PublicClientFormVerifyView.as_view(),
        name='public-client-form-verify',
    ),
    path(
        'public/client-form/<uuid:token>/submit/',
        PublicClientFormSubmitView.as_view(),
        name='public-client-form-submit',
    ),
]