import React, { useState, useEffect, useMemo } from 'react';
import { useLocation } from 'react-router-dom';
import { ArrowLeft, ClipboardList, Stethoscope, MessageSquare } from 'lucide-react';
import { DashboardLayout } from '@/features/dashboard/components/DashboardLayout';
import { ManageCard } from './components/ManageCard';
import { FeatureAccessGuard } from '@/components/auth/FeatureAccessGuard';
import { usePermissions } from '@/hooks/usePermissions';
import type { FeatureKey } from '@/types/auth';
import type { ManageCategory } from './types/manage.types';

import { AdminMenu1 } from './pages/administration/PrintAppointments';
import { AdminMenu2 } from './pages/administration/BulkInvoicing';
import { ClinicalMenu1 } from './pages/clinical/ClinicalMenu1';
import { ClinicalMenu2 } from './pages/clinical/ClinicalMenu2';
import { ClinicServices } from './pages/clinical/ClinicServices';
import { ClinicDisciplines } from './pages/clinical/ClinicDisciplines';
import { ClinicPackages } from './pages/clinical/ClinicPackages';
import { ClinicProfile } from './pages/clinical/ClinicProfile';
import { EmailReminder } from './pages/communications/EmailReminder';
import { Records } from './pages/communications/Records';
import { ClinicalAuditLogs } from './pages/communications/ClinicalAuditLogs';
import { EditingRequests } from './pages/communications/EditingRequests';

const NoteTemplatesPage = () => <ClinicalMenu2 initialTab="notes" />;
const LetterTemplatesPage = () => <ClinicalMenu2 initialTab="letters" />;

// Maps each card id to its RBAC feature key
// 'none'  → card items locked in grid (restrictedItemIds)
// 'view'  → card is accessible; FeatureAccessGuard makes subpage read-only
// 'edit'  → full interaction
const CARD_FEATURE_KEY: Record<string, FeatureKey> = {
  administration: 'manage_administration',
  clinical:       'manage_clinical',
  communications: 'manage_communications',
};

/**
 * Items whose access follows their own permission instead of their card's (client concern 12). Editing Requests is
 * decided by "Editing approvals": None locks it, View reads it, Edit lets the person approve and reject. The Owner
 * always has Edit.
 */
const ITEM_FEATURE: Record<string, { feature: FeatureKey; label: string }> = {
  'editing-requests': { feature: 'record_edit_approvals', label: 'Editing approvals' },
};

const CARD_FEATURE_LABEL: Record<string, string> = {
  administration: 'Manage – Administration',
  clinical:       'Manage – Clinical',
  communications: 'Manage – Communications',
};

const MANAGE_CATEGORIES: ManageCategory[] = [
  {
    id: 'administration',
    label: 'Administration',
    description: 'Reports, invoicing, and print operations',
    icon: ClipboardList,
    color: 'bg-indigo-500',
    bgColor: 'bg-indigo-50',
    items: [
      { id: 'admin1', label: 'Print Appointments', path: 'admin1', component: AdminMenu1 },
      { id: 'admin2', label: 'Bulk Invoicing',     path: 'admin2', component: AdminMenu2 },
    ],
  },
  {
    id: 'clinical',
    label: 'Clinical',
    description: 'Templates, services, and clinic configuration',
    icon: Stethoscope,
    color: 'bg-teal-500',
    bgColor: 'bg-teal-50',
    items: [
      { id: 'clinical1', label: 'Clinic Link Portal',  path: 'clinical1', component: ClinicalMenu1 },
      { id: 'clinical2', label: 'Note Templates',      path: 'clinical2', component: NoteTemplatesPage },
      { id: 'clinical5', label: 'Letter Templates',    path: 'clinical5', component: LetterTemplatesPage },
      { id: 'clinical3', label: 'Clinic Services',     path: 'clinical3', component: ClinicServices },
      { id: 'clinical7', label: 'Clinic Packages',     path: 'clinical7', component: ClinicPackages },
      { id: 'clinical6', label: 'Disciplines',         path: 'clinical6', component: ClinicDisciplines },
      { id: 'clinical4', label: 'Clinic Profile',      path: 'clinical4', component: ClinicProfile },
    ],
  },
  {
    id: 'communications',
    label: 'Communications',
    description: 'Reminders, records, and notifications',
    icon: MessageSquare,
    color: 'bg-sky-500',
    bgColor: 'bg-sky-50',
    items: [
      { id: 'comm1', label: 'Email Reminder', path: 'comm1', component: EmailReminder },
      { id: 'comm2', label: 'Records',        path: 'comm2', component: Records },
      { id: 'clinical-audit', label: 'Clinical Audit', path: 'clinical-audit', component: ClinicalAuditLogs },
      { id: 'editing-requests', label: 'Editing Requests', path: 'editing-requests', component: EditingRequests },
    ],
  },
];

type StartingPoint = { category: string | null; item: string | null };

/** Where to open: the router state (back from another page) or ?category=&item= (a link, such as a notification's). */
const startingPoint = (location: { state: unknown; search: string }): StartingPoint => {
  const fromState = location.state as { activeCategory?: string; activeItem?: string } | null;
  const params = new URLSearchParams(location.search);
  const category = fromState?.activeCategory ?? params.get('category');
  const item = fromState?.activeItem ?? params.get('item');
  // Only a real category and item pair is honoured; anything else shows the cards.
  const known = MANAGE_CATEGORIES.find((c) => c.id === category)?.items.some((i) => i.id === item);
  return known ? { category, item } : { category: fromState?.activeCategory ?? null, item: fromState?.activeItem ?? null };
};

