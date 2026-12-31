"""Read the v13 doctypes for GSTR-9. The only module here that knows v13 names.

Call read() only after locked_out() returns nothing: the queries skip permissions.
"""

import frappe
from frappe import _
from frappe.utils import add_years, cint, getdate

CHUNK = 5000
TAX_TABLE = {"Sales Invoice": "Sales Taxes and Charges", "Purchase Invoice": "Purchase Taxes and Charges"}
ROLES = {
	"RCM Payable": "rcm",
	"Cash Ledger": "cash",
	"TDS/TCS Credit": "tds",
	"Import Duty Clearing": "duty",
	"Deferred Input": "deferred",
	"Input": "input",
	"Output": "output",
}
CAPITAL_TYPES = ("Fixed Asset", "Capital Work in Progress")


def period(fiscal_year):
	start, end = frappe.db.get_value("Fiscal Year", fiscal_year, ["year_start_date", "year_end_date"])
	start, end = getdate(start), getdate(end)
	return frappe._dict(
		start=start,
		end=end,
		next_end=add_years(end, 1),
		cash_start=start.replace(month=5, day=1),
		cash_end=add_years(start.replace(month=4, day=30), 1),
		previous_start=add_years(start, -1),
	)


def _voucher_filters(company, start, end):
	return [["company", "=", company], ["docstatus", "=", 1], ["posting_date", "between", [start, end]]]


def locked_out(company, dates):
	"""Return (doctype, readable, total) for each DocType that the user cannot read in full."""
	out = []
	for doctype, end in (
		("Sales Invoice", dates.end),
		("Purchase Invoice", dates.next_end),
		("Journal Entry", dates.next_end),
		("GL Entry", dates.end),
	):
		filters = _voucher_filters(company, dates.start, end)
		if doctype == "GL Entry":
			filters = [filters[0], filters[2], ["is_cancelled", "=", 0]]
		fields = ["count(`tab{0}`.name) as n".format(doctype)]
		readable = 0
		if frappe.has_permission(doctype, "read"):
			readable = cint(frappe.get_list(doctype, filters=filters, fields=fields)[0].n)
		total = cint(frappe.get_all(doctype, filters=filters, fields=fields)[0].n)
		if readable != total:
			out.append((doctype, readable, total))
	return out


def accounts(company):
	"""Return ({account: (role, head)}, missing role names, unused GST accounts)."""
	out, unused = {}, []
	rows = frappe.get_all(
		"GST Account",
		filters={"parent": "GST Settings", "company": company},
		fields=["cgst_account", "sgst_account", "igst_account", "cess_account", "is_reverse_charge_account"],
	)
	for row in rows:
		for head in ("cgst", "sgst", "igst", "cess"):
			account = row.get(head + "_account")
			if not account:
				continue
			if row.is_reverse_charge_account:
				out[account] = ("rcm", head)
				continue
			direction = _direction(account)
			if direction:
				out[account] = (direction, head)
			else:
				unused.append(account)

	found = {role for role, _head in out.values()}
	for row in frappe.get_cached_doc("Rohit GST Settings").get("gst_account_roles") or []:
		role = ROLES.get(row.role)
		if role:
			out[row.account] = (role, (row.gst_head or "").lower() or None)
			found.add(role)
	missing = [name for name, role in ROLES.items() if role not in found and role not in ("input", "output")]
	return out, missing, [a for a in unused if a not in out]


def _direction(account):
	"""GST Settings does not say Input or Output. Use the side that the invoices use."""
	counts = {}
	for parenttype, table in TAX_TABLE.items():
		counts[parenttype] = frappe.db.count(table, {"account_head": account, "parenttype": parenttype})
	if not any(counts.values()):
		return None
	return "output" if counts["Sales Invoice"] >= counts["Purchase Invoice"] else "input"


def _chunks(names):
	for i in range(0, len(names), CHUNK):
		yield names[i : i + CHUNK]


def _children(doctype, names, fields, filters=None):
	out = {}
	for chunk in _chunks(names):
		for row in frappe.get_all(
			doctype,
			filters=dict(filters or {}, parent=["in", chunk]),
			fields=["parent", *fields],
			order_by="parent, idx",
		):
			out.setdefault(row.parent, []).append(row)
	return out


def _invoices(doctype, company, gstin, start, end, fields):
	filters = [*_voucher_filters(company, start, end), ["company_gstin", "=", gstin]]
	heads = frappe.get_all(doctype, filters=filters, fields=fields)
	names = [h.name for h in heads]
	tax_fields = [
		"account_head",
		"base_tax_amount_after_discount_amount as amount",
		"item_wise_tax_detail as detail",
	]
	tax_filters = {"parenttype": doctype}
	if doctype == "Purchase Invoice":
		tax_fields.append("add_deduct_tax")
		tax_filters["category"] = ["!=", "Valuation"]
	taxes = _children(TAX_TABLE[doctype], names, tax_fields, tax_filters)
	return heads, names, taxes


