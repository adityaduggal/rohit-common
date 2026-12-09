# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""Finds the File Attachment Rule of a document or a File, and runs its conditions (#30)."""
from __future__ import unicode_literals

import re

import frappe
from frappe import _
from frappe.utils import cstr, escape_html, get_link_to_form, getdate

from rohit_common.utils.guide_utils import guide_link

RULE = "File Attachment Rule"
SPEC = "File Attachment Rule Spec"
CACHE_KEY = "file_attachment_rules"
CONDITION_SECTION = "how-to-write-python-conditions"
# {kind: (child DocType, table field of the rule, link field of the child)}
TARGET_TABLES = {
	"DocType": ("File Attachment Rule DocType", "document_types", "document_type"),
	"Folder": ("File Attachment Rule Folder", "folders", "folder"),
}


def get_target_kind(rule):
	return "Folder" if rule.apply_to == "Folder" else "DocType"


def get_targets(rule):
	"""The DocTypes or folders of a rule document, without duplicates."""
	_child, fieldname, key = TARGET_TABLES[get_target_kind(rule)]
	return list(dict.fromkeys(row.get(key) for row in rule.get(fieldname) or [] if row.get(key)))


def find_rules_with_targets(kind, targets):
	"""The names of the rules, also disabled ones, that have one of the DocTypes or folders."""
	if not targets:
		return set()
	child, fieldname, key = TARGET_TABLES[kind]
	return set(frappe.get_all(child, filters={"parenttype": RULE, "parentfield": fieldname,
		key: ["in", list(targets)]}, pluck="parent"))


def get_matching_rule(doc):
	"""Returns the first enabled DocType rule that applies to doc, highest priority first."""
	for rule_name in _get_rule_map()["DocType"].get(doc.doctype, []):
		rule = frappe.get_cached_doc(RULE, rule_name)
		if _applies(rule, doc):
			return rule
	return None


def get_folder_rule(file_doc):
	"""Returns the rule of the deepest folder that applies to a File with no linked document."""
	folder_rules = _get_rule_map()["Folder"]
	if not folder_rules or not file_doc.folder:
		return None
	parts = file_doc.folder.split("/")
	for depth in range(len(parts), 0, -1):
		folder = "/".join(parts[:depth])
		for rule_name, include_subfolders in folder_rules.get(folder, []):
			if folder != file_doc.folder and not include_subfolders:
				continue
			rule = frappe.get_cached_doc(RULE, rule_name)
			if _applies(rule, file_doc):
				return rule
	return None


def get_attached_rule(doctype, name):
	"""
	Returns (rule, document) for the document that a File is attached to. A new form attaches
	files before the document exists: then the document is None, and only a rule without a
	condition can apply.
	"""
	rule_names = _get_rule_map()["DocType"].get(doctype)
	if not (name and rule_names):
		return None, None
	if frappe.db.exists(doctype, name):
		doc = frappe.get_doc(doctype, name)
		return get_matching_rule(doc), doc
	for rule_name in rule_names:
		rule = frappe.get_cached_doc(RULE, rule_name)
		if not rule.condition and _applies(rule, frappe._dict()):
			return rule, None
	return None, None


def get_file_rule(file_doc):
	"""
	Returns (rule, subject) for a File. The subject is what name patterns read: the linked
	document, or the File itself for a folder rule.
	"""
	if file_doc.attached_to_doctype:
		return get_attached_rule(file_doc.attached_to_doctype, file_doc.attached_to_name)
	rule = get_folder_rule(file_doc)
	return rule, get_condition_values(file_doc) if rule else None


def get_condition_values(doc):
	"""The dict that conditions read as `doc`. A dict cannot call document methods."""
	values = doc.as_dict()
	if doc.doctype == "File":
		# A new File gets file_name and is_private from file_url only later (#28)
		url = cstr(doc.get("file_url"))
		values.file_name = values.get("file_name") or url.split("/")[-1] or None
		values.is_private = 1 if url.startswith("/private/") else values.get("is_private")
	return values


def evaluate_condition(rule, fieldname, doc, file=None):
	"""A Deletion Condition also reads `file`, the row of the File."""
	code = rule.get(fieldname).strip()
	values = get_condition_values(doc)
	names = {"doc": values}
	if file is not None:
		names["file"] = file
	try:
		return bool(frappe.safe_eval(code, None, names))
	except Exception as error:
		reason = _("It failed for {0} {1}. {2}").format(
			doc.doctype, escape_html(cstr(doc.get("name"))),
			explain_condition_error(code, error, values))
		throw_condition_error(
			"{0}, {1}".format(get_rule_label(rule), rule.meta.get_label(fieldname)), code, reason)


def throw_condition_error(label, code, reason, error=None, title=None):
	"""`reason` must be safe HTML."""
	shown = escape_html(code)
	if isinstance(error, SyntaxError) and error.offset and "\n" not in code:
		shown += "\n" + " " * (error.offset - 1) + "^"
	frappe.throw(
		"{0}<pre>{1}</pre>{2}{3}".format(
			escape_html(label), shown, reason,
			guide_link(CONDITION_SECTION, _("How to write conditions"))),
		title=title or _("Wrong Attachment Rule Condition"))


