# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import os
import unittest

import frappe
from frappe.core.doctype.file.file import get_content_hash
from frappe.utils import get_files_path

from rohit_common.core.file import (
	FILE_INDEXES,
	SEARCH_LIMIT,
	add_file_indexes,
	check_and_move_file,
	check_other_files_with_same_file,
	custom_file_permissions,
	delete_file_dt,
	get_files_by_search_text,
)
from rohit_common.utils.query_guard import assert_max_queries
from rohit_common.utils.rohit_common_utils import check_system_manager

TEST_USER = "test-file-perm@example.com"
QUOTE_FILE_NAME = "test-o'brien-file.txt"
PUBLIC_FILE_NAME = "test-public-only-url.txt"


class TestFileHooks(unittest.TestCase):
	"""Issue #21: File permission hook and File SQL."""

	@classmethod
	def setUpClass(cls):
		if not frappe.db.exists("User", TEST_USER):
			frappe.get_doc({
				"doctype": "User",
				"email": TEST_USER,
				"first_name": "File Perm Test",
				"mobile_no": "9999999999",
				"send_welcome_email": 0,
			}).insert(ignore_permissions=True)
		frappe.db.commit()

	def setUp(self):
		self._hard_delete()

	def tearDown(self):
		self._hard_delete()
		frappe.db.commit()

	def _hard_delete(self):
		frappe.db.delete("File", {"file_name": QUOTE_FILE_NAME})
		path = get_files_path(QUOTE_FILE_NAME, is_private=1)
		if os.path.exists(path):
			os.remove(path)

	def _private_file(self, **kwargs):
		doc = frappe.get_doc(dict({
			"doctype": "File",
			"file_name": QUOTE_FILE_NAME,
			"is_private": 1,
			"content": "test content",
		}, **kwargs)).insert(ignore_permissions=True)
		frappe.db.commit()
		return doc

	def test_file_name_with_quote_saves(self):
		doc = self._private_file()
		doc.save(ignore_permissions=True)
		self.assertEqual(check_other_files_with_same_file(doc), 0)

	def test_check_system_manager_with_quote_in_user(self):
		self.assertEqual(check_system_manager("a'b@example.com"), 0)
		self.assertEqual(check_system_manager("Administrator"), 1)

	def test_public_file_permission_needs_no_share_lookup(self):
		doc = frappe._dict({"doctype": "File", "name": "x", "is_private": 0, "owner": "Administrator"})
		custom_file_permissions(doc, "read", TEST_USER)
		with assert_max_queries(0, test_case=self):
			self.assertTrue(custom_file_permissions(doc, "read", TEST_USER))

	def test_private_file_permission_query_count(self):
		doc = self._private_file()
		custom_file_permissions(doc, "read", TEST_USER)
		# The DocShare lookup only
		with assert_max_queries(1, test_case=self):
			self.assertFalse(custom_file_permissions(doc, "read", TEST_USER))

	def test_attached_file_checks_the_passed_user(self):
		# Only System Manager can read Rohit Settings. A site can change the ToDo permissions.
		doc = self._private_file(attached_to_doctype="Rohit Settings", attached_to_name="Rohit Settings")
		# The session user is Administrator, but the test user cannot read the document
		self.assertFalse(custom_file_permissions(doc, "read", TEST_USER))
		self.assertTrue(custom_file_permissions(doc, "read", "Administrator"))


