# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import datetime
import unittest

import frappe
from frappe.utils import add_days, nowdate

from rohit_common.patches.v13.convert_lock_conditions import convert
from rohit_common.rohit_common.validations.lock_condition import (
    ConditionError,
    get_fields,
    get_tree,
    holds,
    parse,
    to_sql,
)
from rohit_common.rohit_common.validations.transaction_lock import (
    get_lock_row,
    has_bypass_role,
    has_permission,
    is_admin_exempt,
    is_locked,
)

TEST_ROLE = "Test Transaction Lock Bypass Role"
TEST_USER = "test-transaction-lock@example.com"


class TestLockCondition(unittest.TestCase):
    """The grammar of lock_condition.py - pure parsing, no DB needed."""

    def test_valid_conditions(self):
        self.assertEqual(parse("doc.outstanding_amount != 0"), ("cmp", "outstanding_amount", "!=", 0))
        self.assertEqual(parse('doc.status == "Paid"'), ("cmp", "status", "==", "Paid"))
        self.assertEqual(parse("doc.qty >= -1.5"), ("cmp", "qty", ">=", -1.5))
        self.assertEqual(parse("doc.docstatus is None"), ("cmp", "docstatus", "is None", None))
        self.assertEqual(parse("doc.docstatus is not None"), ("cmp", "docstatus", "is not None", None))
        self.assertEqual(parse("doc.docstatus == None"), ("cmp", "docstatus", "is None", None))
        self.assertEqual(parse("doc.status in ('A', 'B')"), ("cmp", "status", "in", ("A", "B")))
        self.assertEqual(parse("doc.status not in ['A']"), ("cmp", "status", "not in", ("A",)))

    def test_and_or_and_brackets(self):
        tree = parse("doc.a == 1 and (doc.b == 2 or doc.c == 3)")
        self.assertEqual(tree[0], "and")
        self.assertEqual(tree[1][1][0], "or")
        self.assertEqual(get_fields(tree), {"a", "b", "c"})

    def test_invalid_conditions_raise(self):
        for code in ("doc.a = 1", "doc.a != 0 AND doc.b = 1"):
            with self.assertRaises(SyntaxError, msg=code):
                parse(code)
        for code in ("outstanding_amount != 0", "doc.a", "not doc.a == 1", "1 == 1",
                "doc.a == doc.b", "doc.a < 1 < doc.b", "doc.a is 1", "doc.a in ()",
                "doc.a in (1, None)", "doc.a > None", "doc.get('a') == 1", "doc.a.b == 1",
                "__import__('os').system('x')", "doc.a == [1]", "doc.a == (1 + 2)"):
            with self.assertRaises(ConditionError, msg=code):
                parse(code)

    def test_columns_reject_an_unknown_field(self):
        parse("doc.a == 1", {"a"})
        with self.assertRaises(ConditionError):
            parse("doc.b == 1", {"a"})
        with self.assertRaises(ConditionError):
            parse("a == 1", {"a"})

    def test_get_tree_ignores_empty_and_invalid_text(self):
        self.assertIsNone(get_tree(""))
        self.assertIsNone(get_tree(None))
        self.assertIsNone(get_tree("outstanding_amount != 0 AND docstatus = 1"))
        self.assertIsNotNone(get_tree("doc.outstanding_amount != 0"))

    def test_holds(self):
        doc = {"a": 5, "s": "Paid", "n": None}
        self.assertTrue(holds(parse("doc.a >= 5 and doc.s in ('Paid', 'Open')"), doc))
        self.assertFalse(holds(parse("doc.a > 5 or doc.s == 'Open'"), doc))
        self.assertTrue(holds(parse("doc.n is None"), doc))
        self.assertTrue(holds(parse("doc.n != 0"), doc))
        self.assertFalse(holds(parse("doc.n > 0"), doc))
        self.assertFalse(holds(parse("doc.n < 0"), doc))
        self.assertFalse(holds(parse("doc.n in (0, 1)"), doc))
        self.assertTrue(holds(parse("doc.n not in (0, 1)"), doc))

    def test_holds_time_field(self):
        # a Time field loads as timedelta from the DB
        tree = parse('doc.posting_time != "23:59:59"')
        self.assertFalse(holds(tree, {"posting_time": datetime.timedelta(hours=23, minutes=59, seconds=59)}))
        self.assertTrue(holds(tree, {"posting_time": datetime.timedelta(hours=10, minutes=30)}))
        self.assertFalse(holds(tree, {"posting_time": "23:59:59"}))

    def test_to_sql(self):
        self.assertEqual(to_sql(parse("doc.outstanding_amount > 0"), "Sales Invoice"),
            "`tabSales Invoice`.`outstanding_amount` > '0'")
        self.assertEqual(to_sql(parse("doc.a is None"), "Sales Invoice"), "`tabSales Invoice`.`a` IS NULL")
        sql = to_sql(parse("doc.a != 1 and (doc.b in (1, 2) or doc.c == 'x')"), "Sales Invoice")
        self.assertIn("(`tabSales Invoice`.`a` != '1' OR `tabSales Invoice`.`a` IS NULL)", sql)
        self.assertIn("`tabSales Invoice`.`b` IN ('1', '2')", sql)
        self.assertIn(" AND ", sql)
        self.assertIn(" OR ", sql)

    def test_to_sql_escapes_text(self):
        sql = to_sql(parse('doc.status == "x\' OR 1=1 --"'), "Sales Invoice")
        self.assertNotIn("'x' OR", sql)


