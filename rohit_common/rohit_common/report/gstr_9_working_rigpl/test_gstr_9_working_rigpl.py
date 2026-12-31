# Copyright (c) 2026, Rohit Industries Group and contributors
# See license.txt

"""Rules, layout and portal JSON of GSTR-9 with invented data. No database access."""

import json
import unittest
from datetime import date

import frappe
from frappe.tests.utils import FrappeTestCase

from rohit_common.rohit_common.gstr9 import classify, findings, gstr9c, layout, portal_json
from rohit_common.rohit_common.report.gstr_9_working_rigpl import gstr_9_working_rigpl as report

FY = (date(2030, 4, 1), date(2031, 3, 31))
CASH = (date(2030, 5, 1), date(2031, 4, 30))
ACCOUNTS = {
	"Out C": ("output", "cgst"),
	"Out S": ("output", "sgst"),
	"Out I": ("output", "igst"),
	"In C": ("input", "cgst"),
	"In I": ("input", "igst"),
	"RCM C": ("rcm", "cgst"),
	"Cash I": ("cash", "igst"),
	"TDS": ("tds", None),
	"Duty": ("duty", None),
	"Deferred": ("deferred", None),
}


def row(account, debit=0, credit=0, party_type=None, gst_category=None):
	return dict(
		account=account,
		debit=debit,
		credit=credit,
		party_type=party_type,
		party=party_type and "Test Party",
		gst_category=gst_category,
		round_off=account == "Round",
	)


def entry(*rows, **kwargs):
	return dict(
		name=kwargs.get("name", "JE-1"),
		date=kwargs.get("date", date(2030, 6, 1)),
		voucher_type=kwargs.get("voucher_type", "Journal Entry"),
		reversal_type=kwargs.get("reversal_type"),
		rows=list(rows),
	)


def rule(*rows, **kwargs):
	return classify.journal_entry(entry(*rows, **kwargs), ACCOUNTS)


def cells(facts):
	return sorted(f["cell"] for f in facts)


def sale(category="Registered Regular", tax=18, is_return=0, taxes=None, **kwargs):
	sign = -1 if is_return else 1
	if taxes is None:
		taxes = [dict(account_head="Out I", amount=sign * tax, detail=None)] if tax else []
	return dict(
		name="SI-1",
		date=date(2030, 6, 1),
		gst_category=category,
		is_return=is_return,
		reverse_charge="N",
		net_total=sign * 100.0,
		taxes=taxes,
		items=[dict(amount=sign * 100.0, income_account="Sales", **kwargs)],
	)


def purchase(posting=date(2030, 6, 1), bill=date(2030, 5, 30), capital=False, **kwargs):
	out = dict(
		name="PI-1",
		date=posting,
		bill_date=bill,
		gst_category="Registered Regular",
		net_total=100.0,
		items=[dict(key="A", amount=100.0, capital=capital)],
		taxes=[dict(account_head="In I", amount=18.0, detail='{"A": [18, 18]}')],
	)
	out.update(kwargs)
	return classify.purchase_invoice(out, ACCOUNTS, *FY)


