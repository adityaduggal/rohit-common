# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
import unittest

import frappe
from frappe.utils import getdate

from erpnext.accounts.report.general_ledger import general_ledger
from rohit_common.utils.general_ledger import apply_patch

SETTLED = "Test Settled Account"
OPEN = "Test Open Account"


class TestNetOpeningAndClosing(unittest.TestCase):
	"""Runs the ERPNext report functions on rows made here. Reads no GL Entry."""

	def setUp(self):
		apply_patch()
		general_ledger.update_translations()

	def test_settled_balance_opens_at_zero(self):
		data = get_report_rows([gle(SETTLED, "2025-05-01", debit=500), gle(SETTLED, "2025-06-01", credit=500)])
		self.assert_row(data[0], debit=0, credit=0, balance=0)

	def test_debit_balance_opens_on_debit_side_only(self):
		data = get_report_rows([gle(OPEN, "2025-05-01", debit=800), gle(OPEN, "2025-06-01", credit=300)])
		self.assert_row(data[0], debit=500, credit=0, balance=500)
		self.assertEqual(data[0].debit_in_account_currency, 500)
		self.assertEqual(data[0].credit_in_account_currency, 0)

	def test_credit_balance_opens_on_credit_side_only(self):
		data = get_report_rows([gle(OPEN, "2025-05-01", debit=100), gle(OPEN, "2025-06-01", credit=300)])
		self.assert_row(data[0], debit=0, credit=200, balance=-200)

	def test_period_total_stays_gross_and_closing_is_net(self):
		data = get_report_rows(
			[
				gle(OPEN, "2025-05-01", debit=500),
				gle(OPEN, "2026-04-10", debit=100),
				gle(OPEN, "2026-04-20", credit=40),
			]
		)
		total, closing = data[-2], data[-1]
		self.assert_row(total, debit=100, credit=40, balance=60)
		self.assert_row(closing, debit=560, credit=0, balance=560)

	def test_group_by_account_nets_each_account(self):
		data = get_report_rows(
			[
				gle(SETTLED, "2025-05-01", debit=500),
				gle(SETTLED, "2025-06-01", credit=500),
				gle(SETTLED, "2026-04-10", debit=70),
				gle(OPEN, "2025-05-01", credit=900),
				gle(OPEN, "2025-06-01", debit=100),
				gle(OPEN, "2026-04-10", debit=10),
			],
			group_by="Group by Account",
		)
		openings = [row for row in data if row.get("account") == "'Opening'"]
		self.assertEqual([(row.debit, row.credit) for row in openings], [(0, 800), (0, 0), (0, 800)])
		closings = [row for row in data if row.get("account") == "'Closing (Opening + Total)'"]
		self.assertEqual([(row.debit, row.credit) for row in closings], [(70, 0), (0, 790), (0, 720)])

	def assert_row(self, row, debit, credit, balance):
		self.assertEqual((row.debit, row.credit, row.balance), (debit, credit, balance))


def get_report_rows(entries, group_by="Group by Voucher (Consolidated)"):
	filters = frappe._dict(from_date="2026-04-01", to_date="2026-04-30", group_by=group_by)
	data = general_ledger.get_data_with_opening_closing(filters, {}, [], entries)
	return general_ledger.get_result_as_list(data, filters)


def gle(account, posting_date, debit=0.0, credit=0.0):
	return frappe._dict(
		account=account,
		posting_date=getdate(posting_date),
		voucher_type="Journal Entry",
		voucher_no=f"{account}-{posting_date}",
		debit=debit,
		credit=credit,
		debit_in_account_currency=debit,
		credit_in_account_currency=credit,
		is_opening="No",
		against_voucher=None,
	)
