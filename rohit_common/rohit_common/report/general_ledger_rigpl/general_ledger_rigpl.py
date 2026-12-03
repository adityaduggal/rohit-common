# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""ERPNext General Ledger with our own columns and print format (#44)."""
from erpnext.accounts.report.general_ledger import general_ledger

# Columns of the report with widths in pixels. Keep the order of General Ledger.
# "account" shows only with an Account or Voucher No filter.
# "cost_center" shows with "Consider Accounting Dimensions".
# The print format has its own columns: see general_ledger_rigpl.html
COLUMN_WIDTHS = {
	"posting_date": 120,
	"account": 180,
	"debit": 110,
	"credit": 110,
	"balance": 130,
	"voucher_type": 120,
	"voucher_no": 160,
	"against": 150,
	"party": 150,
	"cost_center": 180,
	"remarks": 400,
}


def execute(filters=None):
	if filters:
		# Opening and Closing show the fiscal year, see rohit_common/utils/general_ledger.py
		filters["fiscal_year_opening"] = 1
	columns, data = general_ledger.execute(filters)
	show_account = bool(filters and (filters.get("account") or filters.get("voucher_no")))
	if not show_account:
		label_summary_rows(data)
	return select_columns(columns, show_account), data


def select_columns(columns, show_account):
	by_fieldname = {column["fieldname"]: column for column in columns}
	if not show_account:
		by_fieldname.pop("account", None)
	return [
		dict(by_fieldname[fieldname], width=width)
		for fieldname, width in COLUMN_WIDTHS.items()
		if fieldname in by_fieldname
	]


def label_summary_rows(data):
	"""Opening, Total and Closing have their label in "account". Show it in Voucher Type."""
	for row in data:
		if not row.get("posting_date") and row.get("account"):
			row["voucher_type"] = row["account"].strip("'")
