# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import json
import os
from unittest.mock import patch

import frappe
from frappe.core.doctype.file.file import get_max_file_size
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, get_files_path, nowdate

from rohit_common.patches.v13 import migrate_spec_privacy, move_rule_targets
from rohit_common.rohit_common.doctype.file_attachment_rule.file_attachment_rule import get_conflict_warnings
from rohit_common.utils.file_checks import before_submit, match_spec
from rohit_common.utils.file_rules import (
	TARGET_TABLES, clear_rule_cache, get_matching_rule, get_targets)
from rohit_common.utils.guide_utils import get_file_attachment_guide
from rohit_common.utils.query_guard import assert_max_queries

TEST_USER = "test-file-rule@example.com"
MARK = "attachment-rule-test"


def _with_target_rows(values):
	"""A test names the targets. The rule needs child rows."""
	for kind, (_child, fieldname, key) in TARGET_TABLES.items():
		if fieldname in values:
			values[fieldname] = [{key: target} for target in values[fieldname]]
	return values


class TestFileAttachmentRule(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("User", TEST_USER):
			frappe.get_doc({
				"doctype": "User",
				"email": TEST_USER,
				"first_name": "File Rule Test",
				"mobile_no": "9999999998",
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)
			frappe.db.commit()

	def setUp(self):
		# Only the rules made by a test must match
		frappe.db.sql("UPDATE `tabFile Attachment Rule` SET enabled = 0")
		clear_rule_cache()
		self.todo = frappe.get_doc({"doctype": "ToDo", "description": MARK}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		# Rollback also removes the files that the test wrote to disk
		frappe.db.rollback()
		clear_rule_cache()

	def _rule(self, **kwargs):
		values = {
			"doctype": "File Attachment Rule",
			"title": "Test Rule " + frappe.generate_hash(length=8),
			"document_types": ["ToDo"],
			"enabled": 1,
			"specs": [{"label": "2D", "name_pattern": "{name}-2D", "allowed_extensions": "pdf, DWG"}],
		}
		values.update(kwargs)
		return frappe.get_doc(_with_target_rows(values)).insert(ignore_permissions=True)

	def _attach(self, file_name, is_private=1, content=None):
		return frappe.get_doc({
			"doctype": "File",
			"file_name": file_name,
			"is_private": is_private,
			"content": content or frappe.generate_hash(),
			"attached_to_doctype": "ToDo",
			"attached_to_name": self.todo.name,
		}).insert(ignore_permissions=True)

	def test_highest_priority_rule_with_true_condition_wins(self):
		self._rule(priority=1)
		high = self._rule(priority=5, condition='doc.description == "{}"'.format(MARK))
		self._rule(priority=9, condition='doc.description == "other"')
		self.assertEqual(get_matching_rule(self.todo).name, high.name)

	def test_one_rule_applies_to_each_document_type(self):
		rule = self._rule(document_types=["ToDo", "Note", "ToDo"], specs=[])
		self.assertEqual(get_targets(rule), ["ToDo", "Note"])
		self.assertEqual(rule.applies_to, "ToDo, Note")
		note = frappe.get_doc({"doctype": "Note", "title": MARK + frappe.generate_hash(length=8)}).insert(
			ignore_permissions=True)
		for doc in (self.todo, note):
			self.assertEqual(get_matching_rule(doc).name, rule.name)

	def test_fields_must_exist_on_every_document_type(self):
		for values in (
				{"condition": 'doc.status == "Open"', "specs": []},
				{"specs": [{"name_pattern": "{status}"}]}):
			frappe.clear_messages()
			with self.assertRaises(frappe.ValidationError, msg=str(values)) as ctx:
				self._rule(document_types=["ToDo", "Note"], **values)
			self.assertIn("Note", str(ctx.exception))

	def test_same_title_cannot_share_a_target(self):
		self._rule(title="Shared Title", document_types=["ToDo", "Note"], specs=[])
		self._rule(title="Shared Title", document_types=["Event"], specs=[])
		with self.assertRaises(frappe.ValidationError):
			self._rule(title="Shared Title", document_types=["Contact", "Note"], specs=[])

	def test_one_folder_rule_applies_to_each_folder(self):
		first, second = self._folder("Home"), self._folder("Home")
		self._rule(apply_to="Folder", folders=[first, second], document_types=[],
			specs=[{"allowed_extensions": "pdf"}])
		for folder in (first, second):
			with self.assertRaises(frappe.ValidationError, msg=folder):
				self._file(folder, "a.txt")

	def test_nested_folders_need_no_include_subfolders(self):
		parent = self._folder("Home")
		folders = [parent, self._folder(parent)]
		values = {"apply_to": "Folder", "folders": folders, "document_types": [], "specs": []}
		with self.assertRaises(frappe.ValidationError):
			self._rule(include_subfolders=1, **values)
		self._rule(include_subfolders=0, **values)

	def test_patch_copies_the_old_target_once(self):
		rule = self._rule()
		frappe.db.delete("File Attachment Rule DocType", {"parent": rule.name})
		old = [frappe._dict(name=rule.name, apply_to="DocType", document_type="ToDo", folder=None)]
		move_rule_targets.copy_targets(old)
		move_rule_targets.copy_targets(old)
		rule.reload()
		self.assertEqual([row.document_type for row in rule.document_types], ["ToDo"])
		self.assertEqual(rule.applies_to, "ToDo")

	def test_new_rule_without_table_rows_saves(self):
		# As the browser sends it: no key for a table without rows
		values = {
			"doctype": "File Attachment Rule",
			"title": "Test Rule " + frappe.generate_hash(length=8),
			"apply_to": "Folder",
			"folders": [{"folder": "Home"}],
			"enabled": 1,
		}
		self.assertEqual(get_conflict_warnings(json.dumps(values)), [])
		rule = frappe.get_doc(values).insert(ignore_permissions=True)
		self.assertEqual(rule.specs, [])

	def test_valid_from_skips_older_documents(self):
		self._rule(valid_from=add_days(nowdate(), 1))
		self.assertIsNone(get_matching_rule(self.todo))

	def test_condition_errors_are_rejected_on_save(self):
		for condition in ("len(doc.description) > 1", "doc.descriptin == 1", 'doc.get("nope")',
				"doc.items", "doc.status ==", "frappe.session.user"):
			with self.assertRaises(frappe.ValidationError, msg=condition):
				self._rule(condition=condition)

	def test_deletion_condition_can_read_the_file(self):
		self._rule(delete_after_days=30,
			deletion_condition='file.file_size > 500 * 1024 and file.get("owner")')
		for values in (
				{"delete_after_days": 30, "deletion_condition": "file.nope == 1"},
				{"delete_after_days": 30, "deletion_condition": "file.items"},
				{"condition": "file.file_size > 1"}):
			with self.assertRaises(frappe.ValidationError, msg=str(values)):
				self._rule(**values)

	def test_wrong_settings_are_rejected_on_save(self):
		for values in (
				{"specs": [{"name_pattern": "{no_field}"}]},
				{"specs": [{"min_count": 2, "max_count": 1}]},
				{"delete_after_days": 10},
				{"deletion_condition": "doc.status == 'Closed'"},
				{"document_types": ["Has Role"]},
				{"document_types": ["ToDo", "Has Role"]},
				{"document_types": []},
				{"title": "No/Slash"},
				{"title": "x" * 51},
				{"max_file_size": get_max_file_size() + 1},
				{"specs": [{"max_file_size": -1}]},
				{"apply_to": "Folder", "folders": ["Home"], "specs": [{"name_pattern": "{name}"}]},
				{"apply_to": "Folder", "folders": ["Home"], "specs": [{"min_count": 1}]}):
			with self.assertRaises(frappe.ValidationError, msg=str(values)):
				self._rule(**values)

	def test_spec_match_ignores_extension_case_and_hash_suffix(self):
		rule = self._rule()
		name = self.todo.name
		self.assertTrue(match_spec(rule, name + "-2D.dwg", self.todo))
		self.assertTrue(match_spec(rule, name + "-2D.PDF", self.todo))
		self.assertTrue(match_spec(rule, name + "-2Dabc123.pdf", self.todo, "0000abc123"))
		self.assertFalse(match_spec(rule, name + "-3D.pdf", self.todo))
		self.assertFalse(match_spec(rule, name + "-2D.docx", self.todo))

	def test_amended_document_accepts_the_old_name(self):
		rule = self._rule()
		self.todo.amended_from = "OLD-1"
		with patch.object(frappe.db, "get_value", return_value="OLD"):
			self.assertTrue(match_spec(rule, "OLD-2D.pdf", self.todo))
			self.assertTrue(match_spec(rule, "OLD-1-2D.pdf", self.todo))

	def test_upload_rejects_wrong_name(self):
		self._rule()
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._attach("free name.pdf")
		self.assertIn(self.todo.name + "-2D", str(ctx.exception))

	def test_wrong_name_error_links_the_rule_and_a_new_rule(self):
		rule = self._rule()
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._attach("free name.pdf")
		message = str(ctx.exception)
		self.assertIn("/app/file-attachment-rule/{}\">{}".format(rule.name, rule.name), message)
		self.assertIn("/app/file-attachment-rule/new-file-attachment-rule-1", message)

	def test_upload_accepts_url_only_file(self):
		self._rule()
		first = self._attach(self.todo.name + "-2D.pdf")
		copy = frappe.get_doc({
			"doctype": "File",
			"file_url": first.file_url,
			"attached_to_doctype": "ToDo",
			"attached_to_name": self.todo.name,
			"folder": "Home",
		})
		# The same URL twice on one document is a Frappe duplicate, not a rule error
		copy.flags.ignore_duplicate_entry_error = True
		copy.insert(ignore_permissions=True)

	def test_rejected_upload_keeps_existing_file_on_disk(self):
		content = frappe.generate_hash()
		other = frappe.get_doc({"doctype": "File", "file_name": MARK + ".pdf", "is_private": 1,
			"content": content}).insert(ignore_permissions=True)
		path = get_files_path(other.file_name, is_private=1)
		self.addCleanup(os.remove, path)
		self._rule()
		frappe.local.rollback_observers = []
		with self.assertRaises(frappe.ValidationError):
			self._attach("wrong.pdf", content=content)
		# What a request does after the error, without the rollback of the other test data
		for observer in frappe.local.rollback_observers:
			observer.on_rollback()
		frappe.local.rollback_observers = []
		self.assertTrue(os.path.exists(path))

	def test_private_only_rejects_public_upload(self):
		self._rule(allow_public=1, specs=[{"privacy": "Private Only"}])
		with self.assertRaises(frappe.ValidationError):
			self._attach("any.pdf", is_private=0)

	def test_patch_converts_private_only_and_removes_approvals(self):
		if not frappe.db.has_column("File Attachment Rule Spec", "private_only"):
			self.skipTest("A new site has no private_only column")
		rule = self._rule(specs=[{}])
		frappe.db.sql("""UPDATE `tabFile Attachment Rule Spec` SET private_only = 1, privacy = NULL
			WHERE parent = %s""", rule.name)
		frappe.db.set_value("File Attachment Rule", rule.name, "dry_run_status", "Approved")
		with patch.object(frappe, "reload_doc"):
			migrate_spec_privacy.execute()
		self.assertEqual(frappe.db.get_value(
			"File Attachment Rule Spec", {"parent": rule.name}, "privacy"), "Private Only")
		self.assertFalse(frappe.db.get_value("File Attachment Rule", rule.name, "dry_run_status"))

	def test_rule_public_policy_replaces_settings(self):
		self._rule(specs=[], allow_public=1, roles=[{"role": "System Manager"}])
		self.assertEqual(self._attach(MARK + "-public.pdf", is_private=0).is_private, 0)
		frappe.set_user(TEST_USER)
		with self.assertRaises(frappe.ValidationError):
			self._attach(MARK + "-public2.pdf", is_private=0)

	def test_submit_check_errors(self):
		self._rule(specs=[{"label": "2D", "name_pattern": "{name}-2D", "min_count": 1}])
		with self.assertRaises(frappe.ValidationError):
			before_submit(self.todo)
		self._attach(self.todo.name + "-2D.pdf")
		before_submit(self.todo)

	def test_submit_check_query_count(self):
		self._rule()
		self._attach(self.todo.name + "-2D.pdf")
		before_submit(self.todo)
		with assert_max_queries(1, test_case=self):
			before_submit(self.todo)

	def test_name_is_a_short_series_and_title_is_unique(self):
		rule = self._rule(title="  Drawing   Files ")
		self.assertRegex(rule.name, r"^FAR-\d{3,}$")
		self.assertEqual(rule.title, "Drawing Files")
		with self.assertRaises(frappe.ValidationError):
			self._rule(title="Drawing Files")

	def test_condition_errors_say_what_to_change(self):
		for condition, hint in (
				("doc.docstatus=2", "Use == to compare"),
				("docstatus == 2", "Write doc.docstatus"),
				("doc.docstatus == 1 AND doc.status", "lower case"),
				("len(doc.status)", "len is not available"),
				("doc.items", 'doc.get("items")'),
				("doc.nope", "has no field nope")):
			frappe.clear_messages()
			with self.assertRaises(frappe.ValidationError) as ctx:
				self._rule(condition=condition)
			self.assertIn(hint, str(ctx.exception), condition)
			self.assertIn("data-attachment-guide", str(ctx.exception))

	def test_spec_size_limit_wins_over_rule_limit(self):
		self._rule(max_file_size=10, specs=[
			{"allowed_extensions": "txt", "max_file_size": 100}, {"allowed_extensions": "pdf"}])
		self._attach(MARK + ".txt", content="x" * 50)
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._attach(MARK + ".pdf", content="y" * 50)
		self.assertIn("10 bytes", str(ctx.exception))

	def test_site_limit_caps_the_rule_limit(self):
		self._rule(specs=[], max_file_size=get_max_file_size())
		self._attach(MARK + ".txt", content="x" * 50)
		with patch.dict(frappe.local.conf, {"max_file_size": 10}), \
				self.assertRaises(frappe.ValidationError):
			before_submit(self.todo)

	def test_unsaved_form_uses_rule_without_condition(self):
		self._rule(allow_public=1, roles=[{"role": "System Manager"}])
		doc = frappe.get_doc({"doctype": "File", "file_name": MARK + "-new.txt", "is_private": 0,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": "new-todo-1"}).insert(ignore_permissions=True)
		self.assertEqual(doc.is_private, 0)

	def test_single_doctype_can_allow_public_files(self):
		self._rule(document_types=["Website Settings"], specs=[], allow_public=1,
			roles=[{"role": "System Manager"}])
		doc = frappe.get_doc({"doctype": "File", "file_name": MARK + "-web.txt", "is_private": 0,
			"content": frappe.generate_hash(), "attached_to_doctype": "Website Settings",
			"attached_to_name": "Website Settings"}).insert(ignore_permissions=True)
		self.assertEqual(doc.is_private, 0)

	def test_public_file_needs_a_rule(self):
		with self.assertRaises(frappe.ValidationError):
			self._attach(MARK + "-norule.txt", is_private=0)

	def test_user_without_public_role_can_create_folder(self):
		frappe.set_user(TEST_USER)
		self.assertTrue(frappe.db.exists("File", self._folder("Home")))

	def test_deepest_folder_rule_wins(self):
		parent = self._folder("Home")
		child = self._folder(parent)
		self._folder_rule(parent, allowed_extensions="pdf", priority=9)
		self._folder_rule(child, allowed_extensions="txt")
		self._file(child, "a.txt")
		self._file(parent, "b.pdf")
		for folder, name in ((child, "c.pdf"), (parent, "d.txt")):
			with self.assertRaises(frappe.ValidationError, msg=name):
				self._file(folder, name)

	def test_folder_rule_without_subfolders(self):
		parent = self._folder("Home")
		self._folder_rule(parent, allowed_extensions="pdf", include_subfolders=0)
		self._file(self._folder(parent), "a.txt")

	def test_move_into_folder_is_checked(self):
		target = self._folder("Home")
		self._folder_rule(target, allowed_extensions="pdf")
		moved = self._file(self._folder("Home"), "a.txt")
		moved.folder = target
		with self.assertRaises(frappe.ValidationError):
			moved.save(ignore_permissions=True)

	def _folder(self, parent):
		return frappe.get_doc({"doctype": "File", "is_folder": 1, "folder": parent,
			"file_name": "rule-test-" + frappe.generate_hash(length=8)}).insert(ignore_permissions=True).name

	def _folder_rule(self, folder, priority=0, delete_after_days=0, deletion_condition=None,
			include_subfolders=1, allowed_extensions=None):
		specs = [{"allowed_extensions": allowed_extensions}] if allowed_extensions else []
		return self._rule(apply_to="Folder", folders=[folder], priority=priority,
			delete_after_days=delete_after_days, deletion_condition=deletion_condition,
			include_subfolders=include_subfolders, specs=specs)

	def _file(self, folder, file_name):
		return frappe.get_doc({"doctype": "File", "file_name": file_name,
			"folder": folder, "is_private": 1, "content": frappe.generate_hash()}).insert(
				ignore_permissions=True)

	def test_regex_accepts_many_numbered_files(self):
		self._rule(specs=[{"name_pattern": r"{name}-DRG-\d{2}", "pattern_is_regex": 1,
			"allowed_extensions": "pdf", "min_count": 2}])
		self._attach(self.todo.name + "-DRG-01.pdf")
		with self.assertRaises(frappe.ValidationError):
			before_submit(self.todo)
		self._attach(self.todo.name + "-DRG-02.pdf")
		before_submit(self.todo)
		with self.assertRaises(frappe.ValidationError):
			self._attach(self.todo.name + "-DRG-3.pdf")

	def test_regex_matches_the_whole_name_and_escapes_field_values(self):
		rule = self._rule(specs=[{"name_pattern": "{name}", "pattern_is_regex": 1}])
		doc = frappe._dict(doctype="ToDo", name="A.1+")
		self.assertTrue(match_spec(rule, "A.1+.pdf", doc))
		for file_name in ("Ax1+.pdf", "A.11.pdf", "A.1+ old.pdf"):
			self.assertFalse(match_spec(rule, file_name, doc), file_name)

	def test_wrong_regex_is_rejected_on_save(self):
		for pattern in ("{name}-(", "", "{no_field}.*"):
			with self.assertRaises(frappe.ValidationError, msg=pattern):
				self._rule(specs=[{"name_pattern": pattern, "pattern_is_regex": 1}])

	def test_referenced_file_keeps_its_name(self):
		source = self._source_file("quotation-drawing.pdf")
		self._rule(allow_referenced_files=1, referenced_doctypes=[{"document_type": "ToDo"}],
			specs=[{"name_pattern": "{name}", "allowed_extensions": "pdf", "min_count": 1}])
		self._reference(source)
		# The referenced file does not count for Min Count
		with self.assertRaises(frappe.ValidationError) as ctx:
			before_submit(self.todo)
		self.assertIn("at least 1", str(ctx.exception))
		self._attach(self.todo.name + ".pdf")
		before_submit(self.todo)

	def test_referenced_file_needs_an_allowed_source(self):
		source = self._source_file("quotation-drawing.pdf")
		self._rule(allow_referenced_files=1, referenced_doctypes=[{"document_type": "Note"}])
		with self.assertRaises(frappe.ValidationError):
			self._reference(source)

	def test_referenced_file_needs_the_option(self):
		source = self._source_file("quotation-drawing.pdf")
		self._rule()
		with self.assertRaises(frappe.ValidationError):
			self._reference(source)

	def test_referenced_file_needs_an_allowed_extension(self):
		source = self._source_file("quotation-drawing.txt")
		self._rule(allow_referenced_files=1, referenced_doctypes=[{"document_type": "ToDo"}])
		with self.assertRaises(frappe.ValidationError):
			self._reference(source)

	def test_referenced_files_need_a_source_doctype(self):
		with self.assertRaises(frappe.ValidationError):
			self._rule(allow_referenced_files=1)

	def _source_file(self, file_name):
		"""A file of another document, attached before the rule exists."""
		other = frappe.get_doc({"doctype": "ToDo", "description": MARK}).insert(ignore_permissions=True)
		return frappe.get_doc({"doctype": "File", "file_name": file_name, "is_private": 1,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": other.name}).insert(ignore_permissions=True)

	def _reference(self, source):
		"""What the Library button sends: only the file_url."""
		return frappe.get_doc({"doctype": "File", "file_url": source.file_url, "folder": "Home",
			"attached_to_doctype": "ToDo", "attached_to_name": self.todo.name}).insert(
				ignore_permissions=True)

	def test_guide_sections_are_collapsible_and_linked_sections_exist(self):
		html = get_file_attachment_guide()
		for section in ("how-to-write-python-conditions", "allowed-files-specs", "file-size-limit",
				"public-files", "public-only-reject-private-files", "public-only-against-private-only"):
			self.assertIn('<details data-guide-section="{}">'.format(section), html)

	def test_public_rights_section_has_a_red_heading(self):
		self.assertIn('<details data-guide-section="who-can-attach-public-files-when-public-only-wins">'
			'<summary><b class="text-danger">', get_file_attachment_guide())

	def test_guide_needs_system_manager(self):
		self.assertIn("<h1", get_file_attachment_guide())
		frappe.set_user(TEST_USER)
		# frappe.only_for allows every user while tests run
		with patch.dict(frappe.local.flags, {"in_test": False}), self.assertRaises(frappe.PermissionError):
			get_file_attachment_guide()