class TestJournalRules(FrappeTestCase):
	def test_j1_reverse_charge(self):
		facts = rule(row("In C", debit=9), row("RCM C", credit=9))
		self.assertEqual(cells(facts), ["4G", "6C"])
		self.assertEqual(facts[0]["taxable"], 50)

	def test_j1_registered_supplier(self):
		facts = rule(
			row("In C", debit=9),
			row("RCM C", credit=9),
			row("Creditors", credit=50, party_type="Supplier", gst_category="Registered Regular"),
		)
		self.assertEqual(cells(facts), ["4G", "6D"])

	def test_j2_import(self):
		self.assertEqual(cells(rule(row("In I", debit=18), row("Duty", credit=18))), ["6E"])

	def test_j3_and_j4_set_off_and_cash(self):
		facts = rule(row("Out I", debit=30), row("In I", credit=20), row("Cash I", credit=10))
		self.assertEqual([(f["cell"], f["igst"]) for f in facts], [("9I", 20), ("9C", 10)])

	def test_j5_credit_note(self):
		facts = rule(
			row("Discount", debit=100),
			row("Out I", debit=18),
			row("Round", credit=1),
			row("Debtors", credit=117, party_type="Customer"),
		)
		self.assertEqual((facts[0]["cell"], facts[0]["taxable"], facts[0]["igst"]), ("4I", 100, 18))

	def test_j6_debit_note_with_plain_type(self):
		facts = rule(
			row("Discount", credit=100),
			row("Out I", credit=18),
			row("Debtors", debit=118, party_type="Customer"),
		)
		self.assertEqual((facts[0]["cell"], facts[0]["taxable"], facts[0]["igst"]), ("4J", 100, 18))

	def test_j7_and_j8_supplier_notes(self):
		reduce = rule(row("In I", credit=18), row("Creditors", debit=18, party_type="Supplier"))
		more = rule(row("In I", debit=18), row("Creditors", credit=18, party_type="Supplier"))
		self.assertEqual((reduce[0]["rule"], reduce[0]["igst"]), ("J7", -18))
		self.assertEqual((more[0]["rule"], more[0]["igst"]), ("J8", 18))

	def test_j7_capital_invoice_and_duty_payment(self):
		supplier = row("Creditors", debit=18, party_type="Supplier")
		supplier["capital"] = True
		self.assertEqual(cells(rule(row("In I", credit=18), supplier)), ["6B-CG"])
		self.assertEqual(rule(row("Duty", debit=18), row("Bank", credit=18)), [])

	def test_j9_deferred_then_taken_next_year(self):
		defer = rule(row("Deferred", debit=18), row("In I", credit=18), date=date(2031, 3, 31))
		take = rule(row("In I", debit=18), row("Deferred", credit=18), date=date(2031, 4, 30))
		out = classify.resolve_deferred(defer + take, *FY)
		self.assertEqual([(f["cell"], f["igst"]) for f in out], [("6B-IN", -18), ("8C", 18)])

	def test_j9_taken_back_from_an_older_year(self):
		take = rule(row("In I", debit=18), row("Deferred", credit=18))
		self.assertEqual(cells(classify.resolve_deferred(take, *FY)), ["6A1"])

	def test_j10_reversal(self):
		facts = rule(
			row("In I", credit=18),
			row("Expense", debit=18),
			voucher_type="Reversal Of ITC",
			reversal_type="As per rules 42 & 43 of CGST Rules",
		)
		self.assertEqual((facts[0]["cell"], facts[0]["igst"]), ("7C", 18))

	def test_j11_cash_movement(self):
		self.assertEqual(rule(row("Cash I", debit=18), row("Bank", credit=18)), [])
		self.assertEqual(rule(row("TDS", debit=18), row("Debtors", credit=18, party_type="Customer")), [])

	def test_j12_unclassified(self):
		self.assertEqual(cells(rule(row("In I", debit=18), row("Expense", credit=18))), ["U"])

	def test_entry_without_gst_account(self):
		self.assertEqual(rule(row("Bank", debit=18), row("Expense", credit=18)), [])

	def test_order_voucher_type_first(self):
		facts = rule(
			row("In I", credit=18),
			row("Creditors", debit=18, party_type="Supplier"),
			voucher_type="Reversal Of ITC",
			reversal_type="Others",
		)
		self.assertEqual(cells(facts), ["7H"])