def _taxes(rows):
	return [
		dict(
			account_head=r.account_head,
			amount=r.amount or 0.0,
			detail=r.detail,
			deduct=r.get("add_deduct_tax") == "Deduct",
		)
		for r in rows
	]


def sales(company, gstin, dates):
	heads, names, taxes = _invoices(
		"Sales Invoice",
		company,
		gstin,
		dates.start,
		dates.end,
		["name", "posting_date", "customer", "gst_category", "is_return", "reverse_charge", "base_net_total"],
	)
	# items_synopsis shares this table: take only the items
	items = _children(
		"Sales Invoice Item",
		names,
		[
			"item_code",
			"item_name",
			"base_net_amount",
			"qty",
			"uom",
			"gst_hsn_code",
			"is_nil_exempt",
			"is_non_gst",
			"income_account",
			"is_fixed_asset",
		],
		{"parenttype": "Sales Invoice", "parentfield": "items"},
	)
	return [
		dict(
			name=h.name,
			date=h.posting_date,
			party=h.customer,
			gst_category=h.gst_category,
			is_return=h.is_return,
			reverse_charge=h.reverse_charge,
			net_total=h.base_net_total,
			taxes=_taxes(taxes.get(h.name, [])),
			items=[
				dict(
					key=i.item_code or i.item_name,
					amount=i.base_net_amount,
					qty=i.qty,
					uom=i.uom,
					hsn=i.gst_hsn_code,
					is_nil_exempt=i.is_nil_exempt,
					is_non_gst=i.is_non_gst,
					income_account=i.income_account,
					is_asset=i.is_fixed_asset,
				)
				for i in items.get(h.name, [])
			],
		)
		for h in heads
	]


def purchases(company, gstin, dates):
	heads, names, taxes = _invoices(
		"Purchase Invoice",
		company,
		gstin,
		dates.start,
		dates.next_end,
		[
			"name",
			"posting_date",
			"bill_date",
			"supplier",
			"supplier_gstin",
			"gst_category",
			"reverse_charge",
			"is_return",
			"base_net_total",
			"eligibility_for_itc",
		],
	)
	items = _children(
		"Purchase Invoice Item",
		names,
		["item_code", "item_name", "base_net_amount", "gst_hsn_code", "is_fixed_asset", "expense_account"],
		{"parenttype": "Purchase Invoice"},
	)
	asset_accounts = _asset_accounts(company)
	return [
		dict(
			name=h.name,
			date=h.posting_date,
			bill_date=h.bill_date,
			party=h.supplier,
			supplier_gstin=h.supplier_gstin,
			gst_category=h.gst_category,
			reverse_charge=h.reverse_charge,
			is_return=h.is_return,
			net_total=h.base_net_total,
			eligibility=h.eligibility_for_itc,
			taxes=_taxes(taxes.get(h.name, [])),
			items=[
				dict(
					key=i.item_code or i.item_name,
					amount=i.base_net_amount,
					hsn=i.gst_hsn_code,
					expense_account=i.expense_account,
					capital=bool(i.is_fixed_asset or i.expense_account in asset_accounts),
				)
				for i in items.get(h.name, [])
			],
		)
		for h in heads
	]


def _asset_accounts(company):
	return set(
		frappe.get_all(
			"Account", filters={"company": company, "account_type": ["in", CAPITAL_TYPES]}, pluck="name"
		)
	)


def _capital_invoices(company, names):
	"""The Purchase Invoices in names that have a capital item."""
	asset_accounts = _asset_accounts(company)
	items = _children("Purchase Invoice Item", names, ["is_fixed_asset", "expense_account"])
	return {
		name
		for name, rows in items.items()
		if any(r.is_fixed_asset or r.expense_account in asset_accounts for r in rows)
	}


