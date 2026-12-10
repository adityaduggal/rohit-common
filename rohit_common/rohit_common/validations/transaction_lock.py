# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt

from __future__ import unicode_literals
import re
import frappe
from frappe.utils import add_days, getdate, nowdate

from rohit_common.rohit_common.validations.lock_condition import get_fields, get_tree, holds, to_sql

# Single source of truth for which doctypes participate in the transaction
# view-lock and which field on each holds the transaction date. Rohit
# Settings.locked_doctypes only decides WHICH of these are actually enforced
# and for how many days — a doctype not listed here can't be locked no
# matter what an admin puts in Rohit Settings, because there is no
# has_permission/permission_query_conditions hook registered for it in
# hooks.py. Adding a new lockable doctype means adding it here AND wiring
# hooks.py (see hooks.py comment above the has_permission/
# permission_query_conditions dicts).
LOCKED_DOCTYPE_DATE_FIELDS = {
    "Sales Invoice": "posting_date",
    "Purchase Invoice": "posting_date",
    "POS Invoice": "posting_date",
    "Journal Entry": "posting_date",
    "Payment Entry": "posting_date",
    "GL Entry": "posting_date",
    "Delivery Note": "posting_date",
    "Purchase Receipt": "posting_date",
    "Stock Entry": "posting_date",
    "Stock Reconciliation": "posting_date",
    "Quotation": "transaction_date",
    "Sales Order": "transaction_date",
    "Purchase Order": "transaction_date",
}

# LEGACY grammar, "field op value AND ...". Rohit Settings.locked_doctypes.
# doctype_conditions now uses doc.<field> conditions (lock_condition.py, #38).
# The code down to _coerce_value is kept only for the patches that convert
# the old text: convert_lock_conditions and move_file_settings_to_rules.
CONDITION_RE = re.compile(r"^(\w+)\s*(!=|=(?!=)|>|<|is)\s*(.+)$")

# The value group above is intentionally greedy (values can legitimately
# contain spaces, e.g. a quoted string) but that means it will also swallow
# a smuggled second clause, e.g. "outstanding_amount != 0 OR status =
# 'Draft'" parses as field=outstanding_amount, op=!=, value="0 OR status =
# 'Draft'" - not a parse failure, just a single (nonsensical, mismatching)
# string comparison. That's not a SQL-injection hole (frappe.db.escape()
# quotes the whole garbage value as one literal either way), but it lets a
# compound condition through silently instead of failing validation at
# save time the way the single-condition grammar is meant to. Reject any
# value containing another comparison operator or a boolean keyword.
_DISALLOWED_VALUE_PATTERN = re.compile(r"(?i)\b(and|or)\b|!=|[<>]|(?<!\\)=")


def parse_condition(condition):
    """
    Parse a "field op value" condition string into (field, op, value).
    Returns None if the string doesn't match the allowed grammar.
    """
    if not condition:
        return None
    match = CONDITION_RE.match(condition.strip())
    if not match:
        return None
    if _DISALLOWED_VALUE_PATTERN.search(match.group(3)):
        return None
    field, op, value = match.group(1), match.group(2), match.group(3).strip()
    if op == "is" and value.lower() not in ("none", "null"):
        # "is" only has a well-defined meaning here as a null-check. Values
        # other than None/null were previously accepted and silently
        # compared by truthiness, and would raise a MySQL syntax error
        # (`IS` only accepts NULL/TRUE/FALSE/UNKNOWN, not arbitrary values)
        # - reject at parse time instead.
        return None
    return field, op, value


# Splits on a literal " AND " (case-insensitive) between clauses. Each
# resulting clause is still parsed by the single-condition grammar above, so
# a clause containing "OR" (or a malformed clause) still fails parsing the
# same way it always did — this only adds the ability to chain several
# single-comparison clauses together, not general boolean expressions.
_AND_SPLIT_RE = re.compile(r"\s+AND\s+", re.IGNORECASE)


def parse_conditions(condition):
    """
    Parse a "field op value AND field op value ..." string into a list of
    (field, op, value) tuples, one per AND-joined clause. Returns None if
    the string is empty or any clause fails the single-condition grammar
    (including a clause that itself contains OR, which parse_condition
    already rejects).
    """
    if not condition:
        return None
    parsed = []
    for clause in _AND_SPLIT_RE.split(condition.strip()):
        result = parse_condition(clause)
        if not result:
            return None
        parsed.append(result)
    return parsed


def _coerce_value(value):
    v = value.strip()
    if v.lower() in ("none", "null"):
        return None
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        return v[1:-1]
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v


def is_admin_exempt(user):
    """Administrator and System Manager are never subject to the lock."""
    if user == "Administrator":
        return True
    return "System Manager" in frappe.get_roles(user)


def has_bypass_role(user):
    bypass_role = frappe.get_cached_doc("Rohit Settings").transaction_lock_bypass_role
    if not bypass_role:
        return False
    return bypass_role in frappe.get_roles(user)


def get_lock_row(doctype):
    settings = frappe.get_cached_doc("Rohit Settings")
    for row in settings.locked_doctypes:
        if row.document_type == doctype:
            return row
    return None


def is_locked(doc):
    """
    True if `doc` falls outside its doctype's configured retention window
    and no doctype_conditions exception applies. Doctypes with no
    LOCKED_DOCTYPE_DATE_FIELDS entry, or no Rohit Settings row, are never
    locked.
    """
    date_field = LOCKED_DOCTYPE_DATE_FIELDS.get(doc.doctype)
    if not date_field:
        return False
    row = get_lock_row(doc.doctype)
    if not row or not row.days_to_keep:
        return False
    doc_date = doc.get(date_field)
    if not doc_date:
        return False
    cutoff = add_days(nowdate(), -int(row.days_to_keep))
    if getdate(doc_date) > getdate(cutoff):
        return False
    tree = get_tree(row.doctype_conditions)
    if tree and holds(tree, doc):
        return False
    return True