class TestInvoiceRules(FrappeTestCase):
	def test_s1_to_s5_cells(self):
		for category, tax, is_return, cell in (
			("Unregistered", 18, 0, "4A"),
			("Registered Regular", 18, 0, "4B"),
			("Overseas", 18, 0, "4C"),
			("SEZ", 18, 0, "4D"),
			("Deemed Export", 18, 0, "4E"),
			("Overseas", 0, 0, "5A"),
			("SEZ", 0, 0, "5B"),
			("Registered Regular", 18, 1, "4I"),
			("Overseas", 0, 1, "5H"),
		):
			facts = classify.sales_invoice(sale(category, tax, is_return), ACCOUNTS)
			self.assertEqual(cells(facts), [cell])
			self.assertEqual(facts[0]["taxable"], 100)

	def test_s5_exempt_and_non_gst(self):
		for flag, cell in (("is_nil_exempt", "5D"), ("is_non_gst", "5F")):
			self.assertEqual(cells(classify.sales_invoice(sale(tax=0, **{flag: 1}), ACCOUNTS)), [cell])

	def test_s6_and_s7_charges(self):
		taxes = [dict(account_head="Sales", amount=-10), dict(account_head="Courier", amount=7)]
		invoice = sale("Overseas", taxes=taxes)
		self.assertEqual(classify.sales_invoice(invoice, ACCOUNTS)[0]["taxable"], 90)
		self.assertEqual(classify.split_sales_taxes(invoice, ACCOUNTS)[2], {"Courier": 7})

	def test_p1_p2_p3(self):
		self.assertEqual(cells(purchase()), ["6B-IN"])
		self.assertEqual(cells(purchase(capital=True)), ["6B-CG"])
		self.assertEqual(cells(purchase(bill=date(2030, 3, 1))), ["6A1"])
		self.assertEqual(cells(purchase(posting=date(2031, 5, 1), bill=date(2031, 3, 1))), ["8C"])
		self.assertEqual(purchase(posting=date(2031, 5, 1), bill=date(2031, 4, 1)), [])
		self.assertEqual(purchase(posting=date(2031, 12, 1), bill=date(2030, 6, 1)), [])

	def test_purchase_with_reverse_charge_tax_row(self):
		facts = purchase(
			taxes=[
				dict(account_head="In C", amount=9, detail=None),
				dict(account_head="RCM C", amount=9, deduct=True, detail=None),
			],
			gst_category="Unregistered",
		)
		self.assertEqual(cells(facts), ["4G", "6C"])


def return_file(**tables):
	data = {"gstin": "TESTGSTIN", "fp": "032031"}
	data.update(tables)
	return json.dumps(data)


class TestPortalAndLayout(FrappeTestCase):
	def parse(self, content):
		return portal_json.parse(content, "TESTGSTIN", 2031)

	def test_bad_files(self):
		for content in (
			"no json",
			"[]",
			return_file(gstin="OTHER"),
			return_file(fp="032030"),
			return_file(table4=[1]),
			return_file(table4={"b2b": {"txval": "x"}}),
			" " * (portal_json.MAX_BYTES + 1),
		):
			with self.assertRaises(portal_json.PortalFileError):
				self.parse(content)

	def test_absent_rows_are_nil_and_lists_are_summed(self):
		portal = self.parse(
			return_file(
				unknown=1,
				table6={"supp_non_rchrg": [{"itc_typ": "cg", "iamt": 5}, {"itc_typ": "ip", "iamt": 7}]},
				table9={
					"iamt": {"txpyble": 9, "txpaid_cash": 2, "tax_paid_itc_iamt": 4},
					"camt": {"tax_paid_itc_iamt": 3},
				},
			)
		)
		self.assertEqual(portal["cells"]["4A"]["taxable"], 0)
		self.assertEqual(portal["cells"]["6B"]["igst"], 12)
		self.assertEqual(portal["cells"]["6B-CG"]["igst"], 5)
		self.assertEqual(portal["cells"]["9I"]["igst"], 7)
		self.assertEqual(portal["hsn"], [])
		self.assertEqual(portal["cells"]["7C"]["igst"], 0)

	def test_formulas_and_difference_rows(self):
		facts = classify.sales_invoice(sale(), ACCOUNTS)
		portal = self.parse(
			return_file(table4={"b2b": {"txval": 100.5, "iamt": 18}, "sup_adv": {"txval": 90, "iamt": 18}})
		)
		out = layout.rows(facts, portal)
		status = {r["cell"]: r["status"] for r in out if r["cell"]}
		self.assertEqual((status["4B"], status["4N"]), ("Match", "Difference"))
		start = [r["cell"] for r in out].index("4N")
		self.assertEqual([r["label"] for r in out[start + 1 : start + 4]], ["Books", "Portal", "Difference"])
		self.assertEqual(out[start + 3]["taxable"], 10)
		self.assertEqual(layout.book_cells(facts)["5N"]["taxable"], 100)

	def test_hsn_groups_by_hsn_and_rate(self):
		item = dict(layout.zero(), hsn="1111", rate=18, uom="Nos", qty=2, taxable=100)
		out = layout.hsn_rows([item, dict(item, uom="Kg")])
		self.assertEqual((out[0]["qty"], out[0]["uom"], out[-1]["taxable"]), (4, "Kg, Nos", 200))