def journals(company, dates, gst_accounts, deferred=()):
	"""Journal Entries of the year and the next year that touch a GST account, and all older
	entries of the deferred accounts, for their open balance."""
	if not gst_accounts:
		return []
	names = [
		r[0]
		for r in frappe.db.sql(
			"""select distinct j.name from `tabJournal Entry` j
		inner join `tabJournal Entry Account` a on a.parent = j.name
		where j.company = %(company)s and j.docstatus = 1
			and ((j.posting_date between %(start)s and %(end)s and a.account in %(accounts)s)
				or (j.posting_date < %(start)s and a.account in %(deferred)s))""",
			{
				"company": company,
				"start": dates.start,
				"end": dates.next_end,
				"accounts": tuple(gst_accounts),
				"deferred": tuple(deferred) or ("",),
			},
		)
	]
	if not names:
		return []
	heads = frappe.get_all(
		"Journal Entry",
		filters={"name": ["in", names]},
		fields=["name", "posting_date", "voucher_type", "reversal_type"],
	)
	rows = _children(
		"Journal Entry Account",
		names,
		["account", "debit", "credit", "party_type", "party", "reference_type", "reference_name"],
	)
	capital = _capital_invoices(
		company,
		[
			p.reference_name
			for lines in rows.values()
			for p in lines
			if p.reference_type == "Purchase Invoice"
		],
	)
	suppliers = {p.party for lines in rows.values() for p in lines if p.party_type == "Supplier"}
	categories = dict(
		frappe.get_all(
			"Supplier",
			filters={"name": ["in", list(suppliers) or [""]]},
			fields=["name", "gst_category"],
			as_list=True,
		)
	)
	round_off = frappe.get_cached_value("Company", company, "round_off_account")
	return [
		dict(
			name=h.name,
			date=h.posting_date,
			voucher_type=h.voucher_type,
			reversal_type=h.reversal_type,
			rows=[
				dict(
					account=r.account,
					debit=r.debit,
					credit=r.credit,
					party_type=r.party_type,
					party=r.party,
					gst_category=categories.get(r.party),
					round_off=r.account == round_off,
					capital=r.reference_type == "Purchase Invoice" and r.reference_name in capital,
				)
				for r in rows.get(h.name, [])
			],
		)
		for h in heads
	]


def ledger(company, dates, gst_accounts):
	"""GL movement (debit - credit) of each voucher on each GST account in the year."""
	if not gst_accounts:
		return []
	return frappe.db.sql(
		"""select account, voucher_type, voucher_no, sum(debit - credit) as amount
		from `tabGL Entry`
		where company = %(company)s and posting_date between %(start)s and %(end)s
			and account in %(accounts)s and voucher_type != 'Period Closing Voucher'
			and is_cancelled = 0
		group by account, voucher_type, voucher_no""",
		{"company": company, "start": dates.start, "end": dates.end, "accounts": tuple(gst_accounts)},
		as_dict=True,
	)


def income(company, dates):
	"""Credit - debit of each voucher on each income account in the year."""
	return frappe.db.sql(
		"""select g.account, g.voucher_type, g.voucher_no, g.posting_date,
			sum(g.credit - g.debit) as amount from `tabGL Entry` g
		inner join `tabAccount` a on a.name = g.account
		where g.company = %(company)s and g.posting_date between %(start)s and %(end)s
			and a.root_type = 'Income' and g.voucher_type != 'Period Closing Voucher'
			and g.is_cancelled = 0
		group by g.account, g.voucher_type, g.voucher_no, g.posting_date""",
		{"company": company, "start": dates.start, "end": dates.end},
		as_dict=True,
	)


def expense_heads(company):
	"""Expense account -> GSTR-9C table 14 head. Cost of Goods Sold is Purchases."""
	out = dict.fromkeys(
		frappe.get_all(
			"Account", filters={"company": company, "account_type": "Cost of Goods Sold"}, pluck="name"
		),
		"PURCHS",
	)
	for row in frappe.get_cached_doc("Rohit GST Settings").get("gstr9c_expense_heads") or []:
		out[row.account] = row.head.split(" ")[0]
	return out


def _totals(rows):
	out = {}
	for r in rows:
		out[r.account] = out.get(r.account, 0.0) + r.amount
	return out


def read(company, gstin, fiscal_year):
	dates = period(fiscal_year)
	gst_accounts, missing_roles, unused = accounts(company)
	if not any(role in ("input", "output") for role, _head in gst_accounts.values()):
		frappe.throw(_("Set the Input and Output accounts in GST Settings."))
	# The clearing account alone does not make a GST entry
	tax_accounts = [a for a, (role, _head) in gst_accounts.items() if role != "duty"]
	income_vouchers = income(company, dates)
	deferred = [a for a, (role, _head) in gst_accounts.items() if role == "deferred"]
	movements = ledger(company, dates, tax_accounts)
	return {
		"dates": dates,
		"accounts": gst_accounts,
		"income": _totals(income_vouchers),
		"income_vouchers": income_vouchers,
		"heads": expense_heads(company),
		"missing_roles": missing_roles,
		"unused_accounts": unused,
		"sales": sales(company, gstin, dates),
		"purchases": purchases(company, gstin, dates),
		"journals": journals(company, dates, tax_accounts, deferred),
		"ledger": movements,
		"unused_movement": sorted({r.account for r in ledger(company, dates, unused)}),
		"readable_types": {
			t for t in {r.voucher_type for r in movements} if frappe.has_permission(t, "read")
		},
		"frozen_upto": getdate(frappe.db.get_single_value("Accounts Settings", "acc_frozen_upto"))
		if frappe.db.get_single_value("Accounts Settings", "acc_frozen_upto")
		else None,
	}