class TestFileDeletion(unittest.TestCase):
	"""Search for other users of a disk file, deletion and restore."""

	def setUp(self):
		self.name = "test-del-" + frappe.generate_hash(length=8) + ".txt"
		self.paths = [get_files_path(name, is_private=private)
			for name in (self.name, "x" + self.name) for private in (0, 1)]

	def tearDown(self):
		frappe.db.rollback()
		frappe.db.delete("File", {"file_name": ["like", "%" + self.name]})
		for path in self.paths:
			if os.path.exists(path):
				os.remove(path)
		frappe.db.commit()

	def _record(self, file_url=None, **values):
		"""A File record without hooks, so that a test can set any URL."""
		doc = frappe.get_doc(dict({"doctype": "File", "name": frappe.generate_hash(length=10),
			"file_name": self.name, "is_private": 1, "file_available_on_server": 1,
			"file_url": file_url or "/private/files/" + self.name}, **values))
		doc.db_insert()
		return doc

	def _write(self, is_private=1):
		path = get_files_path(self.name, is_private=is_private)
		with open(path, "w") as f:
			f.write("test content")
		return path

	def test_same_url_is_another_user(self):
		doc = self._record()
		self._record("private/files/" + self.name)
		self.assertEqual(check_other_files_with_same_file(doc), 1)

	def test_http_url_with_the_same_name_is_another_user(self):
		doc = self._record()
		self._record("https://example.com/private/files/" + self.name)
		self.assertEqual(check_other_files_with_same_file(doc), 1)

	def test_longer_name_is_not_another_user(self):
		doc = self._record()
		self._record("/private/files/x" + self.name, file_name="x" + self.name)
		self.assertEqual(check_other_files_with_same_file(doc), 0)

	def test_delete_removes_the_disk_file(self):
		path, doc = self._write(), self._record()
		self.assertTrue(delete_file_dt(doc))
		self.assertFalse(os.path.exists(path))
		self.assertFalse(frappe.db.exists("File", doc.name))

	def test_delete_keeps_a_shared_disk_file(self):
		path, doc = self._write(), self._record()
		self._record()
		self.assertTrue(delete_file_dt(doc))
		self.assertTrue(os.path.exists(path))

	def test_delete_of_a_missing_disk_file(self):
		for available in (0, 1):
			doc = self._record(file_available_on_server=available)
			self.assertTrue(delete_file_dt(doc))
			self.assertFalse(frappe.db.exists("File", doc.name))

	def test_archive_file_is_kept(self):
		path = self._write()
		doc = self._record(important_document_for_archive=1)
		self.assertFalse(delete_file_dt(doc))
		self.assertTrue(os.path.exists(path))

	def test_content_in_the_other_folder_comes_back(self):
		public_path = self._write(is_private=0)
		doc = self._record(content_hash=get_content_hash(b"test content"))
		check_and_move_file(doc)
		self.assertFalse(os.path.exists(public_path))
		self.assertTrue(os.path.exists(get_files_path(self.name, is_private=1)))

	def test_search_returns_a_limited_list_with_names(self):
		for _count in range(SEARCH_LIMIT + 1):
			self._record()
		rows = get_files_by_search_text(self.name)
		self.assertEqual(len(rows), SEARCH_LIMIT)
		self.assertTrue(rows[0].name)

	def test_indexes_exist(self):
		add_file_indexes()
		for index_name in FILE_INDEXES:
			self.assertTrue(frappe.db.has_index("tabFile", index_name))


class TestPublicFileConversion(unittest.TestCase):
	"""Issue #28: File with only file_url, made by a user without a public-file role."""

	def setUp(self):
		self.public_path = get_files_path(PUBLIC_FILE_NAME)
		self.private_path = get_files_path(PUBLIC_FILE_NAME, is_private=1)
		with open(self.public_path, "w") as f:
			f.write("test content")
		frappe.set_user(TEST_USER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete("File", {"file_name": PUBLIC_FILE_NAME})
		for path in (self.public_path, self.private_path):
			if os.path.exists(path):
				os.remove(path)
		frappe.db.commit()

	def _file_doc(self, url, **flags):
		doc = frappe.get_doc({"doctype": "File", "file_url": url})
		doc.flags.ignore_permissions = True
		doc.flags.update(flags)
		return doc

	def test_unconfirmed_conversion_throws_clear_error(self):
		with self.assertRaises(frappe.ValidationError) as ctx:
			self._file_doc("/files/" + PUBLIC_FILE_NAME).insert()
		self.assertIn(PUBLIC_FILE_NAME, str(ctx.exception))
		self.assertTrue(os.path.exists(self.public_path))

	def test_confirmed_conversion_moves_the_file(self):
		doc = self._file_doc("/files/" + PUBLIC_FILE_NAME, convert_to_private=1).insert()
		self.assertEqual(doc.file_url, "/private/files/" + PUBLIC_FILE_NAME)
		self.assertEqual(doc.is_private, 1)
		self.assertFalse(os.path.exists(self.public_path))
		self.assertTrue(os.path.exists(self.private_path))

	def test_private_url_stays_private(self):
		os.rename(self.public_path, self.private_path)
		doc = self._file_doc("/private/files/" + PUBLIC_FILE_NAME).insert()
		self.assertEqual(doc.is_private, 1)
		self.assertEqual(doc.file_url, "/private/files/" + PUBLIC_FILE_NAME)

	def test_no_file_name_and_no_url_does_not_crash(self):
		doc = frappe._dict(file_name=None, file_url=None, flags=frappe._dict())
		from rohit_common.core.file import convert_to_private
		convert_to_private(doc, "test")
		self.assertFalse(doc.get("is_private"))
