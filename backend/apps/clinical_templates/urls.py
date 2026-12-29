from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import ClinicalTemplateViewSet, ClinicalNoteViewSet, GlobalClinicalNoteAuditViewSet
from .record_editing_views import RecordEditRequestViewSet, RecordEditingSettingsView

router = DefaultRouter()
router.register(r'templates', ClinicalTemplateViewSet, basename='clinical-templates')
router.register(r'notes', ClinicalNoteViewSet, basename='clinical-notes-v2')
router.register(r'global-audit', GlobalClinicalNoteAuditViewSet, basename='global-audit')
router.register(r'edit-requests', RecordEditRequestViewSet, basename='record-edit-requests')

urlpatterns = [
    # Client concern 12: the revision period. A plain view, so it sits before the router's catch-all patterns.
    path('editing-settings/', RecordEditingSettingsView.as_view(), name='record-editing-settings'),
    path('', include(router.urls)),
]
