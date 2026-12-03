# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
import unittest

import frappe
from frappe.utils import add_months

from erpnext.accounts.report.general_ledger import general_ledger
from rohit_common.rohit_common.report.general_ledger_rigpl.general_ledger_rigpl import (
	COLUMN_WIDTHS,
	execute,
)


class TestGeneralLedgerRIGPL(unittest.TestCase):
	"""Reads the GL Entry rows of the test site. Writes nothing."""

	def setUp(self):
		entry = get_latest_party_entry()
		if not entry:
			self.skipTest("No GL Entry with a party on this site")
		self.account = entry.account
		self.voucher_no = entry.voucher_no
		self.filters = get_filters(entry)

	def test_columns_without_account_filter(self):
		columns, _data = execute(self.filters.copy())
		expected = [(name, width) for name, width in COLUMN_WIDTHS.items() if name != "account"]
		self.assertEqual([(column["fieldname"], column["width"]) for column in columns], expected)

	def test_account_is_second_column_with_account_filter(self):
		columns, _data = execute(self.filters_with_account())
		self.assertEqual(
			[(column["fieldname"], column["width"]) for column in columns], list(COLUMN_WIDTHS.items())
		)
		self.assertEqual(columns[1]["fieldname"], "account")

	def test_account_column_shows_with_voucher_filter(self):
		columns, _data = execute(frappe._dict(self.filters, voucher_no=self.voucher_no))
		self.assertEqual(columns[1]["fieldname"], "account")

	def test_cost_center_column_is_on_screen(self):
		columns, _data = execute(self.filters.copy())
		self.assertIn("cost_center", [column["fieldname"] for column in columns])

	def test_columns_keep_general_ledger_order(self):
		columns, _data = execute(self.filters_with_account())
		standard, _data = general_ledger.execute(self.filters_with_account())
		standard = [column["fieldname"] for column in standard]
		ours = [column["fieldname"] for column in columns]
		self.assertEqual(ours, sorted(ours, key=standard.index))

	def test_summary_rows_have_a_label_without_account_column(self):
		_columns, data = execute(self.filters.copy())
		labels = [row["voucher_type"] for row in data if not row.get("posting_date") and row.get("account")]
		self.assertEqual(labels, ["Opening", "Total", "Closing (Opening + Total)"])

	def test_rows_equal_general_ledger_with_account_filter(self):
		_columns, data = execute(self.filters_with_account())
		_columns, expected = general_ledger.execute(self.filters_with_account())
		self.assertEqual(entry_rows(data), entry_rows(expected))
		# Opening and Closing differ in Debit and Credit, not in Balance
		self.assertEqual(len(data), len(expected))
		for ours, standard in zip(data, expected):
			self.assertAlmostEqual(ours.get("balance", 0), standard.get("balance", 0), places=2)

	def filters_with_account(self):
		return frappe._dict(self.filters, account=[self.account])

	def test_no_filters_gives_empty_report(self):
		self.assertEqual(execute(None), ([], []))


def entry_rows(data):
	return [row for row in data if row.get("posting_date")]


def get_latest_party_entry():
	entries = frappe.get_all(
		"GL Entry",
		filters={"party_type": "Customer", "is_cancelled": 0},
		fields=["company", "account", "party_type", "party", "posting_date", "voucher_no"],
		order_by="posting_date desc",
		limit=1,
	)
	return entries[0] if entries else None


def get_filters(entry):
	return frappe._dict(
		company=entry.company,
		party_type=entry.party_type,
		party=[entry.party],
		from_date=str(add_months(entry.posting_date, -1)),
		to_date=str(entry.posting_date),
		group_by="Group by Voucher (Consolidated)",
		include_default_book_entries=1,
		include_dimensions=1,
	)
