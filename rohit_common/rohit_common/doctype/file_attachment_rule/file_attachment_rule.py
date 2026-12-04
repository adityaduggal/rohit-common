# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import ast
import json
import re

import frappe
from frappe import _
from frappe.core.doctype.file.file import get_max_file_size
from frappe.model import default_fields
from frappe.model.document import Document
from frappe.utils import cint, escape_html

from rohit_common.utils.file_checks import PLACEHOLDER_RE
from rohit_common.utils.file_privacy import (
	CONFLICT_SECTION, PRIVATE_ONLY, PUBLIC_ONLY, describe_equal_conflict, find_conflicts, get_overlap,
	get_warnings, has_public_only, parse_extensions)
from rohit_common.utils.file_rules import (
	TARGET_TABLES, clear_rule_cache, explain_condition_error, find_rules_with_targets,
	get_target_kind, get_targets, throw_condition_error)
from rohit_common.utils.guide_utils import guide_link
from rohit_common.utils.rule_deletion import has_matching_change, protect_state, reset_approvals

MIN_DAYS_TO_KEEP = 30
TITLE_RE = re.compile(r"^[A-Za-z0-9 _-]{3,50}$")


class FileAttachmentRule(Document):
	def __setup__(self):
		# The browser sends no key for a table without rows
		for df in self.meta.get_table_fields():
			if self.get(df.fieldname) is None:
				self.set(df.fieldname, [])

	def before_naming(self):
		# A Document Naming Rule condition can read applies_to
		self.set_applies_to()

	def validate(self):
		self.validate_target()
		self.validate_title()
		self.validate_sizes()
		self.validate_specs()
		self.validate_privacy()
		self.validate_references()
		self.validate_deletion()
		for fieldname in ("condition", "deletion_condition"):
			self.validate_condition(fieldname)
		protect_state(self)

	def on_update(self):
		clear_rule_cache()
		if has_matching_change(self):
			reset_approvals(self)
		warnings = get_warnings(self)
		if warnings:
			frappe.msgprint("<br>".join(warnings), title=_("Privacy Conflict"), indicator="orange")

	def after_delete(self):
		clear_rule_cache()
		reset_approvals(self)

	def validate_target(self):
		kind = get_target_kind(self)
		for other_kind, (_child, fieldname, _key) in TARGET_TABLES.items():
			if other_kind != kind:
				self.set(fieldname, [])
		self.remove_duplicate_targets()
		if kind == "Folder":
			self.validate_folders()
		else:
			self.validate_document_types()
		self.set_applies_to()

	def remove_duplicate_targets(self):
		_child, fieldname, key = TARGET_TABLES[get_target_kind(self)]
		targets = get_targets(self)
		self.set(fieldname, [])
		for target in targets:
			self.append(fieldname, {key: target})

	def set_applies_to(self):
		self.applies_to = ", ".join(get_targets(self))

	def validate_folders(self):
		folders = get_targets(self)
		if not folders:
			frappe.throw(_("Select a folder in Folders."), title=_("Wrong Folder"))
		for folder in folders:
			if not frappe.db.get_value("File", folder, "is_folder"):
				frappe.throw(_("{0} in Folders is not a folder.").format(escape_html(folder)),
					title=_("Wrong Folder"))
			parent = next((other for other in folders if folder.startswith(other + "/")), None)
			if parent and self.include_subfolders:
				frappe.throw(
					_("Folder {0} is inside folder {1}. Include Subfolders already covers it.").format(
						escape_html(folder), escape_html(parent)), title=_("Wrong Folder"))

	def validate_document_types(self):
		doctypes = get_targets(self)
		if not doctypes:
			frappe.throw(_("Document Types is mandatory."), title=_("Wrong Document Type"))
		for doctype in doctypes:
			if frappe.get_meta(doctype).istable or doctype in ("File", self.doctype):
				frappe.throw(
					_("Document Type {0} cannot have attachment rules. Child tables, File and File "
						"Attachment Rule are not allowed. Use a folder rule for files in folders.").format(
							doctype),
					title=_("Wrong Document Type"))

	def validate_title(self):
		self.title = " ".join((self.title or "").split())
		if not TITLE_RE.match(self.title):
			frappe.throw(
				_("Title {0} must have 3 to 50 characters: letters, digits, spaces, - and _.").format(
					escape_html(self.title)),
				title=_("Wrong Title"))
		targets = get_targets(self)
		same_title = frappe.get_all(
			self.doctype, filters={"title": self.title, "name": ["!=", self.name]}, pluck="name")
		others = find_rules_with_targets(get_target_kind(self), targets).intersection(same_title)
		if not others:
			return
		other = sorted(others)[0]
		shared = set(get_targets(frappe.get_doc(self.doctype, other))).intersection(targets)
		frappe.throw(
			_("{0} already has the Title {1} for {2}.").format(
				other, self.title, escape_html(", ".join(sorted(shared)))),
			title=_("Duplicate Title"))

	def validate_sizes(self):
		site_limit = get_max_file_size()
		rows = [(_("Max File Size"), self.max_file_size)]
		rows += [(_("Row {0}: Max File Size").format(row.idx), row.max_file_size) for row in self.specs]
		for label, size in rows:
			if not 0 <= cint(size) <= site_limit:
				frappe.throw(
					_("{0} {1} must be from 0 to the site limit of {2} bytes.").format(
						label, size, site_limit),
					title=_("Wrong File Size"))

	def validate_specs(self):
		field_sets = self.get_field_sets()
		is_folder = self.apply_to == "Folder"
		if is_folder:
			# A new File has no name yet
			field_sets["File"].discard("name")
		for row in self.specs:
			pattern = row.name_pattern or ""
			# The DocTypes that lack a field of the pattern
			lacking = [doctype for doctype, fieldnames in field_sets.items()
				if set(PLACEHOLDER_RE.findall(pattern)) - fieldnames]
			leftover = PLACEHOLDER_RE.sub("", pattern)
			if row.pattern_is_regex:
				self.validate_regex(row)
				# Braces belong to the regular expression
				leftover = ""
			if lacking or "{" in leftover or "}" in leftover:
				frappe.throw(
					_("Row {0}: Name Pattern {1} must use only {{fieldname}} of {2}.").format(
						row.idx, escape_html(pattern), ", ".join(lacking or field_sets)),
					title=_("Wrong Name Pattern"))
			if is_folder and (row.min_count or row.max_count):
				frappe.throw(
					_("Row {0}: Min Count and Max Count are not used for folders.").format(row.idx),
					title=_("Wrong File Count"))
			if cint(row.min_count) < 0 or cint(row.max_count) < 0 or (
					cint(row.max_count) and cint(row.min_count) > cint(row.max_count)):
				frappe.throw(
					_("Row {0}: Min Count {1} and Max Count {2} are not a valid range.").format(
						row.idx, row.min_count, row.max_count),
					title=_("Wrong File Count"))

	def validate_regex(self, row):
		try:
			if not row.name_pattern:
				raise re.error(_("Name Pattern is empty"))
			re.compile(PLACEHOLDER_RE.sub("x", row.name_pattern))
		except re.error as error:
			frappe.throw(
				_("Row {0}: Name Pattern {1} is not a regular expression: {2}.").format(
					row.idx, escape_html(row.name_pattern or ""), escape_html(str(error)))
				+ guide_link("allowed-files-specs"),
				title=_("Wrong Name Pattern"))

	def validate_privacy(self):
		for row in self.specs:
			if row.privacy != PUBLIC_ONLY:
				continue
			if not (parse_extensions(row.allowed_extensions) and self.allow_public and self.roles):
				frappe.throw(
					_("Row {0}: Public Only needs Allowed Extensions (* for all), Allow Public Files "
						"and at least one role.").format(row.idx) + guide_link("public-only-reject-private-files"),
					title=_("Wrong Privacy"))
		self.validate_own_privacy()
		equal = [conflict for conflict in find_conflicts(self) if conflict.equal]
		if equal:
			frappe.throw(
				_("Give one rule a higher priority.") + "<br>"
				+ "<br>".join(describe_equal_conflict(conflict) for conflict in equal)
				+ guide_link(CONFLICT_SECTION),
				title=_("Privacy Conflict"))

	def validate_own_privacy(self):
		rows = {privacy: [parse_extensions(row.allowed_extensions) for row in self.specs
			if row.privacy == privacy] for privacy in (PUBLIC_ONLY, PRIVATE_ONLY)}
		for public in rows[PUBLIC_ONLY]:
			for private in rows[PRIVATE_ONLY]:
				if get_overlap(public, private):
					frappe.throw(
						_("One rule cannot have Public Only and Private Only for the same extension.")
						+ guide_link(CONFLICT_SECTION),
						title=_("Privacy Conflict"))

	def validate_references(self):
		if self.apply_to == "Folder":
			self.allow_referenced_files = 0
		if not self.allow_referenced_files:
			self.set("referenced_doctypes", [])
		elif not self.referenced_doctypes:
			frappe.throw(_("Select at least one DocType in Referenced From."),
				title=_("Missing Referenced From"))

	def validate_deletion(self):
		days = cint(self.delete_after_days)
		if days and days < MIN_DAYS_TO_KEEP:
			frappe.throw(
				_("Delete After Days must be 0 or at least {0}, not {1}.").format(MIN_DAYS_TO_KEEP, days),
				title=_("Wrong Delete After Days"))
		if self.deletion_condition and not days and not has_public_only(self):
			frappe.throw(_("Set Delete After Days to use a Deletion Condition."),
				title=_("Wrong Delete After Days"))

	def validate_condition(self, fieldname):
		"""Stops a condition that can never work. A typo would silently never match."""
		code = (self.get(fieldname) or "").strip()
		if not code:
			return
		label = self.meta.get_label(fieldname)
		field_sets = self.get_field_sets()
		# Only a Deletion Condition reads `file`
		file_fields = _get_fieldnames("File") if fieldname == "deletion_condition" else None
		# Only for the hints of an error
		fieldnames = set().union(*field_sets.values())
		try:
			tree = ast.parse(code, mode="eval")
		except SyntaxError as error:
			throw_condition_error(label, code, explain_condition_error(code, error, fieldnames), error)
		for node in ast.walk(tree):
			_check_dict_method(label, code, node, "doc")
			_check_fields(label, code, node, "doc", field_sets)
			if file_fields:
				_check_dict_method(label, code, node, "file")
				_check_fields(label, code, node, "file", {"File": file_fields})
		for doctype in field_sets:
			_try_condition(label, code, doctype, fieldnames, with_file=bool(file_fields))

	def get_subject_doctypes(self):
		"""The DocTypes that conditions and name patterns read."""
		return ["File"] if self.apply_to == "Folder" else get_targets(self)

	def get_field_sets(self):
		"""{DocType: fieldnames} of the subject DocTypes."""
		return {doctype: _get_fieldnames(doctype) for doctype in self.get_subject_doctypes()}


