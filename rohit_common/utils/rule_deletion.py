# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Deletes or publishes files for File Attachment Rules (#30): a dry run lists them, a System
Manager approves the list, and a nightly job acts only on the listed files.
"""
from __future__ import unicode_literals

import hashlib
import json
import os
import time

import frappe
from frappe import _
from frappe.utils import (
	add_days, cint, cstr, date_diff, escape_html, get_datetime, now_datetime, nowdate)
from frappe.utils.csvutils import read_csv_content, to_csv

from rohit_common.core.file import delete_file_dt
from rohit_common.utils.background_doc_processing import enqueue_once
from rohit_common.utils.file_privacy import PUBLIC_ONLY, get_winner, has_public_only
from rohit_common.utils.file_publish import make_public
from rohit_common.utils.file_rules import (
	RULE, evaluate_condition, find_rules_with_targets, get_folder_rule, get_matching_rule,
	get_rule_label, get_target_kind, get_targets)

DEFAULT_BATCH_SIZE = 500
DEFAULT_RUN_MINUTES = 30
# Keeps the CSV below the default site limit of 10 MB
LIST_LIMIT = 20000
PREVIEW_ROWS = 100
DEFAULT_DRY_RUN_MINUTES = 10
# The job timeout is this much longer than the time limit, to save the list
TIMEOUT_MARGIN_MINUTES = 10
# Gives the database to other users between two batches
BATCH_PAUSE_SECONDS = 0.5
ID_PREFIX = "id-"
CSV_HEADER = ["File ID", "File Name", "Attached To DocType", "Attached To Name", "Folder",
	"Created", "Size Bytes", "Space Recovered Bytes", "File URL", "Reason", "Action"]
SIZE_COLUMN, REASON_COLUMN, ACTION_COLUMN = (
	CSV_HEADER.index(name) for name in ("Space Recovered Bytes", "Reason", "Action"))
AGE, PRIVATE_REJECTED = "Age", "Private rejected"
DELETE, MAKE_PUBLIC = "Delete", "Make Public"
APPROVAL_FIELDS = ("approved_by", "approved_on", "approved_files", "approved_size",
	"approved_list", "approved_hash", "list_position", "deleted_files", "published_files")
STATE_FIELDS = ("dry_run_status", "dry_run_on", "dry_run_matching", "dry_run_files",
	"dry_run_size", "dry_run_error", "dry_run_preview", "dry_run_list", "dry_run_coverage",
	"dry_run_cursor") + APPROVAL_FIELDS
# Int columns cannot be NULL
NUMBER_STATE_FIELDS = ("dry_run_matching", "dry_run_files", "approved_files", "list_position",
	"deleted_files", "published_files")
# A change to one of these can change which files a rule deletes
MATCHING_FIELDS = ("apply_to", "include_subfolders", "enabled", "priority", "valid_from", "condition", "delete_after_days", "deletion_condition")


@frappe.whitelist(methods=["POST"])
def start_dry_run(rule):
	doc = _get_rule_to_change(rule)
	if not (doc.enabled and (doc.delete_after_days or has_public_only(doc))):
		frappe.throw(_("Enable the rule, and set Delete After Days or add a Public Only row first."),
			title=_("No Deletion"))
	if doc.dry_run_status in ("Queued", "Running") and \
			(now_datetime() - get_datetime(doc.dry_run_on)).total_seconds() < get_dry_run_timeout():
		frappe.throw(_("A dry run of this rule is already running."), title=_("Dry Run Running"))
	if doc.list_position:
		_keep_list(doc.approved_list)
	state = _empty_state()
	# The run continues where a partial run stopped
	del state["dry_run_cursor"]
	state.update({"dry_run_status": "Queued", "dry_run_on": now_datetime(), "deletion_list": None})
	doc.db_set(state)
	frappe.enqueue("rohit_common.utils.rule_deletion.run_dry_run", queue="long",
		timeout=get_dry_run_timeout(), enqueue_after_commit=True, rule_name=doc.name)


def run_dry_run(rule_name):
	"""Background job. Reads only: no file is deleted."""
	try:
		_set_state(rule_name, {"dry_run_status": "Running", "dry_run_on": now_datetime()})
		frappe.db.commit()
		scan = DryRunScan(frappe.get_doc(RULE, rule_name))
		scan.run()
		if not _is_running(rule_name):
			return
		list_file = _save_dry_run(scan)
		frappe.db.commit()
		_delete_unused_lists(rule_name, keep=list_file)
		frappe.db.commit()
	except Exception as error:
		frappe.db.rollback()
		frappe.log_error(frappe.get_traceback(), f"Dry Run Failed: {rule_name}")
		_set_state(rule_name, {"dry_run_status": "Failed", "dry_run_error": cstr(error)[:500]})
		frappe.db.commit()


class DryRunScan:
	"""
	Lists the files that a rule would delete or publish, oldest first. It stops at the time limit or at
	LIST_LIMIT files. The next scan continues after the last checked file.
	"""

	def __init__(self, rule):
		self.rule = rule
		self.listed, self.errors = [], []
		self.start_after = tuple(json.loads(rule.dry_run_cursor)) if rule.dry_run_cursor else None
		self.last_checked = self.start_after
		self.stop_reason = None

	def run(self):
		deadline = time.time() + get_dry_run_minutes() * 60
		start, batch_size = 0, get_batch_size()
		since = self.start_after and self.start_after[0]
		while True:
			batch = get_old_files(self.rule, start=start, limit=batch_size, since=since)
			self.check_batch(batch, deadline)
			if self.stop_reason or len(batch) < batch_size:
				return
			start += batch_size
			# Ends the read transaction, so that a change of the rule is visible
			frappe.db.commit()
			if not _is_running(self.rule.name):
				return
			time.sleep(BATCH_PAUSE_SECONDS)

	def check_batch(self, batch, deadline):
		# Documents are kept for one batch only, to limit the memory
		parents = {}
		for file in batch:
			position = (cstr(file.creation), file.name)
			if self.start_after and position <= self.start_after:
				continue
			self.check_file(file, parents)
			self.last_checked = position
			if len(self.listed) >= LIST_LIMIT:
				self.stop_reason = _("file limit")
			elif time.time() >= deadline:
				self.stop_reason = _("time limit")
			if self.stop_reason:
				return

	def check_file(self, file, parents):
		try:
			file.reason = get_reason(self.rule, file, parents)
			if file.reason:
				self.listed.append(file)
		except Exception as error:
			frappe.clear_messages()
			self.errors.append(f"{file.name}: {cstr(error)}")

	def get_cursor(self):
		"""Where the next scan starts. None means at the oldest file."""
		return json.dumps(self.last_checked) if self.stop_reason else None

	def get_coverage(self):
		"""Says which files the scan did not check. None means it checked all files."""
		if self.stop_reason:
			return _("Partial: stopped at the {0}, at a file created on {1}. Run again to continue.").format(
				self.stop_reason, self.last_checked[0][:10])
		if self.start_after:
			return _("Checked only files created from {0}. The next run starts at the oldest file.").format(
				self.start_after[0][:10])
		return None


def get_old_files(rule, start=0, limit=None, names=None, since=None):
	"""Files that are old enough and in the reach of the rule. Archive files are never listed."""
	targets = get_targets(rule)
	# With no target, the filters would also reach the files of other DocTypes and folders
	if not targets:
		return []
	or_filters = None
	filters = [["is_folder", "=", 0], ["important_document_for_archive", "=", 0],
		["creation", "<=", add_days(now_datetime(), -cint(rule.delete_after_days))]]
	# With 0 days, a rule lists only rejected private files
	if not cint(rule.delete_after_days):
		filters.append(["is_private", "=", 1])
	if rule.apply_to == "Folder":
		# LIKE can also match other folders. get_folder_rule decides for each file.
		filters.append(["attached_to_doctype", "is", "not set"])
		or_filters = [["folder", "like", folder + "%"] for folder in targets]
	else:
		filters += [["attached_to_doctype", "in", targets], ["attached_to_name", "is", "set"]]
	if names is not None:
		filters.append(["name", "in", names])
	if since:
		filters.append(["creation", ">=", since])
	return frappe.get_all("File", filters=filters, or_filters=or_filters,
		fields=["*"],
		order_by="creation asc, name asc", limit_start=start, limit_page_length=limit)


def get_reason(rule, file, parents):
	"""
	Why the rule lists the file now: PRIVATE_REJECTED, AGE or None. `parents` caches documents.
	"""
	days = cint(rule.delete_after_days)
	if date_diff(nowdate(), file.creation) < days:
		return None
	subject = _get_subject(rule, file, parents)
	if not subject:
		return None
	if file.is_private and _is_rejected_by(rule, file):
		reason = PRIVATE_REJECTED
	elif days and _is_matched_by(rule, subject):
		reason = AGE
	else:
		return None
	if rule.deletion_condition and not evaluate_condition(
			rule, "deletion_condition", subject, file=_get_condition_file(file)):
		return None
	return reason


def _get_condition_file(file):
	"""A copy, so that a size comparison works for a File without a size."""
	return frappe._dict(file, file_size=cint(file.file_size))


def _get_subject(rule, file, parents):
	"""The File of a folder rule, else the document. A deleted document keeps its files."""
	if rule.apply_to == "Folder":
		return frappe.get_doc("File", file.name)
	key = _parent_key(file)
	if key not in parents:
		parents[key] = frappe.get_doc(*key) if frappe.db.exists(*key) else None
	return parents[key]


def _parent_key(file):
	"""Documents of two DocTypes can have the same name."""
	return file.attached_to_doctype, file.attached_to_name


def _is_rejected_by(rule, file):
	"""True if a Public Only row of this rule decides for the file."""
	scope = ("Folder", file.folder) if rule.apply_to == "Folder" else ("DocType", file.attached_to_doctype)
	winner = get_winner(scope, file.file_name or cstr(file.file_url).split("/")[-1])
	return bool(winner and winner.privacy == PUBLIC_ONLY and winner.rule == rule.name)


def _is_matched_by(rule, subject):
	matched = get_folder_rule(subject) if rule.apply_to == "Folder" else get_matching_rule(subject)
	return bool(matched and matched.name == rule.name)


@frappe.whitelist()
def get_approval_summary(rule):
	"""What an approval would delete and publish: the Edited List, else the Dry Run List."""
	doc = _get_rule_to_change(rule)
	if doc.dry_run_status not in ("Ready", "Approved"):
		frappe.throw(_("Run a dry run first."), title=_("No Dry Run"))
	dry_run_rows = _read_rows(_read_list(doc, doc.dry_run_list)[1])
	list_file, content = _read_list(doc, doc.deletion_list or doc.dry_run_list)
	ids = _read_ids(content)
	added = [file_id for file_id in ids if file_id not in dry_run_rows]
	if added:
		frappe.throw(
			_("{0} files are not in the dry run, for example {1}. You can only remove rows.").format(
				len(added), escape_html(added[0])), title=_("Wrong Deletion List"))
	actions = _read_actions(content, dry_run_rows)
	deleted = [file_id for file_id, action in actions.items() if action == DELETE]
	size = sum(cint(dry_run_rows[file_id][SIZE_COLUMN]) for file_id in deleted)
	return {"files": len(actions), "delete_files": len(deleted),
		"publish_files": len(actions) - len(deleted), "size": format_size(size),
		"list_file": list_file, "hash": _hash(content)}


@frappe.whitelist(methods=["POST"])
def approve_deletion(rule, list_hash):
	summary = get_approval_summary(rule)
	if summary["hash"] != list_hash:
		frappe.throw(_("The Deletion List changed. Approve it again."), title=_("Deletion List Changed"))
	doc = frappe.get_doc(RULE, rule)
	doc.db_set({"dry_run_status": "Approved", "approved_by": frappe.session.user,
		"approved_on": now_datetime(), "approved_files": summary["files"],
		"approved_size": summary["size"], "approved_list": summary["list_file"],
		"approved_hash": summary["hash"], "list_position": 0, "deleted_files": 0,
		"published_files": 0})
	doc.add_comment("Info", _("Approved: delete {0} files ({1}) and make {2} files public.").format(
		summary["delete_files"], summary["size"], summary["publish_files"]))


def enqueue_nightly_deletion():
	"""Cron at 3:00. The job stops after the run time and goes on the next night."""
	enqueue_once("rohit_common.utils.rule_deletion.delete_approved_files", queue="long",
		timeout=get_run_minutes() * 60 + 600)


def delete_approved_files():
	deadline = time.time() + get_run_minutes() * 60
	for rule_name in frappe.get_all(
			RULE, filters={"dry_run_status": "Approved", "enabled": 1}, order_by="approved_on asc",
			pluck="name"):
		if time.time() >= deadline:
			return
		delete_listed_files(rule_name, deadline)


def delete_listed_files(rule_name, deadline):
	rule = frappe.get_doc(RULE, rule_name)
	content = frappe.get_doc("File", rule.approved_list).get_content() \
		if frappe.db.exists("File", rule.approved_list) else None
	if content is None or _hash(content) != rule.approved_hash:
		_set_state(rule_name, dict(_empty_approval(), dry_run_status="Failed",
			dry_run_error="The approved Deletion List changed or is missing. Run a new dry run."))
		frappe.db.commit()
		return
	ids, actions = _read_ids(content), _read_actions(content)
	_keep_list(rule.approved_list)
	position = cint(rule.list_position)
	done = {DELETE: cint(rule.deleted_files), MAKE_PUBLIC: cint(rule.published_files)}
	batch_size = get_batch_size()
	while position < len(ids) and time.time() < deadline:
		batch = ids[position:position + batch_size]
		files = {file.name: file for file in get_old_files(rule, names=batch)}
		# Documents are kept for one batch only, to limit the memory
		parents = {}
		for file_id in batch:
			if time.time() >= deadline:
				break
			if frappe.db.get_value(RULE, rule_name, "dry_run_status") != "Approved":
				return
			action = actions.get(file_id)
			if action and file_id in files:
				done[action] += _apply_if_still_due(rule, files[file_id], action, parents)
			position += 1
		_set_state(rule_name, {"list_position": position, "deleted_files": done[DELETE],
			"published_files": done[MAKE_PUBLIC]})
		frappe.db.commit()
	if position >= len(ids):
		_set_state(rule_name, {"dry_run_status": "Completed"})
		frappe.db.commit()


def reset_approvals(rule):
	"""A rule can take files from another rule, so all related rules need a new dry run."""
	related = set()
	# The old targets too, if the rule lost a DocType or a folder
	for version in filter(None, (rule, rule.get_doc_before_save())):
		if version.apply_to == "Folder":
			related.update(frappe.get_all(RULE, filters={"apply_to": "Folder"}, pluck="name"))
		else:
			related.update(find_rules_with_targets("DocType", get_targets(version)))
	reset_all_approvals(sorted(related))
	rule.update(dict(_empty_state(), deletion_list=None))


def reset_all_approvals(rule_names):
	for name in rule_names:
		_set_state(name, dict(_empty_state(), deletion_list=None))


def protect_state(rule):
	"""Only the dry run and the approval write the state fields, never a form or API save."""
	before = rule.get_doc_before_save()
	for fieldname in STATE_FIELDS:
		rule.set(fieldname, before.get(fieldname) if before else _empty_value(fieldname))
	if before and cstr(before.deletion_list) != cstr(rule.deletion_list) \
			and rule.dry_run_status in ("Approved", "Completed"):
		rule.update(dict(_empty_approval(), dry_run_status="Ready"))


def has_matching_change(rule):
	before = rule.get_doc_before_save()
	return not before or _privacy_of(before) != _privacy_of(rule) \
		or _targets_of(before) != _targets_of(rule) or any(
		cstr(before.get(fieldname)) != cstr(rule.get(fieldname)) for fieldname in MATCHING_FIELDS)


def _targets_of(rule):
	return get_target_kind(rule), sorted(get_targets(rule))


def _privacy_of(rule):
	return sorted((cstr(row.privacy), cstr(row.allowed_extensions)) for row in rule.specs
		if row.privacy not in (None, "", "Any"))


def get_batch_size():
	return cint(frappe.db.get_single_value("Rohit Settings", "file_deletion_batch_size")) \
		or DEFAULT_BATCH_SIZE


def get_run_minutes():
	return cint(frappe.db.get_single_value("Rohit Settings", "file_deletion_minutes")) \
		or DEFAULT_RUN_MINUTES


def get_dry_run_minutes():
	return cint(frappe.db.get_single_value("Rohit Settings", "file_dry_run_minutes")) \
		or DEFAULT_DRY_RUN_MINUTES


def get_dry_run_timeout():
	"""Seconds. A dry run that is older than this is dead."""
	return (get_dry_run_minutes() + TIMEOUT_MARGIN_MINUTES) * 60


def format_size(size):
	return "{0:.2f} MB ({1} bytes)".format(size / 1048576, size)


def _is_running(rule_name):
	"""A change of the rule during a dry run removes the status."""
	return frappe.db.get_value(RULE, rule_name, "dry_run_status") == "Running"


def _save_dry_run(scan):
	rule, errors = scan.rule, scan.errors
	rows = _csv_rows(scan.listed)
	list_file = frappe.get_doc({
		"doctype": "File",
		"file_name": "{0}-dry-run-{1}.csv".format(rule.name, now_datetime().strftime("%Y%m%d-%H%M%S")),
		"attached_to_doctype": RULE,
		"attached_to_name": rule.name,
		"attached_to_field": "dry_run_list",
		"is_private": 1,
		"content": cstr(to_csv([CSV_HEADER] + rows)),
	}).insert(ignore_permissions=True)
	_set_state(rule.name, {
		"dry_run_status": "Ready",
		"dry_run_on": now_datetime(),
		"dry_run_matching": len(scan.listed),
		"dry_run_files": len(scan.listed),
		"dry_run_coverage": scan.get_coverage(),
		"dry_run_cursor": scan.get_cursor(),
		"dry_run_size": format_size(sum(row[SIZE_COLUMN] for row in rows)),
		"dry_run_error": "\n".join([f"{len(errors)} files skipped"] + errors[:5]) if errors else None,
		"dry_run_preview": json.dumps([CSV_HEADER] + rows[:PREVIEW_ROWS], default=str),
		"dry_run_list": list_file.file_url,
	}, update_modified=True)
	return list_file.name


def _keep_list(file_name):
	"""A list that was used for a deletion is the record of it, so it becomes an archive file."""
	frappe.db.set_value("File", file_name, "important_document_for_archive", 1, update_modified=False)


def _delete_unused_lists(rule_name, keep):
	"""Deletes the older CSV lists of the rule that no deletion used."""
	for name in frappe.get_all("File", filters={"attached_to_doctype": RULE,
			"attached_to_name": rule_name, "file_name": ["like", "%.csv"],
			"important_document_for_archive": 0, "name": ["!=", keep]}, pluck="name"):
		delete_file_dt(frappe.get_doc("File", name))


def _csv_rows(files):
	freed = _get_freed_sizes(files)
	return [[
		ID_PREFIX + file.name, _safe_cell(file.file_name), file.attached_to_doctype,
		_safe_cell(file.attached_to_name), _safe_cell(file.folder), cstr(file.creation),
		cint(file.file_size), freed.pop(file.file_url, 0), _safe_cell(file.file_url),
		file.reason, DELETE if file.reason == AGE else "",
	] for file in files]


def _get_freed_sizes(files):
	"""{file_url: bytes} for the disk files that no record outside this list uses."""
	listed = {}
	for file in files:
		if file.file_url:
			listed[file.file_url] = listed.get(file.file_url, 0) + 1
	urls, freed = list(listed), {}
	batch_size = get_batch_size()
	for start in range(0, len(urls), batch_size):
		for row in frappe.get_all(
				"File", filters={"file_url": ["in", urls[start:start + batch_size]]},
				fields=["file_url", "count(name) as total"], group_by="file_url"):
			if row.total == listed.get(row.file_url):
				freed[row.file_url] = _get_disk_size(row.file_url)
	return freed


def _get_disk_size(file_url):
	if file_url.startswith("/private/files/"):
		path = frappe.get_site_path(file_url.lstrip("/"))
	elif file_url.startswith("/files/"):
		path = frappe.get_site_path("public", file_url.lstrip("/"))
	else:
		return 0
	return os.path.getsize(path) if os.path.isfile(path) else 0


def _safe_cell(value):
	"""A spreadsheet must not run a file name as a formula."""
	value = cstr(value)
	return "'" + value if value.startswith(("=", "+", "-", "@", "\t")) else value


def _read_list(rule, file_url):
	"""Returns (File name, content). Only a file attached to this rule can be a list."""
	name = file_url and frappe.db.get_value(
		"File", {"file_url": file_url, "attached_to_doctype": RULE, "attached_to_name": rule.name})
	if not name:
		frappe.throw(_("The list is not attached to the rule. Run a new dry run."),
			title=_("No Deletion List"))
	return name, frappe.get_doc("File", name).get_content()


def _read_rows(content):
	"""Returns {file name: CSV row}."""
	if isinstance(content, str):
		content = content.lstrip("﻿")
	rows = read_csv_content(content)
	if not rows or rows[0][0] != CSV_HEADER[0]:
		frappe.throw(_("The first column must be {0}. Save the file as CSV with commas.").format(
			CSV_HEADER[0]), title=_("Wrong Deletion List"))
	found = {}
	for row in rows[1:]:
		value = cstr(row[0]) if row else ""
		if not value:
			continue
		if not value.startswith(ID_PREFIX):
			frappe.throw(_("File ID {0} must start with {1}.").format(
				escape_html(value), ID_PREFIX), title=_("Wrong Deletion List"))
		found[value[len(ID_PREFIX):]] = row
	return found


def _read_ids(content):
	ids = list(_read_rows(content))
	if not ids:
		frappe.throw(_("The Deletion List has no files."), title=_("Wrong Deletion List"))
	return ids


def _read_actions(content, dry_run_rows=None):
	"""
	Returns {file name: DELETE or MAKE_PUBLIC} of the rows with an Action. With dry_run_rows,
	it also checks that each action fits the reason of the dry run.
	"""
	known = {action.lower(): action for action in (DELETE, MAKE_PUBLIC)}
	actions = {}
	for file_id, row in _read_rows(content).items():
		value = " ".join(cstr(row[ACTION_COLUMN] if len(row) > ACTION_COLUMN else "").split())
		if not value:
			continue
		action = known.get(value.lower())
		if not action:
			frappe.throw(_("Action {0} must be Delete, Make Public or empty.").format(
				escape_html(value)), title=_("Wrong Deletion List"))
		if dry_run_rows and action == MAKE_PUBLIC \
				and dry_run_rows[file_id][REASON_COLUMN] != PRIVATE_REJECTED:
			frappe.throw(_("File ID {0}: Make Public is only for the Reason {1}.").format(
				escape_html(ID_PREFIX + file_id), PRIVATE_REJECTED), title=_("Wrong Deletion List"))
		actions[file_id] = action
	if not actions:
		frappe.throw(_("Fill the Action column with Delete or Make Public."),
			title=_("Wrong Deletion List"))
	return actions


def _apply_if_still_due(rule, file, action, parents):
	"""The document can change after the approval, so check the file again. Returns 1 or 0."""
	try:
		reason = get_reason(rule, file, parents)
		if not reason or (action == MAKE_PUBLIC and reason != PRIVATE_REJECTED):
			return 0
		if action == MAKE_PUBLIC:
			comment = (f"Made {escape_html(cstr(file.file_name))} ({file.name}) public by File "
				f"Attachment Rule {get_rule_label(rule)}")
			return int(make_public(frappe.get_doc("File", file.name), comment))
		comment = (f"Removed {escape_html(cstr(file.file_name))} ({file.name}) by File Attachment Rule "
			f"{get_rule_label(rule)} to Delete After {rule.delete_after_days} Days")
		# get_reason loaded the document of a DocType rule
		deleted = delete_file_dt(frappe.get_doc("File", file.name), comment=comment,
			ref_doc=parents.get(_parent_key(file)))
		# The file on disk can be gone, so keep each deletion
		frappe.db.commit()
		return int(deleted)
	except Exception:
		frappe.db.rollback()
		frappe.log_error(frappe.get_traceback(), f"Rule {action} of Files Failed: {file.name}")
		return 0


def _get_rule_to_change(rule):
	frappe.only_for("System Manager")
	doc = frappe.get_doc(RULE, rule)
	doc.check_permission("write")
	return doc


def _empty_approval():
	return {fieldname: _empty_value(fieldname) for fieldname in APPROVAL_FIELDS}


def _empty_state():
	return {fieldname: _empty_value(fieldname) for fieldname in STATE_FIELDS}


def _empty_value(fieldname):
	return 0 if fieldname in NUMBER_STATE_FIELDS else None


def _set_state(rule_name, values, update_modified=False):
	frappe.db.set_value(RULE, rule_name, values, update_modified=update_modified)
	frappe.clear_document_cache(RULE, rule_name)


def _hash(content):
	if isinstance(content, str):
		content = content.encode("utf-8")
	return hashlib.sha256(content).hexdigest()
