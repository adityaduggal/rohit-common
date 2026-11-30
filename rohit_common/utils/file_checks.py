# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""Checks files against the specs and size limits of a File Attachment Rule (#30)."""
from __future__ import unicode_literals

import os
import re

import frappe
from frappe import _
from frappe.core.doctype.file.file import get_max_file_size
from frappe.utils import cint, cstr, escape_html

from rohit_common.utils.file_privacy import (
	ALL, PRIVATE_ONLY, check_privacy, get_winner, has_privacy_rows, parse_extensions)
from rohit_common.utils.file_rules import get_matching_rule, get_rule_advice, get_rule_link
from rohit_common.utils.guide_utils import guide_link

# A field name starts with a letter, so a regex quantifier such as \d{2} is not a placeholder
PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_]\w*)\}")
SPEC_SECTION = "allowed-files-specs"
SIZE_SECTION = "file-size-limit"


def check_upload(file_doc, file_name, rule, subject, is_private):
	"""
	Throws if a new or moved File breaks the rule. `subject` is None for a form that is not
	saved yet: then name patterns cannot be checked.
	"""
	if not file_name:
		return
	spec = None
	if rule.specs and subject is not None:
		if _is_amendment_copy(file_doc, subject):
			return
		spec = match_spec(rule, file_name, subject, file_doc.content_hash)
		# No creation: every existing File is older than the new one
		new_file = frappe._dict(file_url=file_doc.file_url)
		if not spec and get_referenced_urls(rule, [new_file], subject):
			spec = match_spec(rule, file_name, subject, any_name=True)
		if not spec:
			_throw_wrong_name(rule, file_name, subject)
		if not is_private and _is_row_private(spec, file_doc, file_name):
			_throw_not_private(rule, file_name, subject.doctype)
	check_size(rule, spec, file_name, get_file_size(file_doc))


def check_attachments(doc):
	"""Throws if the files attached to doc do not meet its rule, or a privacy row."""
	rule = get_matching_rule(doc)
	checks_rule = bool(rule and (rule.specs or rule.max_file_size))
	checks_privacy = has_privacy_rows(doc.doctype)
	if not (checks_rule or checks_privacy):
		return
	files = frappe.get_all(
		"File",
		filters={"attached_to_doctype": doc.doctype, "attached_to_name": doc.name, "is_folder": 0},
		fields=["file_name", "file_url", "content_hash", "is_private", "file_size", "creation"],
	)
	for file in files:
		file.file_name = file.file_name or cstr(file.file_url).split("/")[-1]
		file.attached_to_doctype = doc.doctype
		if checks_privacy:
			check_privacy(file, file.file_name, file.is_private)
	if checks_rule:
		_check_rule_files(rule, files, doc)


def _check_rule_files(rule, files, doc):
	for file in files:
		file.spec = match_spec(rule, file.file_name, doc, file.content_hash) if rule.specs else None
	unmatched = [file for file in files if rule.specs and not file.spec]
	referenced = get_referenced_urls(rule, unmatched, doc)
	counts = {}
	for file in files:
		spec = file.spec
		if rule.specs:
			if spec:
				# A referenced file with a wrong name does not count for Min and Max Count
				counts[spec.idx] = counts.get(spec.idx, 0) + 1
			elif file.file_url in referenced:
				spec = match_spec(rule, file.file_name, doc, any_name=True)
			if not spec:
				_throw_wrong_name(rule, file.file_name, doc)
			if not file.is_private and _is_row_private(spec, file, file.file_name):
				_throw_not_private(rule, file.file_name, doc.doctype)
		check_size(rule, spec, file.file_name, file.file_size)
	_check_counts(rule, counts, doc)


def before_submit(doc, method=None):
	check_attachments(doc)


def match_spec(rule, file_name, doc, content_hash=None, any_name=False):
	"""
	Returns the first spec of the rule that accepts file_name, else None. With any_name, only
	the extension counts.
	"""
	candidates = _original_names(file_name, content_hash)
	for spec in rule.specs:
		if any(_spec_accepts(spec, candidate, doc, any_name) for candidate in candidates):
			return spec
	return None


def get_referenced_urls(rule, files, doc):
	"""
	Returns the file_url of each File that was first attached to another document of a DocType
	in Referenced From.
	"""
	urls = [file.file_url for file in files if file.file_url]
	if not (rule.allow_referenced_files and urls):
		return set()
	sources = frappe.get_all(
		"File",
		filters={
			"file_url": ["in", urls],
			"attached_to_doctype": ["in", [row.document_type for row in rule.referenced_doctypes]],
			"attached_to_name": ["is", "set"],
		},
		fields=["file_url", "attached_to_doctype", "attached_to_name", "creation"],
	)
	if not sources:
		return set()
	# The files of this document and of the documents that it amends are not references
	own_names = _document_names(doc)
	return {
		file.file_url
		for file in files
		for source in sources
		if source.file_url == file.file_url
		and not (source.attached_to_doctype == doc.doctype and source.attached_to_name in own_names)
		and (not file.creation or source.creation < file.creation)
	}


def check_size(rule, spec, file_name, size):
	"""The spec limit wins over the rule limit. With neither, Frappe checks the site limit."""
	own_limit = cint(spec and spec.max_file_size) or cint(rule.max_file_size)
	if not own_limit:
		return
	# The site limit can be lowered after the rule is saved
	limit = min(own_limit, get_max_file_size())
	if cint(size) > limit:
		frappe.throw(
			_("File {0} has {1} bytes. {2} allows {3} bytes.{4}").format(
				escape_html(file_name), size, get_rule_link(rule), limit,
				guide_link(SIZE_SECTION)),
			title=_("File Too Large"))


