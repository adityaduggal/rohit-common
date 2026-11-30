# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import frappe
from frappe.tests.utils import FrappeTestCase

from rohit_common.patches.v13.move_file_settings_to_rules import TITLE, create_rules, to_python_condition
from rohit_common.utils.file_rules import RULE, clear_rule_cache, find_rules_with_targets


class TestMoveFileSettingsToRules(FrappeTestCase):
	def setUp(self):
		# Rolled back after the test
		frappe.db.delete(RULE, {"title": TITLE})

	def tearDown(self):
		frappe.db.rollback()
		clear_rule_cache()

	def test_conditions_convert_to_python(self):
		self.assertEqual(to_python_condition("ToDo", "status = 'Closed'"), 'doc.status == "Closed"')
		self.assertEqual(
			to_python_condition("ToDo", "status != 'Open' AND docstatus = 1"),
			'(doc.status is not None and doc.status.lower().rstrip() != "open") and (doc.docstatus == 1)')
		self.assertEqual(to_python_condition("ToDo", "reference_name is None"),
			"doc.reference_name is None")

	def test_unsafe_conditions_do_not_convert(self):
		for condition in ("no_field = 1", "date < '2026-01-01'", "status = None", "status > 'A'",
				"docstatus = 'one'", "DROP TABLE tabUser"):
			self.assertIsNone(to_python_condition("ToDo", condition), condition)

	def test_creates_rules_once(self):
		rows = [frappe._dict(document_type="ToDo", days_to_keep=90, doctype_conditions="status = 'Closed'")]
		create_rules(["System Manager"], ["ToDo"], rows)
		create_rules(["System Manager"], ["ToDo"], rows)
		self.assertEqual(frappe.db.count(RULE, {"title": TITLE}), 2)
		rule = self._todo_rule()
		self.assertEqual((rule.allow_public, rule.delete_after_days), (1, 90))
		self.assertEqual(rule.deletion_condition, 'doc.status == "Closed"')
		self.assertEqual([row.role for row in rule.roles], ["System Manager"])

	def test_unsafe_condition_creates_no_deletion(self):
		rows = [frappe._dict(document_type="ToDo", days_to_keep=90, doctype_conditions="no_field = 1")]
		create_rules([], [], rows)
		self.assertEqual(self._todo_rule().delete_after_days, 0)

	def _todo_rule(self):
		migrated = frappe.get_all(RULE, filters={"title": TITLE}, pluck="name")
		name = find_rules_with_targets("DocType", ["ToDo"]).intersection(migrated).pop()
		return frappe.get_doc(RULE, name)
