import React from 'react';
import { PrintPreviewModal } from '@/components/print/PrintPreviewModal';
import { billingApi } from '../billing.api';
import type { Invoice } from '@/types/billing';

interface PrintInvoiceModalProps {
  isOpen: boolean;
  onClose: () => void;
  invoice: Invoice | null;
}

/**
 * Invoice print preview. Same props and callers as before; the preview itself is the shared, sandboxed
 * `PrintPreviewModal` (print remediation, Release 1, 2026-12-05).
 */
export const PrintInvoiceModal: React.FC<PrintInvoiceModalProps> = ({ isOpen, onClose, invoice }) => (
  <PrintPreviewModal
    isOpen={isOpen && !!invoice}
    onClose={onClose}
    documentKey={invoice?.id}
    loadHtml={(signal) => (invoice ? billingApi.printHtml(invoice.id, signal) : Promise.reject(new Error('No invoice')))}
    documentLabel="invoice"
    subtitle={invoice ? `Invoice ${invoice.invoice_number}` : undefined}
    printLabel="Print Invoice"
  />
);
