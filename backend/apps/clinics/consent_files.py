"""
Checks for an uploaded consent-form PDF, and the response that serves one.

A consent PDF is shown to patients on the public booking page, so it is held to a strict standard:
only a real PDF (by name and by its first bytes), not empty, and small.
"""
import hashlib
import re
from dataclasses import dataclass

from django.http import HttpResponse
from django.utils.http import content_disposition_header
from rest_framework import serializers

MAX_CONSENT_PDF_BYTES = 5 * 1024 * 1024
PDF_SIGNATURE = b'%PDF-'


@dataclass(frozen=True)
class ConsentPdf:
    name: str
    data: bytes
    size: int
    sha256: str


def _safe_name(raw: str) -> str:
    """The file name only (no folders, no control characters), at most 255 characters, always ending in .pdf."""
    name = (raw or '').replace('\\', '/').split('/')[-1]
    name = re.sub(r'[\x00-\x1f\x7f]', '', name).strip()
    return name[:255] or 'consent-form.pdf'


def read_consent_pdf(uploaded) -> ConsentPdf:
    """Return the checked PDF, or raise a ValidationError that says what is wrong in plain words."""
    name = _safe_name(getattr(uploaded, 'name', ''))
    if not name.lower().endswith('.pdf'):
        raise serializers.ValidationError('Please upload a PDF file (the name must end in .pdf).')

    if uploaded.size == 0:
        raise serializers.ValidationError('That file is empty.')
    if uploaded.size > MAX_CONSENT_PDF_BYTES:
        raise serializers.ValidationError(
            f'That PDF is too large. The most allowed is {MAX_CONSENT_PDF_BYTES // (1024 * 1024)} MB.'
        )

    data = uploaded.read()
    if not data.startswith(PDF_SIGNATURE):
        raise serializers.ValidationError('That file is not a valid PDF.')

    return ConsentPdf(name=name, data=data, size=len(data), sha256=hashlib.sha256(data).hexdigest())


def pdf_response(consent_file) -> HttpResponse:
    """Serve a stored consent PDF to be shown inline. Never cached, and never sniffed as another type."""
    response = HttpResponse(bytes(consent_file.data), content_type='application/pdf')
    response['Content-Disposition'] = content_disposition_header(False, consent_file.name)
    response['Content-Length'] = str(consent_file.size)
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'no-store'
    return response
