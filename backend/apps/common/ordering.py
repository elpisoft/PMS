"""Deterministic list ordering (P2-0, 2026-12-08).

DRF's OrderingFilter sorts only by the requested (or default) fields. When several rows share those values, for example
appointments with the same date and start time, PostgreSQL may return them in a different order on each query. Page
number pagination runs one query per page, so a tied row can then appear on two pages while another tied row appears on
none.

StableOrderingFilter keeps the requested or default business order and appends the primary key as the last sort key,
in the direction of the first sort key. The order is then total: the same filters on unchanged data always give the
same sequence and the same page boundaries. It does not add a business rule; it only decides ties that the database
would otherwise decide arbitrarily.

Offset pagination still reads each page at a different moment: a row created, deleted or moved between two page
requests can shift the later pages. A stable order cannot prevent that; it only removes the arbitrary reordering.
"""
from rest_framework.filters import OrderingFilter

PRIMARY_KEY_TERMS = {'id', '-id', 'pk', '-pk'}


def with_tiebreaker(ordering, field='id'):
    """Return `ordering` (a list of field names, '-' for descending) ending with the primary key."""
    ordering = list(ordering or [])
    if any(isinstance(term, str) and term in PRIMARY_KEY_TERMS for term in ordering):
        return ordering
    descending = bool(ordering) and isinstance(ordering[0], str) and ordering[0].startswith('-')
    return ordering + [f'-{field}' if descending else field]


class StableOrderingFilter(OrderingFilter):
    """OrderingFilter whose result always ends with the primary key (see the module docstring)."""

    def get_ordering(self, request, queryset, view):
        ordering = super().get_ordering(request, queryset, view)
        if not ordering:
            # No valid ?ordering= and no view default: fall back to the model's Meta.ordering.
            ordering = list(queryset.query.order_by) or list(queryset.model._meta.ordering)
        return with_tiebreaker(ordering, queryset.model._meta.pk.name)
