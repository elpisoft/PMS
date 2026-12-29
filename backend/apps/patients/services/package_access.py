"""
Who may see the money of a Private Package Session (client concern 8.F, 2026-12-27).

The client's table lists "View financial information" as Yes for administrators and receptionists and "Restricted" for
clinicians, and asks that a clinician can read the session balances "without requiring access to unnecessary financial
information". The Owner agreed on 2026-12-23 that a Practitioner gets "view balances only, no prices".

The rule is one question: **may this person record payments?** That is the existing `invoices: edit` permission, which the
Owner already manages in Permissions. By default it holds for the Owner, Branch Manager, Front desk and Finance, and not
for a Practitioner or a read-only user. Because it is a permission, not a role name, the Owner can give it to or take it
from any permission group, and a person with two roles gets the wider one.

Anyone who may not sees what they need to work a package (services, allocations, completed, booked and remaining sessions,
the status, the expiry, the appointments and the session history) and none of the following, which the server leaves out of
the reply (the screens cannot show what they never receive):

  * the price, the invoice and its figures, the payment status, what is owed and what was refunded;
  * every payment, refund and balance-adjustment entry in the history, and the price in any other entry.

A package the clinic's payment rule holds back still reads Pending with its reason ("must be fully paid", "needs a first
payment"), because a clinician has to know why it cannot be used. The reason names no amount.

Client concern 8.G (2026-12-28): who may DO what with a package, from the client's role table and the Owner's answers.

  * Add a package from a clinic package, and add or remove an appointment: Owner, Branch Manager and Staff (front desk).
    A Practitioner and a read-only user only view. (Superseded 2026-12-28: a Practitioner could also add and edit.)
  * Notes: the same three roles. Name and status (cancel, complete, reopen): Owner and Branch Manager.
  * Price and the session numbers of a package already given: Owner only. The session numbers change only through
    "Adjust sessions", which needs a reason and is written to the history.
  * Record a payment: `invoices: edit` (8.E). Refund and lower what is owed: Owner only (8.E).
  * A package's invoice and payments can be changed only from the package screens, so every change reaches the package's
    history, and are seen only by a person who may see the money.
"""

from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS, BasePermission

#: The invoices permission that decides it: the same one that lets a person record a payment (see package_views.py).
MONEY_FEATURE = 'invoices'
MONEY_LEVEL = 'edit'

#: The fields of a package row that are about money. None of them is sent to a person who may not see the money.
PACKAGE_MONEY_FIELDS = (
    'price',
    'invoice',
    'invoice_number',
    'invoice_status',
    'invoice_total',
    'invoice_amount_paid',
    'invoice_balance_due',
    'payment_status',
    'outstanding_amount',
    'refunded_amount',
)

#: History entries that are money entries. A person who may not see the money does not receive them.
MONEY_AUDIT_ACTIONS = ('PAYMENT_RECORDED', 'REFUND_ISSUED', 'BALANCE_ADJUSTED')

PRICE_EDIT_DENIED = (
    "Only staff who can record payments can change a package's price. Ask the front desk or a Branch Manager."
)

# ── Who may do what (client concern 8.G) ─────────────────────────────────────────────────────────────────────────────

#: Add a package from a clinic package, add or remove an appointment, edit the notes.
PACKAGE_ASSIGN_ROLES = ('OWNER', 'BRANCH_MANAGER', 'STAFF')
#: Rename, cancel, complete or reopen a package; make a custom package; keep the clinic packages (8.A).
PACKAGE_MANAGER_ROLES = ('OWNER', 'BRANCH_MANAGER')
#: Change the price, adjust the sessions, refund, lower what is owed.
PACKAGE_OWNER_ROLES = ('OWNER',)

NAME_STATUS_DENIED = (
    "Only an Owner or Branch Manager can rename, cancel, complete or reopen a package. "
    "Front desk can edit its notes."
)
PRICE_OWNER_ONLY = "Only the Owner can change the price of a package that was already given to a client."
SESSIONS_OWNER_ONLY = "Only the Owner can change a package's sessions. Use Adjust sessions, which needs a reason."
USE_ADJUST_SESSIONS = (
    "A package's sessions are changed with Adjust sessions (Owner only), which needs a reason and is kept in the history."
)

