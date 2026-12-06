"""
Invoice printing and PDF download: print URL token remediation, Release 1 (2026-12-05).

Chunk 1: characterisation of authentication, access rules and content for `GET /api/invoices/{id}/print/` and
         `GET /api/invoices/{id}/download-pdf/`. Release 1 keeps the legacy `?token=` for the previous frontend;
         Release 2 removes it and must invert `test_legacy_query_token_still_accepted_in_release_1`.
Chunks 2 and 5: response hardening (no caching, no referrer, a restrictive CSP in the header and in a <meta> tag for
         the app's sandboxed preview), a fixed error message on PDF failure, and the removed duplicate print method.

All fixtures are synthetic.
"""
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.urls import resolve, reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from apps.accounts.models import User, UserBranchAccess
from apps.billing.models import Invoice, InvoiceItem, InvoicePrintSettings
from apps.billing.views import INVOICE_TEMPLATE_DEFAULT_SYSTEM_LOGO, InvoiceViewSet
from apps.clinics.models import Clinic
from apps.common.test_print_security import PrintResponseAssertions, csp_directives
from apps.patients.models import Patient


class InvoicePrintFixtures:
    def make_fixtures(self):
        self.main = Clinic.objects.create(name='Billing Main')
        self.branch_b = Clinic.objects.create(name='Billing Branch B', parent_clinic=self.main, is_main_branch=False)
        self.group_y = Clinic.objects.create(name='Billing Other Group')

        def user(email, role, clinic, branch, access=None):
            u = User.objects.create_user(email=email, password='x', first_name='Test', last_name=role.title(),
                                         clinic=clinic, clinic_branch=branch, role=role)
            if access:
                UserBranchAccess.objects.create(user=u, branch=access, is_active=True)
            return u

        self.owner = user('owner@invoice.test', 'OWNER', self.main, self.main)
        self.manager_b = user('mgr.b@invoice.test', 'BRANCH_MANAGER', self.main, self.branch_b, access=self.branch_b)
        self.prac_b = user('dr.b@invoice.test', 'PRACTITIONER', self.main, self.branch_b, access=self.branch_b)
        self.owner_y = user('owner.y@invoice.test', 'OWNER', self.group_y, self.group_y)

        self.patient = Patient.objects.create(first_name='Ina', last_name='Sample', date_of_birth=date(1990, 1, 1), clinic=self.main)
        self.patient_y = Patient.objects.create(first_name='Yuri', last_name='Sample', date_of_birth=date(1990, 1, 1),
                                                clinic=self.group_y)

        self.invoice_main = self.make_invoice(self.main, self.patient, Decimal('1500.00'))
        self.invoice_b = self.make_invoice(self.branch_b, self.patient, Decimal('800.00'))
        self.invoice_y = self.make_invoice(self.group_y, self.patient_y, Decimal('500.00'))
        self.invoice_deleted = self.make_invoice(self.main, self.patient, Decimal('100.00'))
        self.invoice_deleted.is_deleted = True
        self.invoice_deleted.save()

    @staticmethod
    def make_invoice(clinic, patient, price):
        invoice = Invoice.objects.create(clinic=clinic, patient=patient, invoice_date=date(2026, 3, 2))
        InvoiceItem.objects.create(invoice=invoice, description='Physiotherapy session', quantity=Decimal('1'), unit_price=price)
        invoice.update_totals()
        invoice.refresh_from_db()
        return invoice