class TestLockConditionParity(unittest.TestCase):
    """The list view (to_sql) and a single document (holds) must agree for every operator."""

    CONDITIONS = (
        "doc.idx == 2", "doc.idx != 2", "doc.idx > 2", "doc.idx < 2", "doc.idx >= 2", "doc.idx <= 2",
        "doc.idx in (1, 3)", "doc.idx not in (1, 3)",
        "doc.reference_type is None", "doc.reference_type is not None",
        "doc.reference_type == 'User'", "doc.reference_type != 'User'",
        "doc.reference_type not in ('User', 'Role')", "doc.reference_type in ('User', 'Role')",
        "doc.status == 'Open' and doc.idx >= 2", "doc.status == 'Closed' or doc.reference_type is None",
        "doc.date >= '2026-02-01'", "doc.date < '2026-02-01'", "doc.date is None",
        "(doc.idx > 1 and doc.status == 'Open') or doc.reference_type == 'Role'",
    )

    @classmethod
    def setUpClass(cls):
        cls.names = []
        rows = (
            ("Open", 1, None, None), ("Open", 2, "User", "2026-01-15"), ("Closed", 3, "Role", "2026-02-01"),
            ("Closed", 2, None, "2026-03-10"), ("Open", 3, "Role", None),
        )
        for status, idx, reference_type, date in rows:
            todo = frappe.get_doc({
                "doctype": "ToDo", "description": "lock condition parity", "status": status,
                "reference_type": reference_type, "date": date,
                "reference_name": {"User": "Administrator", "Role": "System Manager"}.get(reference_type),
            }).insert(ignore_permissions=True)
            frappe.db.set_value("ToDo", todo.name, "idx", idx)
            cls.names.append(todo.name)

    @classmethod
    def tearDownClass(cls):
        for name in cls.names:
            frappe.delete_doc("ToDo", name, force=True, ignore_permissions=True)

    def test_sql_and_document_agree(self):
        columns = set(frappe.get_meta("ToDo").get_valid_columns())
        for code in self.CONDITIONS:
            tree = parse(code, columns)
            in_sql = set(frappe.db.sql_list(
                "select name from `tabToDo` where name in %s and {0}".format(to_sql(tree, "ToDo")),
                (tuple(self.names),)))
            by_doc = {name for name in self.names if holds(tree, frappe.get_doc("ToDo", name))}
            self.assertEqual(in_sql, by_doc, code)


