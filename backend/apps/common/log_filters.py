"""
Log filter to prevent sensitive values from appearing in Django/Gunicorn logs.

Usage — add to settings.LOGGING:

    'filters': {
        'scrub_sensitive': {
            '()': 'apps.common.log_filters.ScrubSensitiveFilter',
        },
    },

What it masks in every log message and its arguments:
- ?token=<jwt> query parameters (legacy WebSocket path)            -> ?token=[REDACTED]
- email addresses                                                  -> j***@example.com
- phone numbers in E.164 (+639171234567) or PH mobile (09171234567) -> +*********567

It cannot recognise names, clinical text or other free text, so code must never log those; it is a safety net
for contact details, not a licence to log personal data. Tracebacks (exc_info) are not rewritten.
"""

import logging
import re

# Matches ?token=<value> or &token=<value> anywhere in a log message.
_TOKEN_RE = re.compile(r'((?:\?|&)token=)[^&\s"\'\\]+', re.IGNORECASE)
_REDACTED = r'\1[REDACTED]'

# Local part keeps its first character; the domain stays, so support can still tell which clinic or provider.
_EMAIL_RE = re.compile(r'\b([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})\b')
# Deliberately narrow so record ids, dates, amounts and invoice numbers are left alone:
# a leading "+" with 10 to 15 digits, or an 11-digit Philippine mobile number starting 09.
_PHONE_RE = re.compile(r'(?<![\w+])(\+\d{7,12}|09\d{6})(\d{3})(?!\d)')


def _mask_phone(match: re.Match) -> str:
    head = match.group(1)
    return ('+' if head.startswith('+') else '') + '*' * (len(head) - (1 if head.startswith('+') else 0)) + match.group(2)


def _scrub(value: str) -> str:
    value = _TOKEN_RE.sub(_REDACTED, value)
    value = _EMAIL_RE.sub(r'\1***@\2', value)
    return _PHONE_RE.sub(_mask_phone, value)


class ScrubSensitiveFilter(logging.Filter):
    """
    Removes ?token=<jwt> and masks email addresses and phone numbers in logged strings, so they never appear
    in stdout/stderr or log files.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _scrub(record.msg)

        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: _scrub(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, (list, tuple)):
                record.args = type(record.args)(
                    _scrub(a) if isinstance(a, str) else a
                    for a in record.args
                )

        return True
