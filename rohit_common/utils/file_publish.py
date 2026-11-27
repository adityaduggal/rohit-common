# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""Moves an approved private File to the public files folder."""
from __future__ import unicode_literals

import os
from shutil import move

import frappe

from rohit_common.core.file import check_other_files_with_same_file
from rohit_common.utils.file_rules import get_file_rule

PRIVATE_PREFIX = "/private/files/"


def make_public(file_doc, comment):
	"""
	Makes the File public and returns True. Returns False, and logs why, if that is not safe.
	It never overwrites a file. Links inside text keep the old URL.
	"""
	reason = _get_skip_reason(file_doc)
	if reason:
		frappe.log_error(reason, f"File Not Made Public: {file_doc.name}")
		return False
	name = file_doc.file_url[len(PRIVATE_PREFIX):]
	source = frappe.get_site_path("private", "files", name)
	target = frappe.get_site_path("public", "files", name)
	move(source, target)
	try:
		_save_public_url(file_doc, "/files/" + name, comment)
		frappe.db.commit()
	except Exception:
		move(target, source)
		raise
	return True


def _get_skip_reason(file_doc):
	url = file_doc.file_url or ""
	name = url[len(PRIVATE_PREFIX):]
	if file_doc.important_document_for_archive:
		return "It is an archive file."
	if not url.startswith(PRIVATE_PREFIX) or not name or "/" in name:
		return "Its URL is not in the private files folder."
	rule = get_file_rule(file_doc)[0]
	if not (rule and rule.allow_public):
		return "The rule that matches it does not allow public files."
	if check_other_files_with_same_file(file_doc):
		return "Another File uses the same file on disk."
	if os.path.exists(frappe.get_site_path("public", "files", name)):
		return "A public file with this name exists."
	if not os.path.isfile(frappe.get_site_path("private", "files", name)):
		return "The file is not on disk."
	return None


def _save_public_url(file_doc, url, comment):
	# db.set_value: validate of File would try to repair the moved file
	frappe.db.set_value("File", file_doc.name, {"is_private": 0, "file_url": url})
	doctype, name = file_doc.attached_to_doctype, file_doc.attached_to_name
	if not (doctype and name):
		file_doc.add_comment("Info", comment)
		return
	field = file_doc.attached_to_field
	if field and frappe.get_meta(doctype).has_field(field) \
			and frappe.db.get_value(doctype, name, field) == file_doc.file_url:
		frappe.db.set_value(doctype, name, field, url)
	frappe.get_doc(doctype, name).add_comment("Info", comment)