class InvoicePrintAuthenticationTest(InvoicePrintFixtures, TestCase):
    ENDPOINTS = ('print', 'download-pdf')

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()

    def get(self, endpoint, header=None, query=None):
        extra = {'HTTP_AUTHORIZATION': f'Bearer {header}'} if header else {}
        return self.client.get(f'/api/invoices/{self.invoice_main.id}/{endpoint}/', {'token': query} if query else {}, **extra)

    @staticmethod
    def expired(user):
        token = AccessToken.for_user(user)
        token['exp'] = int(time.time()) - 60
        return str(token)

    def test_valid_access_token_in_header(self):
        token = str(AccessToken.for_user(self.owner))
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, header=token).status_code, 200, endpoint)

    def test_missing_invalid_expired_and_refresh_tokens(self):
        for token in (None, 'not-a-token', self.expired(self.owner), str(RefreshToken.for_user(self.owner))):
            for endpoint in self.ENDPOINTS:
                self.assertEqual(self.get(endpoint, header=token).status_code, 401, (endpoint, bool(token)))

    def test_token_of_deactivated_user(self):
        token = str(AccessToken.for_user(self.owner))
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        self.assertEqual(self.get('print', header=token).status_code, 401)

    def test_legacy_query_token_still_accepted_in_release_1(self):
        """Backward compatibility with the previous frontend. Release 2 inverts this test (expects 401)."""
        token = str(AccessToken.for_user(self.owner))
        for endpoint in self.ENDPOINTS:
            self.assertEqual(self.get(endpoint, query=token).status_code, 200, endpoint)

    def test_legacy_query_token_rejects_bad_tokens(self):
        for token in ('not-a-token', self.expired(self.owner), str(RefreshToken.for_user(self.owner))):
            self.assertEqual(self.get('print', query=token).status_code, 401)

    def test_rejections_do_not_echo_the_token(self):
        token = self.expired(self.owner)
        for response in (self.get('print', header=token), self.get('print', query=token)):
            self.assertEqual(response.status_code, 401)
            self.assertNotIn(token, response.content.decode())


class InvoicePrintAccessTest(InvoicePrintFixtures, TestCase):
    """Today's rule, kept: any signed-in user of the clinic group, all of its branches; nothing from another group."""

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()

    def status(self, user, invoice, endpoint='print'):
        self.client.force_authenticate(user)
        return self.client.get(f'/api/invoices/{invoice.id}/{endpoint}/').status_code

    def test_owner_prints_every_branch_of_their_group(self):
        self.assertEqual(self.status(self.owner, self.invoice_main), 200)
        self.assertEqual(self.status(self.owner, self.invoice_b), 200)

    def test_branch_staff_scope_is_the_clinic_group(self):
        """Recorded, not changed: invoice printing is not narrowed by branch access."""
        self.assertEqual(self.status(self.manager_b, self.invoice_main), 200)
        self.assertEqual(self.status(self.prac_b, self.invoice_main), 200)

    def test_other_clinic_group_cannot_print_or_download(self):
        for endpoint in ('print', 'download-pdf'):
            self.assertEqual(self.status(self.owner_y, self.invoice_main, endpoint), 404)
            self.assertEqual(self.status(self.owner, self.invoice_y, endpoint), 404)

    def test_deleted_invoice(self):
        self.assertEqual(self.status(self.owner, self.invoice_deleted), 404)


class InvoicePrintContentTest(InvoicePrintFixtures, TestCase):
    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def test_print_html_holds_the_invoice(self):
        response = self.client.get(f'/api/invoices/{self.invoice_main.id}/print/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/html'))
        html = response.content.decode()
        self.assertIn(self.invoice_main.invoice_number, html)
        self.assertIn('Physiotherapy session', html)
        self.assertIn('1,500.00', html)

    def test_printing_does_not_change_totals(self):
        before = (self.invoice_main.subtotal, self.invoice_main.total_amount, self.invoice_main.balance_due)
        for _ in range(2):
            self.assertEqual(self.client.get(f'/api/invoices/{self.invoice_main.id}/print/').status_code, 200)
        self.invoice_main.refresh_from_db()
        self.assertEqual((self.invoice_main.subtotal, self.invoice_main.total_amount, self.invoice_main.balance_due), before)

    def test_pdf_download(self):
        response = self.client.get(f'/api/invoices/{self.invoice_main.id}/download-pdf/')
        self.assertEqual(response.status_code, 200)
        try:
            import weasyprint  # noqa: F401
        except Exception:  # documented HTML fallback when WeasyPrint is unavailable on the machine
            self.assertTrue(response['Content-Type'].startswith('text/html'))
            return
        self.assertEqual(response['Content-Type'], 'application/pdf')
        self.assertTrue(response.content.startswith(b'%PDF'))
        self.assertEqual(response['Content-Disposition'], f'attachment; filename="Invoice_{self.invoice_main.invoice_number}.pdf"')


