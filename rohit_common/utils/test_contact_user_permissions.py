# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""Issue #63: with strict User Permissions, an Address permission must not hide a Contact without Address."""

import unittest
from unittest import mock

import frappe

TEST_USER = "test-contact-perm@example.com"
TEST_ROLE = "Sales User"
TEST_CONTACT = "Perm Test Contact"


class TestContactUserPermissions(unittest.TestCase):
	def setUp(self):
		self.address = frappe.db.get_value("Address", {}, "name")
		if not self.address:
			self.skipTest("No Address on the site")
		self.delete_test_user()
		# One insert with the role: a second save of the User makes Frappe create the Contact of the User
		# again, because the example.com email is removed and the first Contact cannot be found.
		frappe.get_doc(
			{
				"doctype": "User",
				"email": TEST_USER,
				"first_name": "Contact Perm Test",
				"mobile_no": "9999999999",
				"send_welcome_email": 0,
				"roles": [{"role": TEST_ROLE}],
			}
		).insert(ignore_permissions=True)
		customer = frappe.db.get_value("Customer", {}, "name")
		if not customer:
			self.skipTest("No Customer on the site")
		# validate_contact_master needs a phone and a link to a master
		self.contact = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": TEST_CONTACT,
				"phone_nos": [{"phone": "9999999998", "is_primary_mobile_no": 1}],
				"links": [{"link_doctype": "Customer", "link_name": customer}],
			}
		)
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

	@staticmethod
	def delete_test_user():
		"""Deletes the rows of the test. The rollback is not enough: the saves of the User and the Contact commit."""
		for name in frappe.get_all(
			"Contact", or_filters={"user": TEST_USER, "first_name": TEST_CONTACT}, pluck="name"
		):
			frappe.delete_doc("Contact", name, force=1, ignore_permissions=True)
		frappe.db.delete("User Permission", {"user": TEST_USER})
		if frappe.db.exists("User", TEST_USER):
			frappe.delete_doc("User", TEST_USER, force=1, ignore_permissions=True)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		self.delete_test_user()
		frappe.db.commit()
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
