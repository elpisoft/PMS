"""
Response hardening for printable documents (print URL token remediation, Release 1, 2026-12-05).

Print responses carry decrypted clinical notes or billing details. They must not be cached, must not send their
address in `Referer`, and must not run scripts. The HTML reaches the browser two ways:

- directly, as the legacy new-tab page (until Release 2 removes `?token=`): the response headers apply;
- fetched by the app and shown in its sandboxed preview iframe (`srcdoc`): response headers do not travel with the
  HTML, so the templates repeat the policy in `<meta>` tags (`print_csp_meta`, plus `<meta name="referrer">`).

The Content Security Policy is built per response from the image URLs the view itself computed (never from the
rendered HTML), so it allows exactly the origins the document needs.
"""
from urllib.parse import urlsplit

from django.utils.cache import add_never_cache_headers

PRINT_REFERRER_POLICY = 'no-referrer'
GOOGLE_FONTS_STYLESHEETS = 'https://fonts.googleapis.com'
GOOGLE_FONTS_FILES = 'https://fonts.gstatic.com'


def url_origin(url):
    """`scheme://host[:port]` of an absolute http(s) URL; None for data:, relative or empty values."""
    parts = urlsplit(url or '')
    if parts.scheme in ('http', 'https') and parts.netloc:
        return f'{parts.scheme}://{parts.netloc}'
    return None


def build_print_csp(*, image_urls=(), style_origins=(), font_origins=(), for_meta=False):
    """
    Restrictive policy for a print document: no scripts, no plugins, no forms, no base changes, no network access
    except the listed image, stylesheet and font origins. Inline styles are allowed because both print templates
    use <style> blocks and style attributes. `frame-ancestors` is header-only (ignored in <meta>), so it is omitted
    for the meta version.
    """
    image_urls = [u for u in image_urls if u]
    image_sources = sorted({o for o in map(url_origin, image_urls) if o})
    if any(str(u).startswith('data:image/') for u in image_urls):
        image_sources.insert(0, 'data:')
    directives = [
        "default-src 'none'",
        "script-src 'none'",
        ' '.join(["style-src 'unsafe-inline'", *style_origins]),
        f"img-src {' '.join(image_sources)}" if image_sources else "img-src 'none'",
    ]
    if font_origins:
        directives.append(' '.join(['font-src', *font_origins]))
    directives += ["object-src 'none'", "base-uri 'none'", "form-action 'none'"]
    if not for_meta:
        directives.append("frame-ancestors 'none'")
    return '; '.join(directives)


def secure_print_response(response, csp=None):
    """
    No caching anywhere (`Cache-Control: max-age=0, no-cache, no-store, must-revalidate, private` and `Expires`),
    no referrer, and the document's CSP when it is HTML. Set on the response itself: SecurityMiddleware and
    XFrameOptionsMiddleware only fill these headers when they are absent, and Cross-Origin-Opener-Policy stays as
    the middleware sets it.
    """
    add_never_cache_headers(response)
    response['Referrer-Policy'] = PRINT_REFERRER_POLICY
    if csp:
        response['Content-Security-Policy'] = csp
    return response
