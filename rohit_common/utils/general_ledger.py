# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""General Ledger shows Opening and Closing as one net amount, as ERPNext v15 does (#44).

With the filter "fiscal_year_opening" (General Ledger RIGPL), Opening and Closing keep the
gross Debit and Credit of the fiscal year. Only the earlier years are one net amount.

Remove the net rows on the upgrade to v15.
"""
from collections import defaultdict
from functools import wraps

from erpnext.accounts.report.general_ledger import general_ledger
from erpnext.accounts.utils import get_fiscal_year


def apply_patch():
	"""Runs before each request and job. Wraps the ERPNext function once per process."""
	if getattr(general_ledger.get_accountwise_gle, "nets_balances", False):
		return
	general_ledger.get_accountwise_gle = net_balances(general_ledger.get_accountwise_gle)


def net_balances(get_accountwise_gle):
	@wraps(get_accountwise_gle)
	def wrapper(filters, accounting_dimensions, gl_entries, gle_map):
		totals, entries = get_accountwise_gle(filters, accounting_dimensions, gl_entries, gle_map)
		if filters.get("fiscal_year_opening"):
			net_earlier_years(filters, gl_entries, totals, gle_map)
		else:
			net_all_years(totals, gle_map)
		return totals, entries

	wrapper.nets_balances = True
	return wrapper


def net_all_years(totals, gle_map):
	for group_totals in [totals] + [group.totals for group in gle_map.values()]:
		net_row(group_totals.opening)
		net_row(group_totals.closing)


def net_earlier_years(filters, gl_entries, totals, gle_map):
	year_start = get_fiscal_year(filters.from_date, company=filters.company)[1]
	earlier = [gle for gle in gl_entries if gle.posting_date < year_start]
	remove_common_amount(totals, earlier)
	# ERPNext keeps no Opening for each group when it consolidates vouchers
	if filters.get("group_by") == "Group by Voucher (Consolidated)":
		return

	group_field = general_ledger.group_by_field(filters.get("group_by"))
	earlier_by_group = defaultdict(list)
	for gle in earlier:
		earlier_by_group[gle.get(group_field)].append(gle)
	for group, entries in earlier_by_group.items():
		remove_common_amount(gle_map[group].totals, entries)


def remove_common_amount(totals, entries):
	"""Take the amount that is in both Debit and Credit of "entries" off Opening and Closing."""
	for suffix in ("", "_in_account_currency"):
		debit, credit = "debit" + suffix, "credit" + suffix
		common = min(sum(gle[debit] for gle in entries), sum(gle[credit] for gle in entries))
		for row in (totals.opening, totals.closing):
			row[debit] -= common
			row[credit] -= common


def net_row(row):
	"""Same formula as update_value_in_dict in ERPNext general_ledger.py:437-455."""
	net_value = row.debit - row.credit
	net_value_in_account_currency = row.debit_in_account_currency - row.credit_in_account_currency
	side, other_side = ("credit", "debit") if net_value < 0 else ("debit", "credit")

	row[side] = abs(net_value)
	row[side + "_in_account_currency"] = abs(net_value_in_account_currency)
	row[other_side] = 0
	row[other_side + "_in_account_currency"] = 0
