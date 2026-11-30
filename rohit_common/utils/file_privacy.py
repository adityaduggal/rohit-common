# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Privacy of rule specs. A Public Only or Private Only row applies by extension to all documents
of its DocType (or to its folder). For each extension, the highest priority wins. The Condition
and Valid From of a rule are ignored here.

A privacy row only says if a file must be public or private. Who can attach a public file is
decided by the rule that matches the document, never by the winning rule.
"""
from __future__ import unicode_literals

import frappe
from frappe import _
from frappe.utils import cint, cstr, escape_html

from rohit_common.utils.file_rules import (
	RULE, get_privacy_map, get_rule_link, get_target_kind, get_targets)
from rohit_common.utils.guide_utils import guide_link

ANY = "Any"
PRIVATE_ONLY = "Private Only"
PUBLIC_ONLY = "Public Only"
ALL = "*"
CONFLICT_SECTION = "public-only-against-private-only"
RIGHTS_SECTION = "who-can-attach-public-files-when-public-only-wins"


def check_privacy(file_doc, file_name, is_private):
	"""Throws if the File must be public but is private, or the other way round."""
	winner = get_winner(get_scope(file_doc), file_name)
	if not winner or bool(is_private) == (winner.privacy == PRIVATE_ONLY):
		return
	if is_private:
		message = _("File {0} must be public, because private files of this type are rejected.")
		title = _("Attachment Must Be Public")
	else:
		message = _("File {0} must be private, because public files of this type are rejected.")
		title = _("Attachment Must Be Private")
	frappe.throw(
		message.format(escape_html(file_name)) + explain_winner(winner), title=title)


def get_scope(file_doc):
	"""("DocType", name) for an attached File, ("Folder", name) for a File in a folder."""
	if file_doc.get("is_folder"):
		return None
	if file_doc.get("attached_to_doctype"):
		return ("DocType", file_doc.get("attached_to_doctype"))
	return ("Folder", file_doc.get("folder")) if file_doc.get("folder") else None


def get_winner(scope, file_name):
	"""
	Returns the privacy row that decides for file_name, with the rows that it overrides. None if
	no Public Only row applies: then a Private Only row works only within its own rule.
	"""
	if not (scope and file_name):
		return None
	rows = [row for row in _get_scope_rows(*scope) if matches_extension(file_name, row.extensions)]
	if not any(row.privacy == PUBLIC_ONLY for row in rows):
		return None
	rows.sort(key=lambda row: (-row.priority, row.rule))
	overridden = [row for row in rows[1:] if row.privacy != rows[0].privacy]
	return frappe._dict(rows[0], overridden=overridden)


def is_public_only(scope, file_name):
	winner = get_winner(scope, file_name)
	return bool(winner and winner.privacy == PUBLIC_ONLY)


def has_privacy_rows(doctype):
	return bool(_get_scope_rows("DocType", doctype))


def has_public_only(rule_doc):
	return any(row.privacy == PUBLIC_ONLY for row in rule_doc.specs)


def matches_extension(file_name, extensions):
	"""Without case. No extensions, or *, means any file."""
	if not extensions or ALL in extensions:
		return True
	return any(file_name.lower().endswith("." + extension) for extension in extensions)


def parse_extensions(text):
	parts = cstr(text).split(",")
	return [part.strip().lstrip(".").lower() for part in parts if part.strip(" .")]


def explain_winner(winner):
	"""Which rule decided, over which rules, and how to change it. Safe HTML."""
	lines = [_("Decided by {0}.").format(_describe_row(winner))]
	lines += [_("It wins over {0}.").format(_describe_row(row)) for row in winner.overridden]
	lines.append(_("To change it, edit a priority or a row."))
	return "<p>{0}</p>".format("<br>".join(lines)) + guide_link(CONFLICT_SECTION)


def find_conflicts(rule_doc):
	"""
	Returns each pair of a Public Only and a Private Only row, between rule_doc (also unsaved)
	and the other enabled rules that reach the same files.
	"""
	if not rule_doc.enabled:
		return []
	own_rows = [_row_of(rule_doc, spec) for spec in rule_doc.specs
		if spec.privacy in (PRIVATE_ONLY, PUBLIC_ONLY)]
	conflicts = []
	for own in own_rows:
		for other in _get_other_rows(rule_doc):
			extensions = get_overlap(own.extensions, other.extensions)
			if own.privacy == other.privacy or not extensions:
				continue
			winner, loser = sorted((own, other), key=lambda row: -row.priority)
			conflicts.append(frappe._dict(extension=", ".join(extensions), winner=winner,
				loser=loser, equal=winner.priority == loser.priority, targets=other.targets))
	return conflicts


def describe_conflict(conflict):
	result = _("private files are rejected") if conflict.winner.privacy == PUBLIC_ONLY \
		else _("public files are rejected")
	return _("{0} on {1}: {2} wins over {3}. Result: {4}. To change it, edit a priority or a row.").format(
		escape_html(conflict.extension), _describe_targets(conflict), _describe_row(conflict.winner),
		_describe_row(conflict.loser), result)


def describe_equal_conflict(conflict):
	return _("{0} on {1}: {2} conflicts with {3}. Both have priority {4}.").format(
		escape_html(conflict.extension), _describe_targets(conflict), _describe_row(conflict.winner),
		_describe_row(conflict.loser), conflict.winner.priority)


def get_warnings(rule_doc):
	"""The messages of the conflicts that priority decides, as safe HTML."""
	conflicts = [conflict for conflict in find_conflicts(rule_doc) if not conflict.equal]
	if not conflicts:
		return []
	warnings = [describe_conflict(conflict) for conflict in conflicts]
	if any(conflict.winner.privacy == PUBLIC_ONLY for conflict in conflicts):
		warnings.append(
			_("Public files: only the roles of the rule that matches the document can attach them.")
			+ guide_link(RIGHTS_SECTION))
	warnings.append(guide_link(CONFLICT_SECTION))
	return warnings


def _describe_targets(conflict):
	return escape_html(", ".join(conflict.targets))


def _describe_row(row):
	"""For example: FAR-001 (Blog Images) (priority 5, Public Only)"""
	if row.rule and frappe.db.exists(RULE, row.rule):
		label = get_rule_link(frappe.get_cached_doc(RULE, row.rule))
	else:
		label = escape_html(_("this rule"))
	return _("{0} (priority {1}, {2})").format(label, row.priority, row.privacy)


def _get_scope_rows(apply_to, target):
	rows_by_target = get_privacy_map()[apply_to]
	if apply_to == "DocType":
		return list(rows_by_target.get(target, []))
	parts = cstr(target).split("/")
	rows = []
	for depth in range(len(parts), 0, -1):
		folder = "/".join(parts[:depth])
		rows += [row for row in rows_by_target.get(folder, [])
			if folder == target or row.include_subfolders]
	return rows


def _get_other_rows(rule_doc):
	"""
	The privacy rows of other enabled rules that can reach a file of rule_doc. Each row comes
	once, with the targets of rule_doc that it reaches.
	"""
	found = {}
	for target, row in _get_reachable_rows(rule_doc):
		if row.rule == rule_doc.name:
			continue
		other = found.setdefault((row.rule, row.idx), frappe._dict(row, targets=[]))
		if target not in other.targets:
			other.targets.append(target)
	return list(found.values())


def _get_reachable_rows(rule_doc):
	"""(target of rule_doc, privacy row) pairs."""
	targets = get_targets(rule_doc)
	if get_target_kind(rule_doc) == "DocType":
		return [(target, row) for target in targets for row in _get_scope_rows("DocType", target)]
	rows = [row for folder_rows in get_privacy_map()["Folder"].values() for row in folder_rows]
	return [(target, row) for target in targets for row in rows
		if _folders_overlap(target, rule_doc.include_subfolders, row)]


def _folders_overlap(folder, include_subfolders, row):
	if row.folder == folder:
		return True
	if row.include_subfolders and folder.startswith(row.folder + "/"):
		return True
	return bool(include_subfolders and row.folder.startswith(folder + "/"))


def get_overlap(first, second):
	"""The extensions that both lists accept, for example gz and tar.gz give tar.gz."""
	if not first or ALL in first:
		return second or [ALL]
	if not second or ALL in second:
		return first
	return sorted({max(a, b, key=len) for a in first for b in second
		if a == b or a.endswith("." + b) or b.endswith("." + a)})


def _row_of(rule_doc, spec):
	return frappe._dict(rule=rule_doc.name, idx=spec.idx, privacy=spec.privacy,
		priority=cint(rule_doc.priority), extensions=parse_extensions(spec.allowed_extensions))
