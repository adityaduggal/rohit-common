# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
import unittest

import frappe
from frappe.utils import getdate

from erpnext.accounts.report.general_ledger import general_ledger
from rohit_common.utils.general_ledger import apply_patch

SETTLED = "Test Settled Account"
OPEN = "Test Open Account"
CREDIT = "Test Credit Account"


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


class TestFiscalYearOpening(unittest.TestCase):
	"""Opening of General Ledger RIGPL. Needs Fiscal Years from 01-04-2025 on the site."""

	def setUp(self):
		apply_patch()
		general_ledger.update_translations()

	def test_fiscal_year_entries_stay_gross(self):
		data = get_year_rows([gle(SETTLED, "2026-05-01", debit=500), gle(SETTLED, "2026-06-01", credit=500)])
		self.assert_row(data[0], debit=500, credit=500, balance=0)

	def test_earlier_debit_balance_adds_to_debit(self):
		data = get_year_rows(debit_account_entries())
		self.assert_row(data[0], debit=600, credit=40, balance=560)
		self.assertEqual(data[0].debit_in_account_currency, 600)
		self.assertEqual(data[0].credit_in_account_currency, 40)

	def test_earlier_credit_balance_adds_to_credit(self):
		data = get_year_rows(credit_account_entries())
		self.assert_row(data[0], debit=50, credit=270, balance=-220)
		self.assertEqual(data[0].debit_in_account_currency, 50)
		self.assertEqual(data[0].credit_in_account_currency, 270)

	def test_closing_is_opening_plus_total(self):
		data = get_year_rows(debit_account_entries())
		self.assert_row(data[-2], debit=10, credit=5, balance=5)
		self.assert_row(data[-1], debit=610, credit=45, balance=565)

	def test_balances_equal_the_net_report(self):
		ours = get_year_rows(credit_account_entries())
		standard = get_year_rows(credit_account_entries(), fiscal_year_opening=0)
		self.assertEqual([ours[0].balance, ours[-1].balance], [standard[0].balance, standard[-1].balance])

	def test_from_date_at_year_start_opens_net(self):
		data = get_year_rows(debit_account_entries()[:2], from_date="2026-04-01")
		self.assert_row(data[0], debit=500, credit=0, balance=500)

	def test_group_by_account_applies_to_each_account(self):
		self.assert_group_openings("Group by Account")

	def test_group_by_party_applies_to_each_party(self):
		self.assert_group_openings("Group by Party")

	def assert_group_openings(self, group_by):
		data = get_year_rows(debit_account_entries() + credit_account_entries(), group_by=group_by)
		openings = [row for row in data if row.get("account") == "'Opening'"]
		self.assertEqual([(row.debit, row.credit) for row in openings], [(450, 110), (600, 40), (50, 270)])
		closings = [row for row in data if row.get("account") == "'Closing (Opening + Total)'"]
		# The Closing of all accounts comes last, after the Closing of each group
		self.assertEqual([(row.debit, row.credit) for row in closings], [(610, 45), (60, 275), (470, 120)])

	def assert_row(self, row, debit, credit, balance):
		self.assertEqual((row.debit, row.credit, row.balance), (debit, credit, balance))


def debit_account_entries():
	"""Debit balance of 500 from the earlier year."""
	return [
		gle(OPEN, "2025-05-01", debit=800),
		gle(OPEN, "2025-06-01", credit=300),
		gle(OPEN, "2026-05-01", debit=100),
		gle(OPEN, "2026-06-01", credit=40),
		gle(OPEN, "2026-08-10", debit=10),
		gle(OPEN, "2026-08-11", credit=5),
	]


def credit_account_entries():
	"""Credit balance of 200 from the earlier year."""
	return [
		gle(CREDIT, "2025-05-01", debit=100),
		gle(CREDIT, "2025-06-01", credit=300),
		gle(CREDIT, "2026-05-01", debit=50),
		gle(CREDIT, "2026-06-01", credit=70),
		gle(CREDIT, "2026-08-10", debit=10),
		gle(CREDIT, "2026-08-11", credit=5),
	]


def get_year_rows(
	entries, from_date="2026-08-01", group_by="Group by Voucher (Consolidated)", fiscal_year_opening=1
):
	return get_report_rows(
		entries,
		group_by=group_by,
		from_date=from_date,
		to_date="2026-08-31",
		company=frappe.db.get_value("Company", {}, "name"),
		fiscal_year_opening=fiscal_year_opening,
	)


def get_report_rows(entries, group_by="Group by Voucher (Consolidated)", **extra_filters):
	filters = frappe._dict(from_date="2026-04-01", to_date="2026-04-30", group_by=group_by)
	filters.update(extra_filters)
	data = general_ledger.get_data_with_opening_closing(filters, {}, [], entries)
	return general_ledger.get_result_as_list(data, filters)


def gle(account, posting_date, debit=0.0, credit=0.0):
	return frappe._dict(
		account=account,
		party=account,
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