def get_file_size(file_doc):
	"""A File made from a file_url only has no file_size yet."""
	if file_doc.file_size or not cstr(file_doc.file_url).startswith(("/files/", "/private/files/")):
		return file_doc.file_size
	path = file_doc.get_full_path()
	return os.path.getsize(path) if os.path.isfile(path) else 0


def get_extensions(spec):
	"""Empty means any, also for *."""
	extensions = parse_extensions(spec.allowed_extensions)
	return [] if ALL in extensions else extensions


def _is_row_private(spec, file_doc, file_name):
	"""A Private Only row decides, unless privacy rows of all rules decide for this file."""
	if spec.privacy != PRIVATE_ONLY:
		return False
	scope = ("DocType", file_doc.attached_to_doctype) if file_doc.attached_to_doctype \
		else ("Folder", file_doc.folder)
	return not get_winner(scope, file_name)


def _original_names(file_name, content_hash):
	"""Frappe adds the end of the content hash to a name that is already on disk."""
	names = [file_name]
	stem, extension = os.path.splitext(file_name)
	suffix = cstr(content_hash)[-6:]
	if suffix and stem.endswith(suffix):
		names.append(stem[:-len(suffix)] + extension)
	return names


def _spec_accepts(spec, file_name, doc, any_name=False):
	stem = os.path.splitext(file_name)[0]
	extensions = get_extensions(spec)
	if extensions:
		# Longest first, so that tar.gz wins over gz
		for extension in sorted(extensions, key=len, reverse=True):
			if file_name.lower().endswith("." + extension):
				stem = file_name[:-len(extension) - 1]
				break
		else:
			return False
	if any_name or not spec.name_pattern:
		return True
	if not spec.pattern_is_regex:
		return stem in _expected_names(spec, doc)
	# Field values are plain text inside a regular expression
	return any(re.fullmatch(_format_pattern(spec.name_pattern, doc, name, re.escape), stem)
		for name in _document_names(doc))


def _expected_names(spec, doc):
	return [_format_pattern(spec.name_pattern, doc, name) for name in _document_names(doc)]


def _document_names(doc):
	"""An amended document keeps the files of the documents before it."""
	names = [doc.get("name")]
	amended_from = doc.get("amended_from")
	if amended_from:
		names.append(amended_from)
		# Frappe names amendments <first name>-1, -2 (frappe/model/naming.py _set_amended_name)
		if frappe.db.get_value(doc.doctype, amended_from, "amended_from"):
			names.append(amended_from.rsplit("-", 1)[0])
	return names


def _format_pattern(pattern, doc, name, escape=None):
	def value_of(match):
		fieldname = match.group(1)
		value = name if fieldname == "name" else doc.get(fieldname)
		if value is None or value == "":
			frappe.throw(
				_("Set the field {0} of {1} and save before you attach files.").format(
					fieldname, escape_html(cstr(doc.get("name")))),
				title=_("Missing Value for Attachment Name"))
		# File removes "/" from file names
		value = cstr(value).replace("/", "")
		return escape(value) if escape else value

	return PLACEHOLDER_RE.sub(value_of, pattern)


def _is_amendment_copy(file_doc, doc):
	"""Frappe copies the attachments when a user amends a document."""
	if not (doc.get("amended_from") and file_doc.file_url):
		return False
	return bool(frappe.db.exists("File", {
		"attached_to_doctype": doc.doctype,
		"attached_to_name": doc.amended_from,
		"file_url": file_doc.file_url,
	}))


def _check_counts(rule, counts, doc):
	for spec in rule.specs:
		count = counts.get(spec.idx, 0)
		if count < cint(spec.min_count):
			frappe.throw(
				_("{0} needs at least {1} file(s), but has {2}. Expected: {3}").format(
					escape_html(cstr(spec.label)), spec.min_count, count, _describe(spec, doc))
				+ guide_link(SPEC_SECTION),
				title=_("Missing Attachment"))
		if spec.max_count and count > spec.max_count:
			frappe.throw(
				_("{0} allows at most {1} file(s), but has {2}. Expected: {3}").format(
					escape_html(cstr(spec.label)), spec.max_count, count, _describe(spec, doc))
				+ guide_link(SPEC_SECTION),
				title=_("Too Many Attachments"))


def _throw_wrong_name(rule, file_name, doc):
	expected = "<br>".join(_describe(spec, doc) for spec in rule.specs)
	frappe.throw(
		_("File {0} does not match {1}. Expected one of:<br>{2}").format(
			escape_html(file_name), get_rule_link(rule), expected)
		+ get_rule_advice(rule, doc.doctype) + guide_link(SPEC_SECTION),
		title=_("Wrong Attachment Name"))


def _throw_not_private(rule, file_name, doctype):
	frappe.throw(
		_("File {0} must be private ({1}).").format(
			escape_html(file_name), get_rule_link(rule))
		+ get_rule_advice(rule, doctype) + guide_link(SPEC_SECTION),
		title=_("Attachment Must Be Private"))


def _describe(spec, doc):
	"""For example: 2D Drawing: DWG001-2D (extensions: pdf)"""
	name = " or ".join(_expected_names(spec, doc)) if spec.name_pattern else _("any name")
	if spec.name_pattern and spec.pattern_is_regex:
		name = _("a name that matches {0}").format(name)
	extensions = ", ".join(get_extensions(spec)) or _("any")
	return escape_html(_("{0}: {1} (extensions: {2})").format(
		spec.label or _("File"), name, extensions))