class TestConvertLockConditions(TestLockConditionParity):
    """The patch keeps the meaning of the old text, and a second run changes nothing."""

    LEGACY = (
        ("idx != 2", "`tabToDo`.`idx` != '2'"),
        ("idx = 2 AND status = 'Open'", "`tabToDo`.`idx` = '2' AND `tabToDo`.`status` = 'Open'"),
        ("reference_type != 'User'", "`tabToDo`.`reference_type` != 'User'"),
        ("reference_type is None AND idx > 1", "`tabToDo`.`reference_type` IS NULL AND `tabToDo`.`idx` > '1'"),
        ("status = 'Closed' and idx < 3", "`tabToDo`.`status` = 'Closed' AND `tabToDo`.`idx` < '3'"),
    )

    def test_converted_condition_selects_the_same_rows(self):
        columns = set(frappe.get_meta("ToDo").get_valid_columns())
        for legacy, old_sql in self.LEGACY:
            converted = convert("ToDo", legacy)
            self.assertTrue(converted, legacy)
            old_rows = set(frappe.db.sql_list(
                "select name from `tabToDo` where name in %s and {0}".format(old_sql), (tuple(self.names),)))
            new_rows = set(frappe.db.sql_list(
                "select name from `tabToDo` where name in %s and {0}".format(to_sql(parse(converted, columns), "ToDo")),
                (tuple(self.names),)))
            self.assertEqual(old_rows, new_rows, legacy)

    def test_converted_text_is_not_converted_again(self):
        converted = convert("ToDo", "idx != 2 AND status = 'Open'")
        self.assertEqual(converted, 'doc.idx is not None and doc.idx != 2 and doc.status == "Open"')
        self.assertTrue(get_tree(converted))

    def test_unconvertible_text_returns_none(self):
        self.assertIsNone(convert("ToDo", "idx != 2 OR status = 'Open'"))
        self.assertIsNone(convert("ToDo", "no_such_field = 1"))


