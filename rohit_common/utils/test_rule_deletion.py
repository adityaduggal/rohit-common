# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import os
import time
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_days, now_datetime
from frappe.utils.csvutils import to_csv

from rohit_common.utils import rule_deletion
from rohit_common.utils.file_rules import RULE, clear_rule_cache

MARK = "rule-deletion-test"


class TestRuleDeletion(FrappeTestCase):
	"""
	The rules here match only the documents of this test (Condition or a test folder), so that
	no test can delete a real file from disk.
	"""

	def setUp(self):
		frappe.db.sql("UPDATE `tabFile Attachment Rule` SET enabled = 0, dry_run_status = NULL")
		clear_rule_cache()
		self.commit = patch.object(frappe.db, "commit")
		self.commit.start()
		self.todo = self._todo("Closed")
		self.rule = frappe.get_doc({
			"doctype": RULE, "title": "Test " + frappe.generate_hash(length=8), "enabled": 1,
			"document_types": [{"document_type": "ToDo"}], "condition": 'doc.description == "{}"'.format(MARK),
			"delete_after_days": 30, "deletion_condition": 'doc.status == "Closed"',
		}).insert(ignore_permissions=True)

	def tearDown(self):
		self.commit.stop()
		# Rollback also removes the files that the test wrote to disk
		frappe.db.rollback()
		clear_rule_cache()

	def test_dry_run_lists_files_and_deletes_nothing(self):
		due = self._old_file(self.todo)
		self._old_file(self._todo("Open"))
		new = self._file(self.todo)
		rule = self._dry_run()
		self.assertEqual((rule.dry_run_status, rule.dry_run_matching, rule.dry_run_files), ("Ready", 1, 1))
		self.assertIn(str(due.file_size), rule.dry_run_size)
		content = self._list_content(rule)
		self.assertIn("id-" + due.name, content)
		self.assertNotIn(new.name, content)
		self.assertTrue(frappe.db.exists("File", due.name))

	def test_only_files_left_in_the_list_are_deleted(self):
		removed_from_list, listed = self._old_file(self.todo), self._old_file(self.todo)
		rule = self._dry_run()
		lines = self._list_content(rule).splitlines()
		self._upload(rule, [line for line in lines if removed_from_list.name not in line])
		self._approve(rule)
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self.assertFalse(frappe.db.exists("File", listed.name))
		self.assertTrue(frappe.db.exists("File", removed_from_list.name))
		self.assertEqual(
			frappe.db.get_value(RULE, rule.name, ["dry_run_status", "deleted_files"]), ("Completed", 1))

	def test_dry_run_list_is_approved_without_an_edited_list(self):
		due = self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self.assertFalse(frappe.db.exists("File", due.name))

	def test_added_rows_are_refused(self):
		self._old_file(self.todo)
		rule = self._dry_run()
		lines = self._list_content(rule).splitlines()
		self._upload(rule, lines + ['"id-0000000000","x"'])
		with self.assertRaises(frappe.ValidationError):
			rule_deletion.get_approval_summary(rule.name)

	def test_nothing_is_deleted_without_approval(self):
		due = self._old_file(self.todo)
		self._dry_run()
		self.assertNotIn(self.rule.name, frappe.get_all(
			RULE, filters={"dry_run_status": "Approved"}, pluck="name"))
		self.assertTrue(frappe.db.exists("File", due.name))

	def test_changed_document_is_not_deleted(self):
		due = self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		self.todo.db_set("status", "Open")
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self.assertTrue(frappe.db.exists("File", due.name))

	def test_time_limit_stops_the_run(self):
		due = self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule_deletion.delete_listed_files(rule.name, time.time() - 1)
		self.assertTrue(frappe.db.exists("File", due.name))
		self.assertEqual(frappe.db.get_value(RULE, rule.name, "dry_run_status"), "Approved")

	def test_rule_change_removes_the_approval(self):
		self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule.reload()
		rule.delete_after_days = 60
		rule.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(RULE, rule.name, "dry_run_status"))

	def test_title_change_keeps_the_approval(self):
		self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule.reload()
		rule.title = "Other " + frappe.generate_hash(length=8)
		rule.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value(RULE, rule.name, "dry_run_status"), "Approved")

	def test_a_save_cannot_set_the_approval(self):
		self.rule.reload()
		self.rule.dry_run_status = "Approved"
		self.rule.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(RULE, self.rule.name, "dry_run_status"))

	def test_file_limit_stops_the_dry_run_and_the_next_run_continues(self):
		first, second = self._old_file(self.todo), self._old_file(self.todo)
		with patch.object(rule_deletion, "LIST_LIMIT", 1):
			rule = self._dry_run()
		self.assertIn("Partial", rule.dry_run_coverage)
		self.assertIn(first.name, self._list_content(rule))
		self.assertNotIn(second.name, self._list_content(rule))
		rule = self._dry_run()
		self.assertIn(second.name, self._list_content(rule))
		self.assertNotIn(first.name, self._list_content(rule))
		self.assertFalse(rule.dry_run_cursor)
		self.assertIn(first.name, self._list_content(self._dry_run()))

	def test_time_limit_stops_the_dry_run(self):
		self._old_file(self.todo)
		self._old_file(self.todo)
		with patch.object(rule_deletion, "get_dry_run_minutes", return_value=0):
			rule = self._dry_run()
		self.assertEqual(rule.dry_run_status, "Ready")
		self.assertIn("time limit", rule.dry_run_coverage)
		self.assertTrue(rule.dry_run_cursor)

	def test_rule_change_removes_the_cursor(self):
		self._old_file(self.todo)
		with patch.object(rule_deletion, "LIST_LIMIT", 1):
			rule = self._dry_run()
		rule.delete_after_days = 60
		rule.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(RULE, rule.name, "dry_run_cursor"))

	def test_dry_run_stops_after_a_rule_change(self):
		self._old_file(self.todo)
		self._old_file(self.todo)
		with patch.object(rule_deletion, "get_batch_size", return_value=1), \
				patch.object(rule_deletion, "_is_running", return_value=False) as is_running:
			rule = self._dry_run()
		self.assertEqual(rule.dry_run_status, "Running")
		self.assertEqual(is_running.call_count, 2)

	def test_a_new_dry_run_deletes_an_unused_list(self):
		self._old_file(self.todo)
		first = self._dry_run().dry_run_list
		self._old_file(self.todo)
		second = self._dry_run().dry_run_list
		self.assertFalse(frappe.db.exists("File", {"file_url": first}))
		self.assertTrue(frappe.db.exists("File", {"file_url": second}))

	def test_a_used_list_is_kept(self):
		self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self._old_file(self.todo)
		self._dry_run()
		self.assertEqual(frappe.db.get_value(
			"File", {"file_url": rule.dry_run_list}, "important_document_for_archive"), 1)

	def test_folder_rule_dry_run(self):
		folder = frappe.get_doc({"doctype": "File", "is_folder": 1, "folder": "Home",
			"file_name": MARK + frappe.generate_hash(length=8)}).insert(ignore_permissions=True)
		due = self._age(frappe.get_doc({"doctype": "File", "file_name": "tmp.txt", "is_private": 1,
			"folder": folder.name, "content": frappe.generate_hash()}).insert(ignore_permissions=True))
		self.rule = frappe.get_doc({"doctype": RULE, "title": "Test " + frappe.generate_hash(length=8),
			"enabled": 1, "apply_to": "Folder", "folders": [{"folder": folder.name}],
			"delete_after_days": 30}).insert(ignore_permissions=True)
		rule = self._dry_run()
		self.assertEqual(rule.dry_run_files, 1)
		self.assertIn(due.name, self._list_content(rule))

	def test_deletion_condition_reads_the_file(self):
		self.rule.update({"deletion_condition": "file.file_size > 500 * 1024"})
		self.rule.save(ignore_permissions=True)
		large, small = self._old_file(self.todo), self._old_file(self.todo)
		frappe.db.set_value("File", large.name, "file_size", 600 * 1024, update_modified=False)
		content = self._list_content(self._dry_run())
		self.assertIn(large.name, content)
		self.assertNotIn(small.name, content)

	def test_documents_with_the_same_name_use_their_own_doctype(self):
		note = frappe.get_doc({"doctype": "Note", "title": self.todo.name, "content": MARK}).insert(
			ignore_permissions=True)
		self.assertEqual(note.name, self.todo.name)
		# Only the ToDo meets the Deletion Condition
		self.rule.update({"condition": None,
			"deletion_condition": 'doc.doctype == "ToDo" and doc.name == "{}"'.format(self.todo.name)})
		self.rule.append("document_types", {"document_type": "Note"})
		self.rule.save(ignore_permissions=True)
		due = self._old_file(self.todo)
		kept = self._age(frappe.get_doc({"doctype": "File", "file_name": MARK + "-note.txt",
			"is_private": 1, "content": frappe.generate_hash(), "attached_to_doctype": "Note",
			"attached_to_name": note.name}).insert(ignore_permissions=True))
		content = self._list_content(self._dry_run())
		self.assertIn(due.name, content)
		self.assertNotIn(kept.name, content)

	def test_target_change_removes_the_approval(self):
		# Note has no description or status. These fields exist on both, and keep real files out
		self.rule.update({"condition": None,
			"deletion_condition": 'doc.doctype == "ToDo" and doc.name == "{}"'.format(self.todo.name)})
		self.rule.save(ignore_permissions=True)
		self._old_file(self.todo)
		rule = self._dry_run()
		self._approve(rule)
		rule.reload()
		rule.append("document_types", {"document_type": "Note"})
		rule.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(RULE, rule.name, "dry_run_status"))

	def test_rule_without_targets_lists_nothing(self):
		self._old_file(self.todo)
		self.rule.set("document_types", [])
		self.assertEqual(rule_deletion.get_old_files(self.rule), [])

	def test_zero_days_lists_new_private_files_with_blank_action(self):
		# A Public Only rule refuses new private files, so make the file first
		new = self._file(self.todo)
		self._public_rule()
		rows = rule_deletion._read_rows(self._list_content(self._dry_run()))
		# Frappe reads an empty cell as None
		self.assertEqual(rows[new.name][-2:], ["Private rejected", None])

	def test_days_limit_the_rejected_private_files(self):
		old, new = self._old_file(self.todo), self._file(self.todo)
		self._public_rule(days=30)
		rows = rule_deletion._read_rows(self._list_content(self._dry_run()))
		self.assertEqual(rows[old.name][-2], "Private rejected")
		self.assertNotIn(new.name, rows)

	def test_actions_are_normalised_and_checked(self):
		first, second = self._file(self.todo), self._file(self.todo)
		self._public_rule()
		rule = self._dry_run()
		self._upload_actions(rule, {first.name: " make  public ", second.name: "delete"})
		summary = rule_deletion.get_approval_summary(rule.name)
		self.assertEqual((summary["delete_files"], summary["publish_files"]), (1, 1))
		for actions in ({first.name: "Keep"}, {}):
			self._upload_actions(rule, actions)
			with self.assertRaises(frappe.ValidationError, msg=str(actions)):
				rule_deletion.get_approval_summary(rule.name)

	def test_make_public_is_refused_for_an_age_row(self):
		due = self._old_file(self.todo)
		rule = self._dry_run()
		self._upload_actions(rule, {due.name: "Make Public"})
		with self.assertRaises(frappe.ValidationError):
			rule_deletion.get_approval_summary(rule.name)

	def test_privacy_change_removes_the_approval(self):
		due = self._file(self.todo)
		self._public_rule()
		rule = self._approve_actions({due.name: "Delete"})
		rule.reload()
		rule.specs[0].privacy = "Any"
		rule.delete_after_days = 30
		rule.save(ignore_permissions=True)
		self.assertFalse(frappe.db.get_value(RULE, rule.name, "dry_run_status"))

	def test_each_action_is_done_and_blank_keeps_the_file(self):
		deleted, published, kept = [self._file(self.todo) for _ in range(3)]
		self._public_rule()
		rule = self._approve_actions({deleted.name: "Delete", published.name: "Make Public"})
		self._remove_public_copy(published)
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self.assertFalse(frappe.db.exists("File", deleted.name))
		is_private, url = frappe.db.get_value("File", published.name, ["is_private", "file_url"])
		self.assertEqual(is_private, 0)
		self.assertTrue(url.startswith("/files/"))
		self.assertTrue(os.path.isfile(frappe.get_site_path("public", url.lstrip("/"))))
		self.assertEqual(frappe.db.get_value("File", kept.name, "is_private"), 1)
		self.assertEqual(frappe.db.get_value(
			RULE, rule.name, ["deleted_files", "published_files"]), (1, 1))

	def test_shared_disk_file_is_not_published(self):
		first = self._file(self.todo)
		frappe.get_doc({"doctype": "File", "file_url": first.file_url, "folder": "Home",
			"is_private": 1}).insert(ignore_permissions=True)
		self._public_rule()
		self._publish(first)
		self.assertEqual(frappe.db.get_value("File", first.name, "is_private"), 1)
		self.assertTrue(os.path.isfile(first.get_full_path()))

	def test_name_clash_is_not_overwritten(self):
		private = self._file(self.todo)
		path = self._remove_public_copy(private)
		with open(path, "w") as public_file:
			public_file.write("other")
		self._public_rule()
		self._publish(private)
		with open(path) as public_file:
			self.assertEqual(public_file.read(), "other")
		self.assertEqual(frappe.db.get_value("File", private.name, "is_private"), 1)

	def test_nothing_is_published_without_approval(self):
		private = self._file(self.todo)
		self._public_rule()
		self._dry_run()
		# Not delete_approved_files(): it would also run real approved rules
		self.assertNotIn(self.rule.name, frappe.get_all(
			RULE, filters={"dry_run_status": "Approved"}, pluck="name"))
		self.assertEqual(frappe.db.get_value("File", private.name, "is_private"), 1)

	def test_privacy_removed_after_approval_publishes_nothing(self):
		private = self._file(self.todo)
		self._public_rule()
		rule = self._approve_actions({private.name: "Make Public"})
		frappe.db.set_value("File Attachment Rule Spec", {"parent": rule.name}, "privacy", "Any")
		frappe.clear_document_cache(RULE, rule.name)
		clear_rule_cache()
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)
		self.assertEqual(frappe.db.get_value("File", private.name, "is_private"), 1)

	def _public_rule(self, days=0):
		"""
		Privacy is DocType wide and ignores the Condition, so the Deletion Condition keeps real
		files out of the list.
		"""
		self.rule.reload()
		self.rule.update({"delete_after_days": days, "allow_public": 1,
			"deletion_condition": 'doc.description == "{}"'.format(MARK)})
		self.rule.set("roles", [{"role": "System Manager"}])
		self.rule.set("specs", [{"privacy": "Public Only", "allowed_extensions": "txt"}])
		self.rule.save(ignore_permissions=True)

	def _upload_actions(self, rule, actions):
		"""Attaches the Dry Run List with only these actions filled."""
		rows = rule_deletion._read_rows(self._list_content(rule))
		for file_id, row in rows.items():
			row[-1] = actions.get(file_id, "")
		self._upload(rule, to_csv([rule_deletion.CSV_HEADER] + list(rows.values())).splitlines())

	def _approve_actions(self, actions):
		rule = self._dry_run()
		self._upload_actions(rule, actions)
		self._approve(rule)
		return rule

	def _publish(self, file_doc):
		rule = self._approve_actions({file_doc.name: "Make Public"})
		rule_deletion.delete_listed_files(rule.name, time.time() + 60)

	def _remove_public_copy(self, file_doc):
		"""A rollback does not remove a published file from disk. Returns its public path."""
		path = frappe.get_site_path("public", "files", file_doc.file_url.rsplit("/", 1)[-1])
		self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
		return path

	def _list_content(self, rule):
		return frappe.get_doc("File", {"file_url": rule.dry_run_list}).get_content()

	def _todo(self, status):
		return frappe.get_doc({"doctype": "ToDo", "description": MARK, "status": status}).insert(
			ignore_permissions=True)

	def _file(self, todo):
		name = "{0}-{1}.txt".format(MARK, frappe.generate_hash(length=8))
		return frappe.get_doc({"doctype": "File", "file_name": name, "is_private": 1,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": todo.name}).insert(ignore_permissions=True)

	def _old_file(self, todo):
		return self._age(self._file(todo))

	def _age(self, file_doc):
		frappe.db.set_value("File", file_doc.name, "creation", add_days(now_datetime(), -31),
			update_modified=False)
		return file_doc

	def _dry_run(self):
		rule_deletion.run_dry_run(self.rule.name)
		return frappe.get_doc(RULE, self.rule.name)

	def _upload(self, rule, lines):
		file_doc = frappe.get_doc({"doctype": "File", "file_name": MARK + "-edited.csv",
			"is_private": 1, "content": "\n".join(lines), "attached_to_doctype": RULE,
			"attached_to_name": rule.name}).insert(ignore_permissions=True)
		rule.reload()
		rule.deletion_list = file_doc.file_url
		rule.save(ignore_permissions=True)

	def _approve(self, rule):
		summary = rule_deletion.get_approval_summary(rule.name)
		rule_deletion.approve_deletion(rule.name, summary["hash"])
