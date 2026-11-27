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
from rohit_common.utils.file_rules import clear_rule_cache, explain_condition_error, throw_condition_error
from rohit_common.utils.guide_utils import guide_link
from rohit_common.utils.rule_deletion import has_matching_change, protect_state, reset_approvals

MIN_DAYS_TO_KEEP = 30
TITLE_RE = re.compile(r"^[A-Za-z0-9 _-]{3,50}$")


class FileAttachmentRule(Document):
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
		if self.apply_to == "Folder":
			self.document_type = None
			if not (self.folder and frappe.db.get_value("File", self.folder, "is_folder")):
				frappe.throw(_("Select a folder in Folder."), title=_("Wrong Folder"))
			return
		self.folder = None
		if not self.document_type:
			frappe.throw(_("Document Type is mandatory."), title=_("Wrong Document Type"))
		if frappe.get_meta(self.document_type).istable or self.document_type in ("File", self.doctype):
			frappe.throw(
				_("Document Type {0} cannot have attachment rules. Child tables, File and File "
					"Attachment Rule are not allowed. Use a folder rule for files in folders.").format(self.document_type),
				title=_("Wrong Document Type"))

	def validate_title(self):
		self.title = " ".join((self.title or "").split())
		if not TITLE_RE.match(self.title):
			frappe.throw(
				_("Title {0} must have 3 to 50 characters: letters, digits, spaces, - and _.").format(
					escape_html(self.title)),
				title=_("Wrong Title"))
		target = "folder" if self.apply_to == "Folder" else "document_type"
		other = frappe.db.get_value(self.doctype, {
			"title": self.title, target: self.get(target), "name": ["!=", self.name]})
		if other:
			frappe.throw(
				_("{0} already has the Title {1} for {2}.").format(
					other, self.title, escape_html(self.get(target))),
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
		fieldnames = self.get_document_fields()
		is_folder = self.apply_to == "Folder"
		if is_folder:
			# A new File has no name yet
			fieldnames.discard("name")
		for row in self.specs:
			pattern = row.name_pattern or ""
			unknown = [name for name in PLACEHOLDER_RE.findall(pattern) if name not in fieldnames]
			leftover = PLACEHOLDER_RE.sub("", pattern)
			if row.pattern_is_regex:
				self.validate_regex(row)
				# Braces belong to the regular expression
				leftover = ""
			if unknown or "{" in leftover or "}" in leftover:
				frappe.throw(
					_("Row {0}: Name Pattern {1} must use only {{fieldname}} of {2}.").format(
						row.idx, escape_html(pattern), self.get_subject_doctype()),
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
		fieldnames = self.get_document_fields()
		try:
			tree = ast.parse(code, mode="eval")
		except SyntaxError as error:
			throw_condition_error(label, code, explain_condition_error(code, error, fieldnames), error)
		for node in ast.walk(tree):
			if _is_doc_attribute(node) and node.attr != "get" and hasattr(dict, node.attr):
				throw_condition_error(
					label, code, _('Use doc.get("{0}"), not doc.{0}.').format(node.attr))
			used = _get_used_field(node)
			if used and used not in fieldnames:
				throw_condition_error(label, code, escape_html(
					_("{0} has no field {1}.").format(self.get_subject_doctype(), used)))
		try:
			frappe.safe_eval(code, None, {"doc": frappe.new_doc(self.get_subject_doctype()).as_dict()})
		except (SyntaxError, NameError) as error:
			throw_condition_error(label, code, explain_condition_error(code, error, fieldnames))
		except Exception:
			# An empty sample document can fail where a real one works, for example None > 3
			pass

	def get_subject_doctype(self):
		"""The DocType that conditions and name patterns read."""
		return "File" if self.apply_to == "Folder" else self.document_type

	def get_document_fields(self):
		meta = frappe.get_meta(self.get_subject_doctype())
		return {df.fieldname for df in meta.fields} | set(default_fields) | {"amended_from"}


@frappe.whitelist()
def get_conflict_warnings(doc):
	"""For the confirmation before a save. `doc` is the unsaved rule as JSON."""
	frappe.only_for("System Manager")
	return get_warnings(frappe.get_doc(json.loads(doc)))


def _get_used_field(node):
	"""Returns the field in doc.<field> or doc.get("<field>")."""
	if _is_doc_attribute(node) and not hasattr(dict, node.attr):
		return node.attr
	if (isinstance(node, ast.Call) and _is_doc_attribute(node.func) and node.func.attr == "get"
			and node.args and isinstance(node.args[0], ast.Constant)):
		return node.args[0].value
	return None


def _is_doc_attribute(node):
	return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
		and node.value.id == "doc")
