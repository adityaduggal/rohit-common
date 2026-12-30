# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
The ERP HTTP call is stubbed, and most tests also stub the ERP login. The Sales Invoices, the
Rohit Settings values and the writes are real, and are rolled back after each test.

Run: bench --site dev-rb-v12 run-tests --module rohit_common.rohit_common.scheduled_tasks.test_auto_update_from_erp
"""

import json
import unittest
from unittest.mock import MagicMock, patch

import frappe
import requests
from frappe.tests.utils import FrappeTestCase
from frappe.utils.password import remove_encrypted_password, set_encrypted_password

from rohit_common.rohit_common.erpnext_api.erpnext_api_common import get_login_details
from rohit_common.rohit_common.scheduled_tasks import auto_update_from_erp
from rohit_common.rohit_common.scheduled_tasks.auto_update_from_erp import (
	EXPORT_UPDATE_FAILURE_TITLE,
	update_export_invoices,
)

LOGIN = ("https://erp.example.test", {"Authorization": "token x:y"})
ERP_API = "rohit_common.rohit_common.erpnext_api.erpnext_api_common"
API_USER = "api-user@example.test"


def _response(data=None, not_json=False):
	response = MagicMock()
	if not_json:
		response.json.side_effect = json.JSONDecodeError("Expecting value", "<html>", 0)
	else:
		response.json.return_value = {"data": data}
	return response


def _reply(status, body=None):
	"""A real requests.Response, so that raise_for_status() runs"""
	response = requests.Response()
	response.status_code = status
	response._content = json.dumps(body or {}).encode()
	return response


def _last_error():
	errors = frappe.get_all(
		"Error Log",
		filters={"method": EXPORT_UPDATE_FAILURE_TITLE},
		fields=["error"],
		order_by="creation desc",
		limit=1,
	)
	return errors[0].error if errors else ""


class TestUpdateExportInvoices(unittest.TestCase):
	def setUp(self):
		self.invoices = frappe.get_all(
			"Sales Invoice",
			filters={"docstatus": 1},
			fields=["name", "amended_from", "shipping_bill_number", "shipping_bill_date"],
			limit=2,
		)
		if len(self.invoices) < 2:
			self.skipTest("Needs 2 submitted Sales Invoices on the site")

	def tearDown(self):
		frappe.db.rollback()

	def _run(self, responses):
		pending = [frappe._dict(name=inv.name, amended_from=None) for inv in self.invoices]
		with patch.object(
			auto_update_from_erp, "_pending_export_invoices", return_value=pending
		), patch.object(auto_update_from_erp, "get_login_details", return_value=LOGIN), patch(
			ERP_API + ".get_login_details", return_value=LOGIN
		), patch(ERP_API + ".requests.get", side_effect=responses) as mock_get:
			update_export_invoices()
		return mock_get

	def test_non_json_response_continues_with_next_invoice(self):
		first, second = self.invoices
		mock_get = self._run(
			[
				_response(not_json=True),
				_response(
					[
						{
							"name": second.name,
							"shipping_bill_number": "SB-22-TEST",
							"shipping_bill_date": "2026-10-01",
						}
					]
				),
			]
		)

		self.assertEqual(mock_get.call_count, 2)
		updated = frappe.db.get_value(
			"Sales Invoice", second.name, ["shipping_bill_number", "shipping_bill_date"], as_dict=1
		)
		self.assertEqual(updated.shipping_bill_number, "SB-22-TEST")
		self.assertEqual(str(updated.shipping_bill_date), "2026-10-01")
		self.assertEqual(
			frappe.db.get_value("Sales Invoice", first.name, "shipping_bill_number"),
			first.shipping_bill_number,
		)

		error = frappe.get_all(
			"Error Log",
			filters={"method": EXPORT_UPDATE_FAILURE_TITLE},
			fields=["error"],
			order_by="creation desc",
			limit=1,
		)
		self.assertTrue(error)
		self.assertIn(f"{first.name}: JSONDecodeError", error[0].error)

	def test_remote_row_without_shipping_bill_is_not_written(self):
		first, _second = self.invoices
		self._run(
			[
				_response([{"name": first.name, "shipping_bill_number": None, "shipping_bill_date": None}]),
				_response([]),
			]
		)

		self.assertEqual(
			frappe.db.get_value("Sales Invoice", first.name, "shipping_bill_number"),
			first.shipping_bill_number,
		)


class TestRejectedERPLogin(FrappeTestCase):
	"""Issue #69: a rejected login gives one Error Log that states the cause"""

	def setUp(self):
		frappe.db.delete("Error Log", {"method": EXPORT_UPDATE_FAILURE_TITLE})

	def tearDown(self):
		frappe.db.rollback()

	def _run(self, responses):
		pending = [frappe._dict(name=name, amended_from=None) for name in ("TEST-SI-69-A", "TEST-SI-69-B")]
		with patch.object(
			auto_update_from_erp, "_pending_export_invoices", return_value=pending
		), patch.object(auto_update_from_erp, "get_login_details", return_value=LOGIN), patch(
			ERP_API + ".get_login_details", return_value=LOGIN
		), patch(ERP_API + ".requests.get", side_effect=responses) as mock_get:
			update_export_invoices()
		return mock_get

	def _assert_stopped(self, mock_get, calls, message):
		self.assertEqual(mock_get.call_count, calls)
		error = _last_error()
		self.assertIn(message, error)
		self.assertNotIn("TEST-SI-69", error)
		self.assertNotIn(LOGIN[0], error)
		self.assertNotIn("x:y", error)

	def test_401_stops_without_a_probe(self):
		mock_get = self._run([_reply(401)])
		self._assert_stopped(mock_get, 1, "rejected the API key or secret")

	def test_403_with_rejected_probe_blames_the_secret(self):
		mock_get = self._run([_reply(403), _reply(403)])
		self._assert_stopped(mock_get, 2, "rejected the API secret")
		self.assertTrue(mock_get.call_args.kwargs["url"].endswith("frappe.auth.get_logged_user"))

	def test_403_with_accepted_probe_blames_the_role(self):
		mock_get = self._run([_reply(403), _reply(200, {"message": API_USER})])
		self._assert_stopped(mock_get, 2, f"API user {API_USER} cannot read Sales Invoice")

	def test_403_with_failed_probe_is_still_reported(self):
		mock_get = self._run([_reply(403), requests.ConnectionError(LOGIN[0])])
		self._assert_stopped(mock_get, 2, "login check failed: ConnectionError")

	def test_other_status_names_status_and_exc_type(self):
		mock_get = self._run([_reply(500, {"exc_type": "ValidationError"}), _reply(502)])

		self.assertEqual(mock_get.call_count, 2)
		error = _last_error()
		self.assertIn("TEST-SI-69-A: HTTPError 500 ValidationError", error)
		self.assertIn("TEST-SI-69-B: HTTPError 502", error)