class TestFindings(FrappeTestCase):
	def test_unclassified_and_ledger_gap(self):
		journal = entry(row("In I", debit=18), row("Expense", credit=18))
		data = dict(
			accounts=ACCOUNTS,
			dates=dict(start=FY[0], end=FY[1], previous_start=date(2029, 4, 1)),
			income={},
			heads={},
			sales=[],
			purchases=[],
			journals=[journal],
			missing_roles=[],
			unused_accounts=[],
			ledger=[dict(account="In I", voucher_type="Journal Entry", voucher_no="JE-1", amount=20)],
		)
		facts = classify.journal_entry(journal, ACCOUNTS)
		rows_9c, info = gstr9c.build(data, facts, [])
		found = findings.build(data, facts, layout.rows(facts), None, 0, rows_9c, info)
		self.assertEqual([f["code"] for f in found], ["C1", "C2"])


class TestGSTR9C(FrappeTestCase):
	def data(self):
		goods = sale()
		asset = sale()
		asset.update(name="SI-2", items=[dict(amount=40.0, income_account="Disposal", is_asset=1)])
		note = entry(
			row("Discount", debit=10),
			row("Out I", debit=1.8),
			row("Debtors", credit=11.8, party_type="Customer"),
		)
		bill = dict(
			name="PI-1",
			date=date(2030, 6, 1),
			bill_date=date(2030, 5, 30),
			net_total=300.0,
			gst_category="Registered Regular",
			items=[
				dict(key="A", amount=100.0, expense_account="Buy"),
				dict(key="B", amount=200.0, expense_account="Misc"),
			],
			taxes=[dict(account_head="In I", amount=54.0, detail='{"A": [18, 18], "B": [18, 36]}')],
		)
		return dict(
			accounts=ACCOUNTS,
			dates=dict(start=FY[0], end=FY[1]),
			heads={"Buy": "PURCHS"},
			sales=[goods, asset],
			purchases=[bill],
			journals=[note],
			income={"Sales": 100.0, "Disposal": -5.0, "Incentive": 7.0},
		)

	def facts(self, data):
		return classify.classify(data, ACCOUNTS, FY[0], FY[1], *CASH)

	def test_turnover_bridge(self):
		data = self.data()
		lines, assets, outside = gstr9c.turnover_bridge(data, self.facts(data))
		self.assertEqual(lines, {"Sales": 100.0, "Notes booked in Discount": -10.0})
		self.assertEqual((assets, outside), (40.0, {"Incentive": 7.0}))

	def test_rate_and_expense_head_rows(self):
		data = self.data()
		facts = self.facts(data)
		heads, unmapped, vouchers = gstr9c.expense_rows(data, facts)
		self.assertEqual(heads["PURCHS"], {"taxable": 100.0, "total": 18.0})
		self.assertEqual(unmapped, {"Misc": 36.0})
		self.assertEqual(list(vouchers["PURCHS"]), ["PI-1"])
		note = dict(layout.zero(), hsn=layout.NOTES_HSN, rate=0, taxable=-10.0, igst=-1.8)
		self.assertEqual(gstr9c.rate_rows([note], facts)["18"]["taxable"], -10.0)

	def test_portal_9c(self):
		content = json.dumps(
			{
				"gstr9cdata": {
					"audited_data": {
						"gstin": "TESTGSTIN",
						"fp": "032031",
						"table5": {"turnovr": 90, "annul_turn_adj": 130},
						"table14": {"items": [{"desc": "PURCHS", "val": 100, "itc_avail": 18}]},
					}
				}
			}
		)
		portal = portal_json.parse_9c(content, "TESTGSTIN", 2031)
		data = self.data()
		rows, _info = gstr9c.build(data, self.facts(data), [], portal)
		status = {r["cell"]: r["status"] for r in rows if r["cell"]}
		self.assertEqual((status["5A"], status["5P"], status["14-PURCHS"]), ("Match", "Match", "Match"))
		for content in (return_file(), json.dumps({"gstr9cdata": {"audited_data": {"gstin": "X"}}})):
			with self.assertRaises(portal_json.PortalFileError):
				portal_json.parse_9c(content, "TESTGSTIN", 2031)