class TestTransactionLockIntegration(unittest.TestCase):
    """
    DB-backed tests for is_locked()/has_permission() against Rohit Settings.
    Mirrors the setUp/tearDown-with-rollback pattern used elsewhere in this
    app's test suite (see test_rohit_common_utils.py).
    """

    @classmethod
    def setUpClass(cls):
        if not frappe.db.exists("Role", TEST_ROLE):
            frappe.get_doc({"doctype": "Role", "role_name": TEST_ROLE}).insert(
                ignore_permissions=True
            )
        if not frappe.db.exists("User", TEST_USER):
            frappe.get_doc(
                {
                    "doctype": "User",
                    "email": TEST_USER,
                    "first_name": "Transaction Lock Test",
                    "mobile_no": "9999999999",
                    "send_welcome_email": 0,
                    "roles": [{"role": TEST_ROLE}],
                }
            ).insert(ignore_permissions=True)

    def setUp(self):
        self.settings = frappe.get_single("Rohit Settings")
        self._original_locked_doctypes = [d.as_dict() for d in self.settings.locked_doctypes]
        self._original_bypass_role = self.settings.transaction_lock_bypass_role
        self.settings.set("locked_doctypes", [])
        self.settings.transaction_lock_bypass_role = TEST_ROLE
        self.settings.append(
            "locked_doctypes",
            {
                "document_type": "Sales Invoice",
                "days_to_keep": 30,
                "doctype_conditions": "doc.outstanding_amount != 0",
            },
        )
        self.settings.save(ignore_permissions=True)
        frappe.clear_cache(doctype="Rohit Settings")

    def tearDown(self):
        self.settings = frappe.get_single("Rohit Settings")
        self.settings.set("locked_doctypes", self._original_locked_doctypes)
        self.settings.transaction_lock_bypass_role = self._original_bypass_role
        self.settings.save(ignore_permissions=True)
        frappe.clear_cache(doctype="Rohit Settings")

    def test_get_lock_row_matches_configured_doctype(self):
        row = get_lock_row("Sales Invoice")
        self.assertIsNotNone(row)
        self.assertEqual(row.days_to_keep, 30)

    def test_get_lock_row_none_for_unconfigured_doctype(self):
        self.assertIsNone(get_lock_row("Purchase Order"))

    def test_is_locked_true_when_old_and_paid(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "posting_date": add_days(nowdate(), -60),
                "outstanding_amount": 0,
            }
        )
        self.assertTrue(is_locked(doc))

    def test_is_locked_false_within_retention_window(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "posting_date": add_days(nowdate(), -5),
                "outstanding_amount": 0,
            }
        )
        self.assertFalse(is_locked(doc))

    def test_is_locked_false_when_unpaid_exception_holds(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "posting_date": add_days(nowdate(), -60),
                "outstanding_amount": 500,
            }
        )
        self.assertFalse(is_locked(doc))

    def test_is_locked_false_for_doctype_with_no_lock_row(self):
        doc = frappe._dict(
            {
                "doctype": "Purchase Order",
                "transaction_date": add_days(nowdate(), -9999),
            }
        )
        self.assertFalse(is_locked(doc))

    def test_has_bypass_role_true_for_configured_role(self):
        self.assertTrue(has_bypass_role(TEST_USER))

    def test_has_bypass_role_false_without_role(self):
        self.assertFalse(has_bypass_role("Guest"))

    def test_is_admin_exempt(self):
        self.assertTrue(is_admin_exempt("Administrator"))
        self.assertFalse(is_admin_exempt(TEST_USER))

    def test_has_permission_none_for_admin(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "name": "TEST-SINV-LOCK-1",
                "posting_date": add_days(nowdate(), -60),
                "outstanding_amount": 0,
            }
        )
        self.assertIsNone(has_permission(doc, ptype="read", user="Administrator"))

    def test_has_permission_false_when_locked_and_no_bypass(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "name": "TEST-SINV-LOCK-2",
                "posting_date": add_days(nowdate(), -60),
                "outstanding_amount": 0,
            }
        )
        self.assertFalse(has_permission(doc, ptype="read", user="Guest"))

    def test_has_permission_none_when_not_locked(self):
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "name": "TEST-SINV-LOCK-3",
                "posting_date": add_days(nowdate(), -5),
                "outstanding_amount": 0,
            }
        )
        self.assertIsNone(has_permission(doc, ptype="read", user="Guest"))

    def test_has_permission_logs_bypass_access(self):
        # Transaction Lock Access Log.reference_name is a Dynamic Link, which
        # validates that the referenced document actually exists - use a
        # real Sales Invoice rather than a synthetic name.
        real_invoice_name = frappe.db.get_value("Sales Invoice", {}, "name")
        if not real_invoice_name:
            self.skipTest("No Sales Invoice exists on this site to reference")

        frappe.db.delete(
            "Transaction Lock Access Log",
            {"reference_doctype": "Sales Invoice", "reference_name": real_invoice_name},
        )
        doc = frappe._dict(
            {
                "doctype": "Sales Invoice",
                "name": real_invoice_name,
                "posting_date": add_days(nowdate(), -60),
                "outstanding_amount": 0,
            }
        )
        frappe.flags.transaction_lock_logged = None
        result = has_permission(doc, ptype="read", user=TEST_USER)
        self.assertIsNone(result)
        log_filters = {
            "user": TEST_USER,
            "reference_doctype": "Sales Invoice",
            "reference_name": real_invoice_name,
        }
        self.assertTrue(frappe.db.exists("Transaction Lock Access Log", log_filters))

        # A form load runs many checks: the same request writes no more rows
        has_permission(doc, ptype="read", user=TEST_USER)
        has_permission(doc, ptype="write", user=TEST_USER)
        # A new request on the same day also writes no more rows
        frappe.flags.transaction_lock_logged = None
        has_permission(doc, ptype="read", user=TEST_USER)
        self.assertEqual(frappe.db.count("Transaction Lock Access Log", log_filters), 1)
        frappe.db.delete(
            "Transaction Lock Access Log",
            {"reference_doctype": "Sales Invoice", "reference_name": real_invoice_name},
        )
