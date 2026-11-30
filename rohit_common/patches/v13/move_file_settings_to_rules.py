# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Moves the File Attachment Settings of Rohit Settings to File Attachment Rule (#31).
The old child rows stay in the database. A second run changes nothing.
"""
from __future__ import unicode_literals

import json

import frappe
from frappe.model import default_fields

from rohit_common.rohit_common.validations.transaction_lock import _coerce_value, parse_conditions
from rohit_common.utils.file_rules import (
	RULE, TARGET_TABLES, clear_rule_cache, find_rules_with_targets)

TITLE = "Migrated Settings"
NUMBER_TYPES = ("Check", "Int", "Float", "Currency", "Percent")
TEXT_TYPES = ("Data", "Select", "Link", "Small Text", "Text", "Long Text", "Read Only", "Dynamic Link")


def execute():
	# v13 runs patches before the schema sync
	for doctype in ("file_attachment_rule_spec", "file_attachment_rule_doctype",
			"file_attachment_rule_folder", "file_attachment_rule"):
		frappe.reload_doc("rohit_common", "doctype", doctype)
	clear_rule_cache()
	create_rules(
		frappe.get_all("Has Role", filters=_rows_of("roles_allow_pub_att"), pluck="role"),
		frappe.get_all("Global Search DocType", filters=_rows_of("docs_with_pub_att"),
			pluck="document_type"),
		frappe.get_all("Global Search DocType", filters=_rows_of("auto_deletion_policy_for_files"),
			fields=["document_type", "days_to_keep", "doctype_conditions"]),
	)


def create_rules(roles, public_doctypes, deletion_rows):
	for doctype in sorted(set(public_doctypes) | {row.document_type for row in deletion_rows}):
		if not frappe.db.exists("DocType", doctype) or frappe.get_meta(doctype).istable \
				or doctype == "File":
			_warn("{0} cannot have a File Attachment Rule. Its settings are not moved.".format(doctype))
			continue
		values = {}
		if doctype in public_doctypes:
			values.update(_public_values(roles))
		values.update(_deletion_values(
			doctype, [row for row in deletion_rows if row.document_type == doctype]))
		_insert_rule(values, "DocType", doctype)
	# Files with no linked document could be public for these roles
	home = frappe.db.get_value("File", {"is_home_folder": 1})
	if roles and home:
		values = {"include_subfolders": 1}
		values.update(_public_values(roles))
		_insert_rule(values, "Folder", home)


def to_python_condition(doctype, condition):
	"""
	Converts "field op value AND ..." to a Python condition. Returns None if the result could
	delete other files than the SQL condition did.
	"""
	parsed = parse_conditions(condition)
	if not parsed:
		return None
	clauses = [_to_python_clause(frappe.get_meta(doctype), *clause) for clause in parsed]
	if not all(clauses):
		return None
	if len(clauses) == 1:
		return clauses[0]
	return " and ".join("({0})".format(clause) for clause in clauses)


def _to_python_clause(meta, fieldname, operator, raw_value):
	field = meta.get_field(fieldname)
	if fieldname == "docstatus":
		fieldtype = "Int"
	elif fieldname in ("name", "owner", "modified_by") and fieldname in default_fields:
		fieldtype = "Data"
	else:
		fieldtype = field.fieldtype if field else None
	# doc.items and the like are dict methods in a condition
	if fieldtype not in NUMBER_TYPES + TEXT_TYPES or hasattr(dict, fieldname):
		return None
	attribute = "doc." + fieldname
	if operator == "is":
		return attribute + " is None"
	value = _coerce_value(raw_value)
	if fieldtype in NUMBER_TYPES:
		if not isinstance(value, (int, float)):
			return None
		literal = repr(value)
	else:
		if not isinstance(value, str) or operator in (">", "<"):
			return None
		literal = json.dumps(value)
	if operator == "=":
		return "{0} == {1}".format(attribute, literal)
	# SQL never matches an empty value, and compares text without case
	if operator == "!=" and fieldtype in TEXT_TYPES:
		return "{0} is not None and {0}.lower().rstrip() != {1}".format(
			attribute, json.dumps(value.lower().rstrip()))
	return "{0} is not None and {0} {1} {2}".format(attribute, operator, literal)


def _deletion_values(doctype, rows):
	if not rows:
		return {}
	days = {row.days_to_keep for row in rows}
	conditions = [to_python_condition(doctype, row.doctype_conditions)
		if row.doctype_conditions else "" for row in rows]
	if len(days) > 1 or None in conditions or (min(days) or 0) < 30:
		_warn("Auto deletion for {0} is NOT moved. Set it on the rule by hand: {1}".format(
			doctype, [(row.days_to_keep, row.doctype_conditions) for row in rows]))
		return {}
	# Rows add up, so one row with no condition covers all others
	condition = "" if "" in conditions else conditions[0]
	if "" not in conditions and len(conditions) > 1:
		condition = " or ".join("({0})".format(item) for item in conditions)
	return {"delete_after_days": days.pop(), "deletion_condition": condition}


def _public_values(roles):
	return {"allow_public": 1, "roles": [{"role": role} for role in roles]}


def _insert_rule(values, kind, target):
	migrated = frappe.get_all(RULE, filters={"title": TITLE}, pluck="name")
	if find_rules_with_targets(kind, [target]).intersection(migrated):
		return
	_child, fieldname, key = TARGET_TABLES[kind]
	values.update({"doctype": RULE, "title": TITLE, "enabled": 1, "priority": 0,
		"apply_to": kind, fieldname: [{key: target}]})
	rule = frappe.get_doc(values).insert(ignore_permissions=True)
	print("Created {0} {1} for {2}".format(RULE, rule.name, target))


def _rows_of(parentfield):
	return {"parent": "Rohit Settings", "parenttype": "Rohit Settings", "parentfield": parentfield}


def _warn(message):
	print("WARNING: " + message)
	frappe.log_error(message, "File Attachment Settings Not Moved")