class TestReviewRules(FrappeTestCase):
	def test_4g_is_the_liability_and_6c_the_credit(self):
		facts = rule(row("In C", debit=5), row("RCM C", credit=9), row("Expense", debit=4))
		self.assertEqual([(f["cell"], f["cgst"]) for f in facts], [("4G", 9), ("6C", 5)])

	def test_role_account_without_head_is_unclassified(self):
		accounts = dict(ACCOUNTS, **{"Cash X": ("cash", None), "RCM X": ("rcm", None)})
		for rows in (
			(row("Out I", debit=9), row("Cash X", credit=9)),
			(row("In C", debit=9), row("RCM X", credit=9)),
		):
			self.assertEqual(cells(classify.journal_entry(entry(*rows), accounts)), ["U"])

	def test_two_suppliers_are_unclassified(self):
		second = row("Creditors", debit=9, party_type="Supplier")
		second["party"] = "Other Party"
		facts = rule(row("In I", credit=18), row("Creditors", debit=9, party_type="Supplier"), second)
		self.assertEqual(cells(facts), ["U"])

	def test_deferred_open_balance(self):
		def take(amount, on):
			return rule(row("In I", debit=amount), row("Deferred", credit=amount), date=on)

		def defer(amount, on):
			return rule(row("Deferred", debit=amount), row("In I", credit=amount), date=on)

		def placed(facts):
			return [(f["cell"], f["igst"]) for f in classify.resolve_deferred(facts, *FY)]

		# part taken back in the year, the rest next year
		facts = defer(30, date(2030, 6, 1)) + take(10, date(2030, 7, 1)) + take(20, date(2031, 4, 30))
		self.assertEqual(placed(facts), [("6B-IN", -30), ("6B-IN", 10), ("8C", 20)])
		# next year uses its own deferral first: nothing of it goes to 8C
		facts = defer(30, date(2031, 3, 31)) + defer(8, date(2031, 4, 1)) + take(20, date(2031, 4, 30))
		self.assertEqual(placed(facts), [("6B-IN", -30), ("8C", 12)])
		# an older deferral, taken back in the year in two parts
		facts = defer(30, date(2030, 3, 31)) + take(10, date(2030, 4, 30)) + take(20, date(2030, 5, 30))
		self.assertEqual(placed(facts), [("6A1", 10), ("6A1", 20)])

	def test_6a_from_the_ledger_shows_a_gap(self):
		facts = purchase() + rule(row("Out I", debit=5), row("In I", credit=5), name="JE-2")
		ledger = [
			dict(account="In I", voucher_type="Purchase Invoice", voucher_no="PI-1", amount=18),
			dict(account="In I", voucher_type="Journal Entry", voucher_no="JE-2", amount=-5),
			dict(account="In I", voucher_type="Payment Entry", voucher_no="PE-1", amount=4),
		]
		availed = classify.availed_itc(ledger, ACCOUNTS, facts)
		self.assertEqual(availed["igst"], 22)
		self.assertEqual(layout.book_cells(facts, availed=availed)["6J"]["igst"], -4)

	def test_reverse_charge_sale_return(self):
		invoice = dict(sale(tax=0, is_return=1), reverse_charge="Y")
		self.assertEqual(cells(classify.sales_invoice(invoice, ACCOUNTS)), ["5H"])

	def test_reverse_charge_purchase_with_old_bill(self):
		taxes = [
			dict(account_head="In C", amount=9, detail=None),
			dict(account_head="RCM C", amount=9, deduct=True, detail=None),
		]
		self.assertEqual(cells(purchase(bill=date(2030, 3, 1), taxes=taxes)), ["4G", "6D"])

	def test_portal_text_and_types(self):
		bad = [
			return_file(table17={"items": [{"hsn_sc": "<img>"}]}),
			return_file(table17={"items": [{"uqc": "<b>"}]}),
			return_file(table17={"items": 5}),
			return_file(table17={"items": ["x"]}),
		]
		for content in bad:
			with self.assertRaises(portal_json.PortalFileError):
				portal_json.parse(content, "TESTGSTIN", 2031)
		for audited in ({"table9": {"rate": [{"desc": "<b>"}]}}, {"table9": {"rate": 3}}):
			audited.update(gstin="TESTGSTIN", fp="032031")
			with self.assertRaises(portal_json.PortalFileError):
				portal_json.parse_9c(json.dumps({"gstr9cdata": {"audited_data": audited}}), "TESTGSTIN", 2031)
		with self.assertRaises(portal_json.PortalFileError):
			portal_json.parse_9c('{"gstr9cdata": "x"}', "TESTGSTIN", 2031)

	def test_blank_category_and_hidden_voucher_names(self):
		data = dict(
			accounts=ACCOUNTS,
			dates=dict(start=FY[0], end=FY[1], previous_start=date(2029, 4, 1)),
			sales=[sale(category=None)],
			purchases=[],
			journals=[],
			missing_roles=[],
			unused_accounts=["In X"],
			unused_movement=["In X"],
			readable_types=set(),
			income={},
			heads={},
			ledger=[dict(account="In I", voucher_type="Payment Entry", voucher_no="PE-9", amount=4)],
		)
		rows_9c, info = gstr9c.build(data, [], [])
		found = findings.build(data, [], layout.rows([]), None, 0, rows_9c, info)
		by_code = {f["code"]: f for f in found}
		self.assertEqual((by_code["C19"]["severity"], by_code["S2"]["severity"]), ("Block", "Block"))
		self.assertNotIn("PE-9", by_code["C1"]["action"])


