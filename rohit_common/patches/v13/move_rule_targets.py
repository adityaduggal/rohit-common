# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Copies the single Document Type or Folder of each File Attachment Rule into the new target
tables (#43). Approvals stay, because the targets do not change. A second run changes nothing.
"""
from __future__ import unicode_literals

import frappe

from rohit_common.utils.file_rules import RULE, TARGET_TABLES, clear_rule_cache, get_target_kind

OLD_COLUMNS = ("document_type", "folder")


def execute():
	# v13 runs patches before the schema sync
	for doctype in ("file_attachment_rule_spec", "file_attachment_rule_doctype",
			"file_attachment_rule_folder", "file_attachment_rule"):
		frappe.reload_doc("rohit_common", "doctype", doctype)
	# The old columns stay in the database after the fields are removed
	if all(frappe.db.has_column(RULE, column) for column in OLD_COLUMNS):
		copy_targets(frappe.db.sql(
			"SELECT name, apply_to, document_type, folder FROM `tabFile Attachment Rule`", as_dict=True))
	_warn_naming_rules()
	clear_rule_cache()


def copy_targets(rules):
	"""`rules` are rows with name, apply_to and the old columns. A rule with a target is skipped."""
	for rule in rules:
		kind = get_target_kind(rule)
		child, fieldname, key = TARGET_TABLES[kind]
		target = rule.get(key)
		row = {"parent": rule.name, "parenttype": RULE, "parentfield": fieldname}
		if not target or frappe.db.exists(child, row):
			continue
		row.update({"doctype": child, "idx": 1, key: target})
		# db_insert: an old rule must move also if it no longer passes validation
		frappe.get_doc(row).db_insert()
		frappe.db.set_value(RULE, rule.name, "applies_to", target, update_modified=False)
		frappe.clear_document_cache(RULE, rule.name)


def _warn_naming_rules():
	"""A condition on a removed field never matches, so a new rule gets a name of another series."""
	naming_rules = frappe.get_all("Document Naming Rule", filters={"document_type": RULE}, pluck="name")
	if not naming_rules:
		return
	for row in frappe.get_all(
			"Document Naming Rule Condition",
			filters={"parent": ["in", naming_rules], "field": ["in", OLD_COLUMNS]},
			fields=["parent", "field"]):
		message = ("Document Naming Rule {0} uses the removed field {1} of {2}. "
			"Change its condition to applies_to.").format(row.parent, row.field, RULE)
		print("WARNING: " + message)
		frappe.log_error(message, "Attachment Rule Naming Rule")
