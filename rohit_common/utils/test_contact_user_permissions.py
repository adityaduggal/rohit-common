# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""Issue #63: with strict User Permissions, an Address permission must not hide a Contact without Address."""

import unittest
from unittest import mock

import frappe

TEST_USER = "test-contact-perm@example.com"
TEST_ROLE = "Sales User"


class TestContactUserPermissions(unittest.TestCase):
	def setUp(self):
		self.address = frappe.db.get_value("Address", {}, "name")
		if not self.address:
			self.skipTest("No Address on the site")
		if not frappe.db.exists("User", TEST_USER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": TEST_USER,
					"first_name": "Contact Perm Test",
					"mobile_no": "9999999999",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", TEST_USER).add_roles(TEST_ROLE)
		self.contact = frappe.get_doc({"doctype": "Contact", "first_name": "Perm Test Contact"})
		self.contact.insert(ignore_permissions=True)
		for allow, value in (("Address", self.address), ("Contact", self.contact.name)):
			frappe.get_doc(
				{
					"doctype": "User Permission",
					"user": TEST_USER,
					"allow": allow,
					"for_value": value,
					"apply_to_all_doctypes": 1,
				}
			).insert(ignore_permissions=True)
		frappe.clear_cache(user=TEST_USER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache(user=TEST_USER)

	def test_address_link_ignores_user_permissions(self):
		self.assertEqual(frappe.get_meta("Contact").get_field("address").ignore_user_permissions, 1)

	def test_contact_without_address_is_visible_with_strict_permissions(self):
		real = frappe.get_system_settings

		def strict_on(key, *args, **kwargs):
			return 1 if key == "apply_strict_user_permissions" else real(key, *args, **kwargs)

		with mock.patch("frappe.get_system_settings", side_effect=strict_on):
			self.assertTrue(frappe.has_permission("Contact", "read", self.contact.name, user=TEST_USER))
			frappe.set_user(TEST_USER)
			self.assertIn(self.contact.name, frappe.get_list("Contact", pluck="name"))
