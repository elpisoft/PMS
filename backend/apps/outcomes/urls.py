from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import ClinicLibraryView, CustomMeasureView, EnabledDefinitionsView, OutcomeAssessmentViewSet

router = DefaultRouter()
router.register(r'assessments', OutcomeAssessmentViewSet, basename='outcome-assessments')

urlpatterns = [
    path('definitions/', EnabledDefinitionsView.as_view(), name='outcome-definitions'),
    path('library/', ClinicLibraryView.as_view(), name='outcome-library'),
    path('library/<str:code>/', ClinicLibraryView.as_view(), name='outcome-library-toggle'),
    path('custom/', CustomMeasureView.as_view(), name='outcome-custom'),
    path('custom/<str:code>/', CustomMeasureView.as_view(), name='outcome-custom-detail'),
] + router.urls