class TestEmptyERPSecret(FrappeTestCase):
	"""Issue #69: api_secret is a Password field, and an empty one is reported"""

	def setUp(self):
		frappe.db.delete("Error Log", {"method": EXPORT_UPDATE_FAILURE_TITLE})
		# Raw write on purpose: the test sets the stored row, not the Password store.
		# nosemgrep
		frappe.db.set_value(
			"Rohit Settings",
			None,
			{"erpnext_app_base_link": LOGIN[0], "api_key": "test-key", "api_secret": ""},
		)
		remove_encrypted_password("Rohit Settings", "Rohit Settings", "api_secret")

	def tearDown(self):
		frappe.db.rollback()

	def test_empty_secret_sends_no_request(self):
		with patch(ERP_API + ".requests.get") as mock_get:
			update_export_invoices()

		mock_get.assert_not_called()
		self.assertIn("API secret is empty", _last_error())

	def test_secret_is_read_from_the_password_store(self):
		set_encrypted_password("Rohit Settings", "Rohit Settings", "test-secret", "api_secret")
		# Writes the mask that a save leaves in the row.
		# nosemgrep
		frappe.db.set_value("Rohit Settings", None, "api_secret", "*" * 11)

		self.assertEqual(get_login_details()[1], {"Authorization": "token test-key:test-secret"})
