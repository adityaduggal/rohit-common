# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import os
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from rohit_common.utils.file_checks import before_submit
from rohit_common.utils.file_privacy import get_winner, matches_extension
from rohit_common.utils.file_rules import RULE, TARGET_TABLES, clear_rule_cache

# The user is made by TestFileAttachmentRule too
TEST_USER = "test-file-rule@example.com"
MARK = "file-privacy-test"
CONFLICT_GUIDE = "public-only-against-private-only"


class TestFilePrivacy(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("User", TEST_USER):
			frappe.get_doc({"doctype": "User", "email": TEST_USER, "first_name": "File Rule Test",
				"mobile_no": "9999999998", "send_welcome_email": 0}).insert(ignore_permissions=True)
			frappe.db.commit()

	def setUp(self):
		# Only the rules made by a test must match
		frappe.db.sql("UPDATE `tabFile Attachment Rule` SET enabled = 0")
		clear_rule_cache()
		# A commit would leave the real rules disabled
		self.commit = patch.object(frappe.db, "commit")
		self.commit.start()
		self.todo = frappe.get_doc({"doctype": "ToDo", "description": MARK}).insert(ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		self.commit.stop()
		# Rollback also removes the files that the test wrote to disk
		frappe.db.rollback()
		clear_rule_cache()

	def test_star_case_and_compound_extensions(self):
		self.assertTrue(matches_extension("PHOTO.JPG", ["jpg"]))
		self.assertTrue(matches_extension("a.tar.gz", ["tar.gz"]))
		self.assertTrue(matches_extension("a.tar.gz", ["gz"]))
		self.assertTrue(matches_extension("noextension", ["*"]))
		self.assertTrue(matches_extension("a.pdf", []))
		self.assertFalse(matches_extension("a.pdfx", ["pdf"]))

	def test_no_public_only_row_means_no_winner(self):
		self._rule(specs=[self._row("Private Only", "pdf")])
		self.assertIsNone(get_winner(("DocType", "ToDo"), "a.pdf"))

	def test_priority_wins_in_both_directions(self):
		public = self._rule(priority=5, condition='doc.description == "x"', **self._public("jpg"))
		private = self._rule(priority=1, specs=[self._row("Private Only", "jpg")])
		winner = get_winner(("DocType", "ToDo"), "a.jpg")
		self.assertEqual((winner.rule, winner.privacy), (public.name, "Public Only"))
		self.assertEqual([row.rule for row in winner.overridden], [private.name])
		private.priority = 9
		private.save(ignore_permissions=True)
		self.assertEqual(get_winner(("DocType", "ToDo"), "a.jpg").privacy, "Private Only")

	def test_folder_inheritance_needs_include_subfolders(self):
		parent = self._folder("Home")
		child = self._folder(parent)
		rule = self._folder_rule(parent, "Public Only", include_subfolders=0)
		self.assertIsNone(get_winner(("Folder", child), "a.jpg"))
		rule.include_subfolders = 1
		rule.save(ignore_permissions=True)
		self.assertEqual(get_winner(("Folder", child), "a.jpg").rule, rule.name)
		private = self._folder_rule(child, "Private Only", priority=5)
		self.assertEqual(get_winner(("Folder", child), "a.jpg").rule, private.name)

	def test_public_only_needs_extensions_public_and_role(self):
		for values in (self._public(""), dict(self._public("jpg"), allow_public=0),
				dict(self._public("jpg"), roles=[])):
			with self.assertRaises(frappe.ValidationError, msg=str(values)):
				self._rule(**values)

	def test_equal_priority_conflict_blocks_and_names_the_other_rule(self):
		first = self._rule(**self._public("jpg"))
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._rule(specs=[self._row("Private Only", "*")])
		self.assertIn(first.name, str(ctx.exception))

	def test_both_settings_in_one_rule_are_refused(self):
		values = self._public("jpg")
		values["specs"].append(self._row("Private Only", "jpg"))
		with self.assertRaises(frappe.ValidationError):
			self._rule(**values)

	def test_conflict_message_says_who_wins(self):
		winner = self._rule(priority=5, **self._public("jpg"))
		frappe.clear_messages()
		loser = self._rule(specs=[self._row("Private Only", "jpg")])
		text = str(frappe.get_message_log())
		for part in (winner.name, loser.name, "priority 5", "private files are rejected",
				CONFLICT_GUIDE):
			self.assertIn(part, text)

	def test_conflict_with_two_shared_targets_is_one_message(self):
		self._rule(priority=5, document_types=["ToDo", "Note"], **self._public("jpg"))
		frappe.clear_messages()
		self._rule(document_types=["ToDo", "Note"], specs=[self._row("Private Only", "jpg")])
		text = str(frappe.get_message_log())
		self.assertEqual(text.count("private files are rejected"), 1)
		self.assertIn("ToDo, Note", text)

	def test_deletion_condition_with_zero_days_needs_public_only(self):
		self._rule(deletion_condition='doc.status == "Closed"', **self._public("jpg"))

	def test_private_upload_is_rejected_also_without_a_matching_rule(self):
		self._rule(condition='doc.description == "other"', **self._public("jpg"))
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._attach("a.jpg", is_private=1)
		self.assertIn(CONFLICT_GUIDE, str(ctx.exception))
		self._attach("a.txt", is_private=1)

	def test_only_the_matching_rule_gives_public_rights(self):
		self._rule(priority=5, condition='doc.description == "other"', **self._public("jpg"))
		self._rule(specs=[])
		for is_private in (0, 1):
			with self.assertRaises(frappe.ValidationError, msg=str(is_private)):
				self._attach("a.jpg", is_private=is_private)

	def test_change_to_private_is_rejected(self):
		self._rule(**self._public("jpg"))
		doc = self._attach("a.jpg", is_private=0)
		path = doc.get_full_path()
		doc.is_private = 1
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)
		self.assertTrue(os.path.isfile(path))

	def test_submit_rejects_an_older_private_file(self):
		self._attach("a.jpg", is_private=1)
		self._rule(**self._public("jpg"))
		with self.assertRaises(frappe.ValidationError):
			before_submit(self.todo)

	def test_move_of_a_private_file_is_rejected(self):
		target = self._folder("Home")
		self._folder_rule(target, "Public Only")
		moved = frappe.get_doc({"doctype": "File", "file_name": "a.jpg", "is_private": 1,
			"folder": self._folder("Home"), "content": frappe.generate_hash()}).insert(
				ignore_permissions=True)
		moved.folder = target
		with self.assertRaises(frappe.ValidationError):
			moved.save(ignore_permissions=True)

	def test_convert_flag_cannot_make_a_rejected_private_file(self):
		self._rule(**self._public("*"))
		doc = frappe.get_doc({"doctype": "File", "file_name": "print.pdf", "is_private": 0,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": self.todo.name})
		doc.flags.convert_to_private = True
		frappe.set_user(TEST_USER)
		with self.assertRaises(frappe.ValidationError):
			doc.insert(ignore_permissions=True)

	def test_confirmed_conversion_obeys_a_private_only_winner(self):
		self._rule(priority=1, **self._public("txt"))
		self._rule(priority=5, allow_public=1, roles=[{"role": "System Manager"}],
			specs=[self._row("Private Only", "txt")])
		doc = frappe.get_doc({"doctype": "File", "file_name": "a.txt", "is_private": 0,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": self.todo.name})
		doc.flags.convert_to_private = True
		doc.insert(ignore_permissions=True)
		self.assertEqual(doc.is_private, 1)
		self.assertTrue(doc.file_url.startswith("/private/"))

	def test_change_to_public_needs_the_rights_of_the_matching_rule(self):
		doc = self._attach("a.txt", is_private=1)
		doc.is_private = 0
		with self.assertRaises(frappe.ValidationError):
			doc.save(ignore_permissions=True)

	def _rule(self, **kwargs):
		values = {"doctype": RULE, "title": "Test Rule " + frappe.generate_hash(length=8),
			"document_types": ["ToDo"], "enabled": 1}
		values.update(kwargs)
		for _child, fieldname, key in TARGET_TABLES.values():
			if fieldname in values:
				values[fieldname] = [{key: target} for target in values[fieldname]]
		return frappe.get_doc(values).insert(ignore_permissions=True)

	def _public(self, extensions):
		return {"allow_public": 1, "roles": [{"role": "System Manager"}],
			"specs": [self._row("Public Only", extensions)]}

	def _row(self, privacy, extensions):
		return {"privacy": privacy, "allowed_extensions": extensions}

	def _folder(self, parent):
		return frappe.get_doc({"doctype": "File", "is_folder": 1, "folder": parent,
			"file_name": MARK + frappe.generate_hash(length=8)}).insert(ignore_permissions=True).name

	def _folder_rule(self, folder, privacy, priority=0, include_subfolders=1):
		values = self._public("jpg") if privacy == "Public Only" \
			else {"specs": [self._row(privacy, "jpg")]}
		return self._rule(apply_to="Folder", folders=[folder], document_types=[], priority=priority,
			include_subfolders=include_subfolders, **values)

	def _attach(self, file_name, is_private):
		return frappe.get_doc({"doctype": "File", "file_name": file_name, "is_private": is_private,
			"content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
			"attached_to_name": self.todo.name}).insert(ignore_permissions=True)
