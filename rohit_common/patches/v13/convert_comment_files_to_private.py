# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Frappe before v13.34.0 saved an image pasted in a comment as a public File of "Comment" with no
document name. This patch links each such File to the document of the comment, and makes it
private. A file that is not safe to change is skipped. A CSV in the private folder of the site
lists the result of each file.

Dry run, which only writes the CSV:
bench --site <site> execute rohit_common.patches.v13.convert_comment_files_to_private.execute \
    --kwargs "{'dry_run': 1}"

On a copy of the database without the files, add 'ignore_missing': 1 to the kwargs. The dry run
then does not skip a file that is not on disk. Only a dry run accepts it.
"""
from __future__ import unicode_literals

import csv
import os
import re
import shutil

import frappe
from frappe.utils import cint, now_datetime

PUBLIC_PREFIX = "/files/"
PRIVATE_PREFIX = "/private/files/"
URL_RE = re.compile(r'(?:/private)?/files/[^\s"\'<>?#()\\&]+')
SAFE_NAME_RE = re.compile(r"^[\w.\-]+$")
# History and logs: a link here does not stop the change
SKIP_TABLES = {"tabFile", "tabComment", "tabVersion", "tabError Log", "tabAccess Log",
	"tabActivity Log", "tabDeleted Document", "tabNotification Log", "tabEmail Queue"}
REPORT_HEADER = ["Status", "Reason", "Old URL", "New URL", "File Records", "Documents", "Comments"]


def execute(dry_run=0, ignore_missing=0):
	if cint(ignore_missing) and not cint(dry_run):
		frappe.throw("ignore_missing works only with dry_run")
	CommentFileConversion(cint(dry_run), cint(ignore_missing)).run()


class CommentFileConversion:
	def __init__(self, dry_run, ignore_missing=0):
		self.dry_run = dry_run
		self.ignore_missing = ignore_missing
		self.records = _get_comment_files()
		urls = set(self.records)
		self.comments = _get_comment_use(urls)
		self.outside = _get_outside_use(urls)

	def run(self):
		_write_report([self.process(url) for url in self.records], self.dry_run)

	def process(self, url):
		"""Returns the report row of one URL."""
		rows, used_by = self.records[url], self.comments.get(url, [])
		targets = sorted({(comment.reference_doctype, comment.reference_name)
			for comment in used_by if _document_exists(comment)})
		new_url = PRIVATE_PREFIX + url.rsplit("/", 1)[-1]
		reason = self.get_skip_reason(url, rows, targets)
		if not reason and not self.dry_run:
			try:
				_convert(url, new_url, rows, targets, used_by)
			except Exception as error:
				frappe.db.rollback()
				reason = "error: {0}".format(error)
		status = "Skipped" if reason else ("Would Convert" if self.dry_run else "Converted")
		return [status, reason, url, new_url, len(rows),
			"; ".join("{0}: {1}".format(*target) for target in targets),
			"; ".join(comment.name for comment in used_by)]

	def get_skip_reason(self, url, rows, targets):
		name = url.rsplit("/", 1)[-1]
		if url not in (PUBLIC_PREFIX + name, PRIVATE_PREFIX + name) or not SAFE_NAME_RE.match(name):
			return "unusual URL or file name"
		if any(row.important_document_for_archive for row in rows):
			return "archive file"
		if frappe.db.count("File", {"file_url": ["in", [url, PRIVATE_PREFIX + name]]}) != len(rows):
			return "another File uses this URL or the private URL"
		if not targets:
			return "no comment with an existing document uses it"
		if url in self.outside:
			return "used outside comments: " + self.outside[url]
		if not self.ignore_missing and not os.path.isfile(_get_path(url)):
			return "not on disk"
		if url.startswith(PUBLIC_PREFIX) and os.path.exists(_get_path(PRIVATE_PREFIX + name)):
			return "a private file with this name exists"
		return None


def _get_comment_files():
	"""{file_url: [File rows]} of the Files attached to Comment."""
	records = {}
	for row in frappe.get_all("File", filters={"attached_to_doctype": "Comment"},
			fields=["name", "file_url", "important_document_for_archive"], order_by="creation"):
		records.setdefault(row.file_url or "", []).append(row)
	return records


def _get_comment_use(urls):
	"""{file_url: [comments whose content has it]}"""
	use = {}
	for comment in frappe.db.sql("""SELECT name, reference_doctype, reference_name, content
			FROM `tabComment` WHERE content LIKE %(like)s""", {"like": "%/files/%"}, as_dict=True):
		for url in _find_urls(comment.content) & urls:
			use.setdefault(url, []).append(comment)
	return use


def _get_outside_use(urls):
	"""{file_url: first table and column that has it}, outside comments and logs."""
	use = {}
	for table, columns in _get_text_columns().items():
		# Table and column names come from information_schema
		select = ", ".join("`{0}`".format(column) for column in columns)
		where = " OR ".join("`{0}` LIKE %(like)s".format(column) for column in columns)
		for row in frappe.db.sql("SELECT {0} FROM `{1}` WHERE {2}".format(select, table, where),
				{"like": "%/files/%"}):
			for column, value in zip(columns, row):
				for url in _find_urls(value) & urls:
					use.setdefault(url, "{0}.{1}".format(table, column))
	return use


def _get_text_columns():
	tables = {}
	for table, column in frappe.db.sql("""SELECT table_name, column_name
			FROM information_schema.columns WHERE table_schema = DATABASE()
			AND data_type IN ('char', 'varchar', 'tinytext', 'text', 'mediumtext', 'longtext')"""):
		# Columns such as _comments are caches
		if table.startswith("tab") and table not in SKIP_TABLES and not column.startswith("_"):
			tables.setdefault(table, []).append(column)
	return tables


def _find_urls(text):
	# A URL can end a sentence
	return {url.rstrip(".") for url in URL_RE.findall(text or "")}


def _document_exists(comment):
	doctype, name = comment.reference_doctype, comment.reference_name
	return bool(doctype and name and frappe.db.exists("DocType", doctype)
		and frappe.db.exists(doctype, name))


def _convert(url, new_url, rows, targets, used_by):
	"""Moves and links one file, and commits. The file goes back if the database change fails."""
	is_move = url != new_url
	if is_move:
		shutil.move(_get_path(url), _get_path(new_url))
	try:
		_link_files(new_url, rows, targets)
		if is_move:
			_replace_in_comments(url, new_url, used_by)
		frappe.db.commit()
	except Exception:
		if is_move:
			shutil.move(_get_path(new_url), _get_path(url))
		raise


def _link_files(new_url, rows, targets):
	"""
	Each document gets a File record, so that its users can open the file. db calls skip the
	File hooks: a File Attachment Rule must not reject an old file.
	"""
	for index in range(max(len(rows), len(targets))):
		doctype, name = targets[index] if index < len(targets) else targets[0]
		values = {"attached_to_doctype": doctype, "attached_to_name": name,
			"file_url": new_url, "is_private": 1}
		if index < len(rows):
			frappe.db.set_value("File", rows[index].name, values, update_modified=False)
		else:
			copy = frappe.get_doc(frappe.get_doc("File", rows[0].name).as_dict())
			copy.update(values)
			copy.name = frappe.generate_hash(length=10)
			copy.db_insert()


def _replace_in_comments(url, new_url, used_by):
	pattern = r"(?<!/private)" + re.escape(url) + r"(?![\w\-])"
	for comment in used_by:
		# Read again: another file of the same comment can have changed the content
		content = frappe.db.get_value("Comment", comment.name, "content")
		frappe.db.set_value("Comment", comment.name, "content", re.sub(pattern, new_url, content),
			update_modified=False)


def _get_path(url):
	if url.startswith(PUBLIC_PREFIX):
		return frappe.get_site_path("public", url.lstrip("/"))
	return frappe.get_site_path(url.lstrip("/"))


def _write_report(report, dry_run):
	path = frappe.get_site_path("private", "comment_files_{0}_{1}.csv".format(
		"dry_run" if dry_run else "applied", now_datetime().strftime("%Y%m%d_%H%M%S")))
	with open(path, "w", newline="") as handle:
		writer = csv.writer(handle)
		writer.writerow(REPORT_HEADER)
		writer.writerows(report)
	counts = {}
	for row in report:
		key = (row[0], (row[1] or "").split(":")[0])
		counts[key] = counts.get(key, 0) + 1
	print(counts)
	print(os.path.abspath(path))