#: What the general Invoices screens answer when someone tries to change a package's invoice or payment there.
PACKAGE_INVOICE_LOCKED = (
    "This invoice belongs to a Private Package Session. Record payments, refunds and changes from the client's Private "
    "Package Sessions page, so they are kept in the package's history."
)


def _roles(user) -> set:
    return set(user.get_effective_roles()) if user and getattr(user, 'is_authenticated', False) else set()


def has_package_role(user, allowed) -> bool:
    """True when the person holds at least one of the roles (a person with two roles gets the wider one)."""
    return bool(_roles(user) & set(allowed))


def is_package_owner(user) -> bool:
    return has_package_role(user, PACKAGE_OWNER_ROLES)


def is_package_manager(user) -> bool:
    return has_package_role(user, PACKAGE_MANAGER_ROLES)


#: The fields of a clinic package (template) that are about money.
TEMPLATE_PRICE_FIELDS = ('price', 'regular_total')


def can_see_template_price(user) -> bool:
    """
    The price of a clinic package (a template). The people who keep the clinic packages must see it to do their work;
    everyone else needs the money permission, so a clinician is not shown a price list (8.G, Practitioner: no prices).
    """
    return is_package_manager(user) or can_see_package_money(user)


# ── A package's invoice in the general Invoices screens (client concern 8.G, SEC-41 and SEC-42 for package invoices) ──

def is_private_package_invoice(invoice) -> bool:
    """True when the invoice is the one made for a Private Package Session (not an appointment or case invoice)."""
    return bool(invoice is not None and invoice.private_package_sessions.exists())


def refuse_package_invoice_change(invoice) -> None:
    """Raise a 403 when `invoice` is a package's invoice. Used by every Invoices endpoint that changes money."""
    if is_private_package_invoice(invoice):
        raise PermissionDenied(PACKAGE_INVOICE_LOCKED)


def hide_package_invoices(queryset, user, path='private_package_sessions'):
    """
    Leave a package's invoices out of an invoice list for a person who may not see the package money (client concern 8.G,
    SEC-42 for package invoices). `path` is how the queryset reaches the invoice's packages: the default fits a list of
    invoices; use `invoice__private_package_sessions` for the payments or the lines of an invoice.
    """
    if can_see_package_money(user):
        return queryset
    return queryset.filter(**{f'{path}__isnull': True})


class PackageInvoiceGuard(BasePermission):
    """
    A package's invoice, and the payments and lines on it, are changed only from the package screens (client concern 8.G,
    SEC-41 for package invoices). Every package payment, refund and adjustment is then written to the package's history with
    who and when, and the Owner-only rules for refunds and adjustments cannot be walked around through the general
    Invoices screens. Reading, printing and e-mailing the invoice are not changes. Every other invoice behaves as before.
    """

    message = PACKAGE_INVOICE_LOCKED

    #: Actions of the Invoices screens that send or show the invoice and change no money.
    NOT_A_CHANGE = frozenset({'send_email'})

    def has_object_permission(self, request, view, obj):
        invoice = getattr(obj, 'invoice', obj)   # the invoice itself, or a payment or line that belongs to one
        if not is_private_package_invoice(invoice):
            return True
        return request.method in SAFE_METHODS or getattr(view, 'action', None) in self.NOT_A_CHANGE


def can_see_package_money(user) -> bool:
    """True when this person may see what a package costs and what was paid, and may record a payment."""
    return bool(user and getattr(user, 'is_authenticated', False) and user.has_feature_permission(MONEY_FEATURE, MONEY_LEVEL))


def without_money(entries) -> list:
    """
    The history as a person who may not see the money receives it: no payment, refund or balance entry, and no price in the
    entries that remain. An edit whose only change was the price is left out, because what is left of it says nothing.
    """
    kept = []
    for entry in entries:
        if entry['action'] in MONEY_AUDIT_ACTIONS:
            continue
        changes = entry.get('changes') or {}
        if 'price' in changes:
            changes = {key: value for key, value in changes.items() if key != 'price'}
            if not changes and entry['action'] == 'UPDATED':
                continue
            entry = {**entry, 'changes': changes}
        kept.append(entry)
    return kept