def explain_condition_error(code, error, fieldnames):
	"""Says what to change, as safe HTML."""
	if isinstance(error, SyntaxError):
		# A single "=" is not part of ==, !=, <= or >=
		if re.search(r"(?<![=!<>])=(?!=)", code):
			return _("Use == to compare, for example {0}.").format("doc.docstatus == 2")
		if re.search(r"\b(AND|OR|NOT)\b", code):
			return _("Use lower case: and, or, not.")
		return escape_html(_("Python cannot read it: {0}.").format(error.msg or error))
	if isinstance(error, NameError):
		missing = re.search(r"'(\w+)'", cstr(error))
		name = missing.group(1) if missing else ""
		if name in fieldnames:
			return _("Write {0}, not {1}.").format("doc." + name, name)
		return escape_html(_("{0} is not available. A condition can use doc, int, float and round. A Deletion Condition can also use file.").format(
			name or error))
	return escape_html(cstr(error))


def get_rule_label(rule):
	"""For example: FAR-001 (Drawing Files)"""
	return "{0} ({1})".format(rule.name, rule.title)


def get_rule_link(rule):
	"""The label as safe HTML. It is a link for a user who can read the rule."""
	label = escape_html(get_rule_label(rule))
	if not frappe.has_permission(RULE, "read"):
		return label
	return get_link_to_form(RULE, rule.name, label)


def get_rule_advice(rule, doctype):
	"""Says how to get a rule that accepts the file, as safe HTML. Folder rules get no advice."""
	if rule.apply_to == "Folder":
		return ""
	if frappe.has_permission(RULE, "create"):
		new_rule = get_link_to_form(RULE, "new-file-attachment-rule-1", _("make a new rule"))
		advice = _("If this rule is wrong for this document, change it or {0}.").format(new_rule)
	else:
		advice = _("If this rule is wrong for this document, ask a System Manager to change it or "
			"to make a new rule.")
	if frappe.get_meta(doctype).is_submittable:
		advice += " " + _("You cannot submit the document until its files meet a rule.")
	return "<p>{0}</p>".format(advice)


def clear_rule_cache():
	frappe.cache().delete_value(CACHE_KEY)


def get_privacy_map():
	"""{"DocType": {doctype: [row]}, "Folder": {folder: [row]}} of the privacy rows."""
	# An old cache entry has no privacy rows
	return _get_rule_map().get("Privacy") or {"DocType": {}, "Folder": {}}


def _get_rule_map():
	return frappe.cache().get_value(CACHE_KEY, generator=_load_rule_map)


def _load_rule_map():
	rule_map = {"DocType": {}, "Folder": {}, "Privacy": {"DocType": {}, "Folder": {}}}
	if not _has_rule_table():
		return rule_map
	rules = frappe.get_all(
		RULE, filters={"enabled": 1},
		fields=["name", "apply_to", "include_subfolders", "priority"],
		order_by="priority desc, name asc")
	targets = _load_targets([row.name for row in rules])
	for row in rules:
		for target in targets[get_target_kind(row)].get(row.name, []):
			if row.apply_to == "Folder":
				rule_map["Folder"].setdefault(target, []).append((row.name, row.include_subfolders))
			else:
				rule_map["DocType"].setdefault(target, []).append(row.name)
	_add_privacy_rows(rule_map["Privacy"], {row.name: row for row in rules}, targets)
	return rule_map


def _load_targets(rule_names):
	"""{kind: {rule name: [DocType or folder]}}"""
	targets = {kind: {} for kind in TARGET_TABLES}
	if not rule_names:
		return targets
	for kind, (child, fieldname, key) in TARGET_TABLES.items():
		for row in frappe.get_all(
				child, filters={"parenttype": RULE, "parentfield": fieldname, "parent": ["in", rule_names]},
				fields=["parent", key], order_by="parent, idx"):
			targets[kind].setdefault(row.parent, []).append(row.get(key))
	return targets


def _add_privacy_rows(privacy_map, rules, targets):
	# file_privacy imports this module
	from rohit_common.utils.file_privacy import ANY, parse_extensions

	if not (rules and frappe.db.has_column(SPEC, "privacy")):
		return
	for spec in frappe.get_all(
			SPEC, filters={"parenttype": RULE, "parent": ["in", list(rules)],
				"privacy": ["not in", ["", ANY]]},
			fields=["parent", "idx", "privacy", "allowed_extensions"], order_by="parent, idx"):
		rule = rules[spec.parent]
		kind = get_target_kind(rule)
		for target in targets[kind].get(rule.name, []):
			privacy_map[kind].setdefault(target, []).append(frappe._dict(
				rule=rule.name, idx=spec.idx, privacy=spec.privacy, priority=rule.priority or 0,
				extensions=parse_extensions(spec.allowed_extensions),
				folder=target if kind == "Folder" else None,
				include_subfolders=rule.include_subfolders))


def _has_rule_table():
	# Hooks also run during migrate, before the schema is up to date
	return frappe.db.table_exists(RULE) and frappe.db.has_column(RULE, "apply_to") \
		and all(frappe.db.table_exists(child) for child, _field, _key in TARGET_TABLES.values())


def _applies(rule, doc):
	if rule.valid_from and getdate(doc.get("creation")) < getdate(rule.valid_from):
		return False
	return not rule.condition or evaluate_condition(rule, "condition", doc)