@frappe.whitelist()
def get_conflict_warnings(doc):
	"""For the confirmation before a save. `doc` is the unsaved rule as JSON."""
	frappe.only_for("System Manager")
	return get_warnings(frappe.get_doc(json.loads(doc)))


def _get_fieldnames(doctype):
	return {df.fieldname for df in frappe.get_meta(doctype).fields} | set(default_fields) \
		| {"amended_from"}


def _check_dict_method(label, code, node, variable):
	"""`doc.items` is the dict method, not the field."""
	if _is_attribute_of(node, variable) and node.attr != "get" and hasattr(dict, node.attr):
		throw_condition_error(
			label, code, _('Use {0}.get("{1}"), not {0}.{1}.').format(variable, node.attr))


def _check_fields(label, code, node, variable, field_sets):
	used = _get_used_field(node, variable)
	for doctype, doctype_fields in field_sets.items():
		if used and used not in doctype_fields:
			throw_condition_error(label, code, escape_html(
				_("{0} has no field {1}.").format(doctype, used)))


def _try_condition(label, code, doctype, fieldnames, with_file=False):
	"""Runs the condition on an empty document of the DocType."""
	try:
		names = {"doc": frappe.new_doc(doctype).as_dict()}
		if with_file:
			names["file"] = frappe._dict(frappe.new_doc("File").as_dict(), file_size=0)
		frappe.safe_eval(code, None, names)
	except (SyntaxError, NameError) as error:
		throw_condition_error(label, code, explain_condition_error(code, error, fieldnames))
	except Exception:
		# An empty sample document can fail where a real one works, for example None > 3
		pass


def _get_used_field(node, variable):
	"""Returns the field in <variable>.<field> or <variable>.get("<field>")."""
	if _is_attribute_of(node, variable) and not hasattr(dict, node.attr):
		return node.attr
	if (isinstance(node, ast.Call) and _is_attribute_of(node.func, variable)
			and node.func.attr == "get" and node.args and isinstance(node.args[0], ast.Constant)):
		return node.args[0].value
	return None


def _is_attribute_of(node, variable):
	return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
		and node.value.id == variable)
