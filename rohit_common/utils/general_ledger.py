# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""General Ledger shows Opening and Closing as one net amount, as ERPNext v15 does (#44).

Remove this module on the upgrade to v15.
"""
from functools import wraps

from erpnext.accounts.report.general_ledger import general_ledger


def apply_patch():
	"""Runs before each request and job. Wraps the ERPNext function once per process."""
	if getattr(general_ledger.get_accountwise_gle, "nets_balances", False):
		return
	general_ledger.get_accountwise_gle = net_balances(general_ledger.get_accountwise_gle)


def net_balances(get_accountwise_gle):
	@wraps(get_accountwise_gle)
	def wrapper(filters, accounting_dimensions, gl_entries, gle_map):
		totals, entries = get_accountwise_gle(filters, accounting_dimensions, gl_entries, gle_map)
		for group_totals in [totals] + [group.totals for group in gle_map.values()]:
			net_row(group_totals.opening)
			net_row(group_totals.closing)
		return totals, entries

	wrapper.nets_balances = True
	return wrapper


def net_row(row):
	"""Same formula as update_value_in_dict in ERPNext general_ledger.py:437-455."""
	net_value = row.debit - row.credit
	net_value_in_account_currency = row.debit_in_account_currency - row.credit_in_account_currency
	side, other_side = ("credit", "debit") if net_value < 0 else ("debit", "credit")

	row[side] = abs(net_value)
	row[side + "_in_account_currency"] = abs(net_value_in_account_currency)
	row[other_side] = 0
	row[other_side + "_in_account_currency"] = 0