def log_bypass_access(doc, user):
    """
    One log row per user, doc and day. A form load runs many permission
    checks, so repeats in the same request are skipped without a query.
    """
    key = (user, doc.doctype, doc.name)
    logged = frappe.flags.transaction_lock_logged
    if logged is None:
        logged = frappe.flags.transaction_lock_logged = set()
    if key in logged:
        return
    logged.add(key)
    filters = {
        "user": user,
        "reference_doctype": doc.doctype,
        "reference_name": doc.name,
    }
    if frappe.db.exists("Transaction Lock Access Log", dict(filters, creation=(">=", nowdate()))):
        return
    frappe.get_doc(dict(filters, doctype="Transaction Lock Access Log")).insert(ignore_permissions=True)


def has_permission(doc, ptype=None, user=None):
    """
    Registered in hooks.py for every doctype in LOCKED_DOCTYPE_DATE_FIELDS.
    Returning None means "no opinion" — normal role-based permissions decide.
    Only an explicit False actually blocks access.
    """
    user = user or frappe.session.user
    if is_admin_exempt(user):
        return None
    if not is_locked(doc):
        return None
    if has_bypass_role(user):
        log_bypass_access(doc, user)
        return None
    return False


def _permission_query_condition(doctype, user):
    if is_admin_exempt(user):
        return ""
    date_field = LOCKED_DOCTYPE_DATE_FIELDS.get(doctype)
    if not date_field:
        return ""
    row = get_lock_row(doctype)
    if not row or not row.days_to_keep:
        return ""
    if has_bypass_role(user):
        return ""
    cutoff = add_days(nowdate(), -int(row.days_to_keep))
    condition = f"(`tab{doctype}`.`{date_field}` > {frappe.db.escape(cutoff)}"
    tree = get_tree(row.doctype_conditions)
    if tree:
        condition += f" OR {to_sql(tree, doctype)}"
    condition += ")"
    return condition


# One get_permission_query_conditions_<doctype> function per locked doctype,
# generated here rather than hand-written 12 times. Frappe's
# permission_query_conditions hook resolves each hooks.py entry via
# frappe.get_attr (a plain getattr on this module), calling it with only
# `user` — the doctype isn't passed in, so each doctype needs its own named
# entry point; hooks.py wires each one explicitly by name (static literals,
# no loop there) so the app's hook wiring stays a plain, greppable dict.
def _make_permission_query_conditions(doctype):
    def _fn(user):
        return _permission_query_condition(doctype, user)

    return _fn


def _ledger_exception_sql(row, sle_alias):
    """
    The doctype_conditions exception as SQL on a Stock Ledger Entry alias, or ""
    when the condition uses a field the ledger row does not have (e.g. a field
    only on the voucher). Then the voucher stays hidden, as before.
    """
    tree = get_tree(row.doctype_conditions)
    if not tree:
        return ""
    columns = set(frappe.get_meta("Stock Ledger Entry").get_valid_columns())
    if not get_fields(tree) <= columns:
        return ""
    return to_sql(tree, "Stock Ledger Entry").replace("`tabStock Ledger Entry`", sle_alias)


def get_voucher_type_lock_condition(sle_alias, voucher_type_field, date_field, user):
    """
    Parameterized SQL condition for reports that mix several voucher types
    in one ledger table (e.g. Stock Ledger Entry, keyed by voucher_type)
    rather than querying a single locked doctype directly. Excludes rows
    whose voucher_type is locked and dated on/before that voucher type's
    retention cutoff.

    Does not evaluate doctype_conditions exceptions — those need a loaded
    Document, not a ledger row. A locked-but-otherwise-exception-eligible
    voucher is hidden here even though opening that same document directly
    still honors its exception via has_permission().
    """
    if is_admin_exempt(user) or has_bypass_role(user):
        return "", {}
    clauses = []
    values = {}
    settings = frappe.get_cached_doc("Rohit Settings")
    for idx, row in enumerate(settings.locked_doctypes):
        if row.document_type not in LOCKED_DOCTYPE_DATE_FIELDS or not row.days_to_keep:
            continue
        vt_key = f"lock_vt_{idx}"
        cutoff_key = f"lock_cutoff_{idx}"
        values[vt_key] = row.document_type
        values[cutoff_key] = add_days(nowdate(), -int(row.days_to_keep))
        clause = (
            f"({sle_alias}.{voucher_type_field} = %({vt_key})s "
            f"AND {sle_alias}.{date_field} <= %({cutoff_key})s"
        )
        exception = _ledger_exception_sql(row, sle_alias)
        if exception:
            clause += f" AND NOT {exception}"
        clauses.append(clause + ")")
    if not clauses:
        return "", {}
    return " AND NOT (" + " OR ".join(clauses) + ")", values


for _doctype in LOCKED_DOCTYPE_DATE_FIELDS:
    # Also replaces "-" (not just " ") so a hyphenated doctype name gets a
    # normal-looking identifier instead of a hyphenated one. Frappe resolves
    # these via a plain getattr, which
    # works with a hyphen in the name too, but there's no reason to rely on
    # that — a real identifier is what hooks.py should reference.
    _slug = _doctype.lower().replace(" ", "_").replace("-", "_")
    globals()[f"get_permission_query_conditions_{_slug}"] = (
        _make_permission_query_conditions(_doctype)
    )