class InvoicePrintResponseSecurityTest(InvoicePrintFixtures, PrintResponseAssertions, TestCase):
    """Chunks 2 and 5: headers and CSP on the final responses; nothing else about the invoice changes."""

    def setUp(self):
        self.make_fixtures()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def get_print(self, client=None, **params):
        response = (client or self.client).get(f'/api/invoices/{self.invoice_main.id}/print/', params)
        self.assertEqual(response.status_code, 200)
        return response, response.content.decode()

    def test_print_headers_and_policy(self):
        response, html = self.get_print()
        self.assert_never_cached_and_no_referrer(response)
        header = self.assert_print_csp(response, html)
        self.assertEqual(header['style-src'], ["'unsafe-inline'", 'https://fonts.googleapis.com'])
        self.assertEqual(header['font-src'], ['https://fonts.gstatic.com'])
        self.assertEqual(header['img-src'], ['https://malasakit-webservice.onrender.com'])  # the system logo only
        self.assert_no_relative_asset_addresses(html)

    def test_clinic_logo_origin_is_allowed(self):
        InvoicePrintSettings.objects.create(clinic=self.main, logo_url='https://cdn.example.test/clinic/logo.png')
        response, html = self.get_print()
        self.assertIn('src="https://cdn.example.test/clinic/logo.png"', html)
        self.assertEqual(csp_directives(response['Content-Security-Policy'])['img-src'],
                         ['https://cdn.example.test', 'https://malasakit-webservice.onrender.com'])

    def test_policy_allows_the_logo_the_template_falls_back_to(self):
        template = Path(__file__).parent / 'templates' / 'billing' / 'invoice_print.html'
        self.assertIn(f"default:'{INVOICE_TEMPLATE_DEFAULT_SYSTEM_LOGO}'", template.read_text())

    def test_legacy_query_token_response_is_hardened_too(self):
        response, html = self.get_print(client=APIClient(), token=str(AccessToken.for_user(self.owner)))
        self.assert_never_cached_and_no_referrer(response)
        self.assert_print_csp(response, html)

    def test_script_markup_in_an_invoice_is_printed_as_text(self):
        self.invoice_main.items.update(description='<script>alert(1)</script>')
        response, html = self.get_print()
        self.assertNotIn('<script', html.lower())
        self.assertIn('&lt;script&gt;', html)

    def test_pdf_is_not_cached_and_has_no_page_policy(self):
        response = self.client.get(f'/api/invoices/{self.invoice_main.id}/download-pdf/')
        self.assertEqual(response.status_code, 200)
        self.assert_never_cached_and_no_referrer(response)
        if response['Content-Type'] == 'application/pdf':
            self.assertFalse(response.has_header('Content-Security-Policy'))

    def test_pdf_failure_returns_a_fixed_message(self):
        """The error text stays in the server log; it used to be returned to the browser."""
        import sys
        with mock.patch.dict(sys.modules, {'weasyprint': None}):  # import fails: the (broken) HTML fallback runs
            with self.assertLogs('apps.billing.views', level='ERROR'):
                response = self.client.get(f'/api/invoices/{self.invoice_main.id}/download-pdf/')
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data, {'detail': 'The invoice could not be generated. Please try again.'})
        self.assertNotIn('computed_total', response.content.decode())
        self.assert_never_cached_and_no_referrer(response)

    def test_one_print_action_remains(self):
        """The live print action keeps its URL, name and (Release 1) legacy authentication. The removed duplicate
        method was already unreachable, so this guards the live action rather than detecting the removal."""
        actions = [a for a in InvoiceViewSet.get_extra_actions() if a.url_path == 'print']
        self.assertEqual([a.url_name for a in actions], ['print'])
        self.assertEqual(actions[0].kwargs['authentication_classes'][0].__name__, 'QueryParamJWTAuthentication')
        url = reverse('invoices-print', args=[self.invoice_main.id])
        self.assertTrue(url.endswith(f'/invoices/{self.invoice_main.id}/print/'))
        self.assertEqual(resolve(url).func.actions['get'], 'print_invoice')  # DRF adds 'head' after the first call