export const Manage: React.FC = () => {
  const location = useLocation();
  const { accessLevel, isOwner } = usePermissions();

  const [start] = useState<StartingPoint>(() => startingPoint(location));
  const [activeCategory, setActiveCategory] = useState<string | null>(start.category);
  const [activeItem, setActiveItem] = useState<string | null>(start.item);

  // Clear navigation state and the link's query so a page refresh doesn't re-apply them
  useEffect(() => {
    if (location.state) window.history.replaceState({}, '');
    if (location.search) window.history.replaceState({}, '', location.pathname);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Returns item IDs that should be locked (no-access) for the given card.
  // An item with its own permission follows that permission; every other item follows its card.
  const getRestrictedItemIds = (cardId: string): string[] => {
    if (isOwner) return [];
    const featureKey = CARD_FEATURE_KEY[cardId];
    const cardLocked = !!featureKey && accessLevel(featureKey) === 'none';
    return (MANAGE_CATEGORIES.find((c) => c.id === cardId)?.items ?? [])
      .filter((item) => {
        const own = ITEM_FEATURE[item.id];
        return own ? accessLevel(own.feature) === 'none' : cardLocked;
      })
      .map((item) => item.id);
  };

  const handleItemSelect = (categoryId: string, itemId: string) => {
    // Defense-in-depth: block navigation into a restricted card or item
    if (!isOwner && getRestrictedItemIds(categoryId).includes(itemId)) return;
    setActiveCategory(categoryId);
    setActiveItem(itemId);
  };

  const handleBackToCards = () => {
    setActiveCategory(null);
    setActiveItem(null);
  };

  const ActiveComponent = useMemo(() => {
    if (!activeCategory || !activeItem) return null;
    return MANAGE_CATEGORIES
      .find((cat) => cat.id === activeCategory)
      ?.items.find((item) => item.id === activeItem)?.component ?? null;
  }, [activeCategory, activeItem]);

  const activeLabel = useMemo(() => {
    if (!activeCategory || !activeItem) return '';
    return MANAGE_CATEGORIES
      .find((cat) => cat.id === activeCategory)
      ?.items.find((item) => item.id === activeItem)?.label ?? '';
  }, [activeCategory, activeItem]);

  return (
    <DashboardLayout>
      <div className="h-full flex flex-col overflow-hidden bg-linear-to-br from-gray-50 to-gray-100">

        {/* ── Subpage View ── */}
        {ActiveComponent ? (
          <div className="h-full flex flex-col overflow-hidden">
            {/* Back button header */}
            <div className="shrink-0 border-b border-gray-200 bg-white/80 backdrop-blur-sm px-6 py-4">
              <button
                onClick={handleBackToCards}
                className="flex items-center gap-2 text-gray-600 hover:text-gray-900 transition-colors"
              >
                <ArrowLeft className="w-4 h-4" />
                <span className="text-sm font-medium">Back to Manage</span>
              </button>
              {activeLabel && (
                <h2 className="text-base font-semibold text-gray-800 mt-1 ml-6">{activeLabel}</h2>
              )}
            </div>

            {/* Subpage content — FeatureAccessGuard enforces view vs edit access.
                'view' access → pointer-events blocked + toast on first render.
                'edit' access → fully interactive. */}
            <div 
              className={`flex-1 h-full flex flex-col min-h-0 relative ${
                (activeCategory === 'clinical' && activeItem === 'clinical2') ||
                (activeCategory === 'communications' && activeItem === 'comm2')
                  ? 'overflow-hidden' 
                  : 'overflow-y-auto'
              }`}
            >
              <FeatureAccessGuard
                feature={ITEM_FEATURE[activeItem ?? '']?.feature ?? CARD_FEATURE_KEY[activeCategory ?? '']}
                required="edit"
                featureLabel={ITEM_FEATURE[activeItem ?? '']?.label ?? CARD_FEATURE_LABEL[activeCategory ?? '']}
              >
                <ActiveComponent />
              </FeatureAccessGuard>
            </div>
          </div>

        ) : (
          <>
            {/* ── Page Header ── */}
            <div className="shrink-0 border-b border-gray-200 bg-white/80 backdrop-blur-sm px-8 py-6">
              <h1 className="text-2xl font-bold text-gray-900">Manage</h1>
              <p className="text-sm text-gray-500 mt-0.5">
                Manage your clinic's administration, clinical settings, and communications
              </p>
            </div>

            {/* ── Cards Grid — 3 columns ── */}
            <div className="flex-1 overflow-y-auto p-8">
              <div className="max-w-5xl mx-auto">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-6">
                  {MANAGE_CATEGORIES.map((card) => (
                    <ManageCard
                      key={card.id}
                      card={card}
                      onItemSelect={handleItemSelect}
                      restrictedItemIds={getRestrictedItemIds(card.id)}
                    />
                  ))}
                </div>
              </div>
            </div>
          </>
        )}
      </div>
    </DashboardLayout>
  );
};