class TestReportOnSite(FrappeTestCase):
	"""Reads the site. It writes nothing."""

	def filters(self, **extra):
		row = frappe.db.sql(
			"""select company, company_gstin, posting_date from `tabSales Invoice`
			where docstatus = 1 and ifnull(company_gstin, '') != '' order by posting_date desc limit 1""",
			as_dict=True,
		)
		if not row:
			self.skipTest("No submitted Sales Invoice with a Company GSTIN")
		year = frappe.db.sql(
			"""select name from `tabFiscal Year`
			where %s between year_start_date and year_end_date limit 1""",
			row[0].posting_date,
		)[0][0]
		return dict(company=row[0].company, company_gstin=row[0].company_gstin, fiscal_year=year, **extra)

	def test_each_view_runs(self):
		for view in ("GSTR-9", "GSTR-9C", "HSN (Table 17)", "Vouchers"):
			columns, rows, message = report.execute(self.filters(view=view))
			self.assertTrue(columns and message)
			self.assertIsInstance(rows, list)

	def test_locked_user_gets_no_rows_and_no_findings(self):
		filters = self.filters()
		user = frappe.session.user
		try:
			frappe.set_user("Guest")
			_columns, rows, message = report.execute(filters)
		finally:
			frappe.set_user(user)
		self.assertEqual(rows, [])
		self.assertNotIn("gstr9-explainer", message)


if __name__ == "__main__":
	unittest.main()
