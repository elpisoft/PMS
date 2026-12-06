"""
Print response hardening helpers (`apps/common/print_security.py`): print URL token remediation, Release 1
(2026-12-05). `PrintResponseAssertions` is shared by the clinical note and invoice print tests.
"""
import html as html_lib
import re

from django.http import HttpResponse
from django.test import SimpleTestCase

from apps.common.print_security import build_print_csp, secure_print_response, url_origin

CSP_META = re.compile(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">')
ASSET_ATTRS = re.compile(r'\b(?:src|href)="([^"]*)"')


def csp_directives(policy):
    """{directive: [sources]} for a CSP string."""
    out = {}
    for part in filter(None, (p.strip() for p in policy.split(';'))):
        name, *sources = part.split()
        out[name] = sources
    return out


class PrintResponseAssertions:
    def assert_never_cached_and_no_referrer(self, response):
        cache = response['Cache-Control']
        for token in ('no-store', 'no-cache', 'private', 'max-age=0', 'must-revalidate'):
            self.assertIn(token, cache)
        self.assertTrue(response.has_header('Expires'))
        self.assertEqual(response['Referrer-Policy'], 'no-referrer')

    def assert_print_csp(self, response, html):
        """Header CSP restrictive; the <meta> copy is the same policy minus the header-only frame-ancestors."""
        header = csp_directives(response['Content-Security-Policy'])
        self.assertEqual(header['default-src'], ["'none'"])
        self.assertEqual(header['script-src'], ["'none'"])
        for name in ('object-src', 'base-uri', 'form-action', 'frame-ancestors'):
            self.assertEqual(header[name], ["'none'"], name)
        self.assertNotIn('unsafe-eval', response['Content-Security-Policy'])
        self.assertNotIn('*', response['Content-Security-Policy'])
        # Other protections are still set by the middleware.
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Cross-Origin-Opener-Policy'], 'same-origin')
        self.assertEqual(response['X-Frame-Options'], 'DENY')

        metas = CSP_META.findall(html)
        self.assertEqual(len(metas), 1)
        meta = csp_directives(html_lib.unescape(metas[0]))
        self.assertNotIn('frame-ancestors', meta)  # ignored in <meta>; header only
        self.assertEqual(meta, {k: v for k, v in header.items() if k != 'frame-ancestors'})
        self.assertIn('<meta name="referrer" content="no-referrer">', html)
        self.assertLess(html.index('Content-Security-Policy'), html.index('<title>'))  # before anything loads
        return header

    def assert_no_relative_asset_addresses(self, html):
        """Inside the app's preview a relative address would resolve against the frontend, not the API."""
        for value in ASSET_ATTRS.findall(html):
            self.assertTrue(value.startswith(('http://', 'https://', 'data:image/', '#')), value)


class BuildPrintCspTest(SimpleTestCase):
    def test_nothing_needed_means_nothing_allowed(self):
        policy = csp_directives(build_print_csp())
        self.assertEqual(policy['img-src'], ["'none'"])
        self.assertEqual(policy['default-src'], ["'none'"])
        self.assertEqual(policy['script-src'], ["'none'"])
        self.assertEqual(policy['style-src'], ["'unsafe-inline'"])
        self.assertNotIn('font-src', policy)
        self.assertEqual(policy['frame-ancestors'], ["'none'"])

    def test_image_origins_are_exact_deduplicated_and_sorted(self):
        policy = csp_directives(build_print_csp(image_urls=[
            'https://res.cloudinary.example/a/b.png?x=1', 'http://127.0.0.1:8000/static/c.webp',
            'https://res.cloudinary.example/other.png', None, '',
        ]))
        self.assertEqual(policy['img-src'], ['http://127.0.0.1:8000', 'https://res.cloudinary.example'])

    def test_data_images_allowed_only_when_used(self):
        self.assertEqual(csp_directives(build_print_csp(image_urls=['data:image/png;base64,AAAA']))['img-src'], ['data:'])
        self.assertNotIn('data:', build_print_csp(image_urls=['https://a.example/x.png']))

    def test_unsafe_values_never_become_sources(self):
        policy = build_print_csp(image_urls=['javascript:alert(1)', '/relative.png', '//host.example/x.png',
                                             'data:text/html,<b>', 'ftp://files.example/x.png'])
        self.assertEqual(csp_directives(policy)['img-src'], ["'none'"])

    def test_meta_version_omits_frame_ancestors(self):
        self.assertNotIn('frame-ancestors', build_print_csp(for_meta=True))

    def test_never_allows_eval_or_scripts(self):
        policy = build_print_csp(image_urls=['data:image/png;base64,AA', 'https://a.example/x'],
                                 style_origins=['https://fonts.googleapis.com'], font_origins=['https://fonts.gstatic.com'])
        self.assertNotIn('unsafe-eval', policy)
        self.assertEqual(csp_directives(policy)['script-src'], ["'none'"])

    def test_url_origin(self):
        self.assertEqual(url_origin('https://h.example:8443/p?q'), 'https://h.example:8443')
        self.assertIsNone(url_origin('data:image/png;base64,AA'))
        self.assertIsNone(url_origin('/static/x.png'))


class SecurePrintResponseTest(SimpleTestCase):
    def test_headers(self):
        response = HttpResponse('x')
        response['Referrer-Policy'] = 'same-origin'
        secure_print_response(response, csp="default-src 'none'")
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('private', response['Cache-Control'])
        self.assertTrue(response.has_header('Expires'))
        self.assertEqual(response['Referrer-Policy'], 'no-referrer')  # replaces a weaker value
        self.assertEqual(response['Content-Security-Policy'], "default-src 'none'")

    def test_no_policy_when_none_given(self):
        self.assertFalse(secure_print_response(HttpResponse('x')).has_header('Content-Security-Policy'))
