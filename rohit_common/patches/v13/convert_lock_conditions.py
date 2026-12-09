# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Converts the Doctype Conditions of Rohit Settings > Locked Doctypes from the old text
("outstanding_amount != 0 AND docstatus = 1") to doc.<field> conditions (#38).
A row that is already a doc.<field> condition stays as it is, so a second run changes nothing.
A row that cannot be converted stays as it is. Its document type then stays fully locked.
"""
from __future__ import unicode_literals

import json

import frappe

from rohit_common.rohit_common.validations.lock_condition import ConditionError, parse
from rohit_common.rohit_common.validations.transaction_lock import _coerce_value, parse_conditions

NUMBER_TYPES = ("Check", "Int", "Float", "Currency", "Percent")
CHILD = "Global Search DocType"


def execute():
	for row in frappe.get_all(CHILD, filters={"parent": "Rohit Settings", "parentfield": "locked_doctypes",
			"doctype_conditions": ["is", "set"]}, fields=["name", "document_type", "doctype_conditions"]):
		if _is_new_style(row.doctype_conditions):
			continue
		converted = convert(row.document_type, row.doctype_conditions)
		if not converted:
			print("Locked Doctypes: {0} condition is NOT converted. Rewrite it by hand: {1}".format(
				row.document_type, row.doctype_conditions))
			continue
		frappe.db.set_value(CHILD, row.name, "doctype_conditions", converted, update_modified=False)
	frappe.clear_document_cache("Rohit Settings", "Rohit Settings")
	frappe.clear_cache(doctype="Rohit Settings")


def convert(doctype, condition):
	"""Returns the doc.<field> condition for the old text, or None if the old text is not valid."""
	parsed = parse_conditions(condition)
	if not parsed or not frappe.db.exists("DocType", doctype):
		return None
	meta = frappe.get_meta(doctype)
	columns = set(meta.get_valid_columns())
	clauses = []
	for field, operator, raw_value in parsed:
		if field not in columns:
			return None
		clauses.append(_convert_clause(meta, field, operator, raw_value))
	converted = " and ".join(clauses)
	try:
		parse(converted, columns)
	except (SyntaxError, ConditionError):
		return None
	return converted


def _is_new_style(condition):
	try:
		parse(condition)
	except (SyntaxError, ConditionError):
		return False
	return True


def _convert_clause(meta, field, operator, raw_value):
	attribute = "doc." + field
	if operator == "is":
		return attribute + " is None"
	value = _coerce_value(raw_value)
	df = meta.get_field(field)
	# A text field compares with text, even if the old condition wrote a number
	if isinstance(value, (int, float)) and df and df.fieldtype not in NUMBER_TYPES:
		value = str(value)
	literal = json.dumps(value) if isinstance(value, str) else repr(value)
	if operator == "=":
		return "{0} == {1}".format(attribute, literal)
	if operator == "!=":
		# SQL never matched an empty value with !=, but Python does
		return "{0} is not None and {0} != {1}".format(attribute, literal)
	return "{0} {1} {2}".format(attribute, operator, literal)
