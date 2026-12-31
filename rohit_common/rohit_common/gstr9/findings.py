"""Findings of one run: what to check, the vouchers, and what to change. No database access."""

import json

from rohit_common.rohit_common.gstr9 import classify, gstr9c, layout

SI, PI, JE = "Sales Invoice", "Purchase Invoice", "Journal Entry"
LATE_BILL_DAYS = 180
FROZEN_NOTE = "frozen: do not edit, give to the auditor (Tables 10 to 14)"

# cell -> (usual reasons, what to change)
HINTS = {
	"4A": (
		"A customer has the wrong GST Category.",
		"Set GST Category on the Customer and address to Unregistered or Registered Regular.",
	),
	"4B": (
		"A customer has the wrong GST Category, or a credit note is not marked Is Return.",
		"Correct GST Category on the invoice's Customer. A credit note needs Is Return.",
	),
	"4G": (
		"The taxable value is an estimate (tax / 18%). A different RCM rate changes it.",
		"Type the taxable value of the RCM journals on the portal. No voucher change is needed "
		"when the tax agrees.",
	),
	"4I": (
		"A credit note is a plain Journal Entry that does not credit the customer and debit the "
		"Output account.",
		"Credit the Customer party row and debit the Output GST account in the Journal Entry.",
	),
	"4J": (
		"A debit note does not debit the customer and credit the Output account.",
		"Debit the Customer party row and credit the Output GST account.",
	),
	"5A": (
		"Export charges on a tax row are not added. Export GST Category can be wrong.",
		"Check GST Category is Overseas. See the export charges finding.",
	),
	"6A1": ("A supplier bill date is wrong.", "Correct Supplier Invoice Date on the Purchase Invoice."),
	"6B": (
		"Wrong bill date, a debit note booked without the Supplier row, deferred ITC, or an "
		"invoice with ineligible ITC.",
		"Check bill_date. A debit note journal must debit the Supplier and credit the Input account.",
	),
	"6B-CG": (
		"A capital item is booked to an expense account.",
		"Book capital items to a Fixed Asset account, or give the difference to the auditor.",
	),
	"6C": (
		"The supplier of a reverse charge journal is registered.",
		"Add the Supplier party row to the RCM journal and set its GST Category.",
	),
	"6E": (
		"An import journal does not credit the Import Duty Clearing account.",
		"Debit Input IGST and credit the clearing account. Set that account in Rohit GST Settings.",
	),
	"9C": (
		"A cash payment does not credit a Cash Ledger account.",
		"Credit the Cash Ledger account in the set-off journal. Set it in Rohit GST Settings.",
	),
	"9I": (
		"A set-off journal is missing or has another shape.",
		"Debit the Output account and credit the Input account in the set-off journal.",
	),
	"8C": (
		"A bill date of a next-year purchase is wrong, or deferred ITC is not booked back.",
		"Check Supplier Invoice Date on next-year Purchase Invoices.",
	),
}
DEFAULT_HINT = (
	"The books and the return differ.",
	"Open the voucher list and check the classification of each voucher. If the books are right, do "
	"not change them: give the amount to the auditor for the next return.",
)


def finding(code, severity, title, action, vouchers=(), total=None):
	vouchers = list(vouchers)
	return {
		"code": code,
		"severity": severity,
		"title": title,
		"action": action,
		"vouchers": vouchers,
		"total": len(vouchers) if total is None else total,
	}


def voucher(doctype, row, note=""):
	return (doctype, row["name"], row["date"], note)


def _fact_vouchers(facts, cells):
	seen = {}
	for f in facts:
		if f["cell"] in cells:
			note = "{0:,.2f}".format(sum(f[h] for h in classify.HEADS) or f["taxable"])
			seen.setdefault(
				(f["voucher_type"], f["voucher"]), (f["voucher_type"], f["voucher"], f["date"], note)
			)
	return sorted(seen.values(), key=lambda v: (v[2], v[1]))


def _unclassified(data, facts):
	out = []
	unknown = _fact_vouchers(facts, ("U",))
	if unknown:
		out.append(
			finding(
				"C1",
				"Block",
				"Journal Entries on GST accounts that no rule classifies",
				"Check the rows. A set-off debits Output and credits Input or Cash Ledger. A note has a "
				"Customer or Supplier party row. Reverse charge credits RCM Payable. Set missing account "
				"roles in Rohit GST Settings.",
				unknown,
			)
		)
	others = [r for r in data["ledger"] if r["voucher_type"] not in (SI, PI, JE)]
	if others:
		# Name a voucher only if the user can read its DocType
		readable = data.get("readable_types", ())
		names = {
			"{0} {1}".format(r["voucher_type"], r["voucher_no"])
			for r in others
			if r["voucher_type"] in readable
		}
		hidden = sum(1 for r in others if r["voucher_type"] not in readable)
		if hidden:
			names.add("{0} rows of DocTypes that you cannot read".format(hidden))
		text = ", ".join(sorted(names)[:10])
		out.append(
			finding(
				"C1",
				"Block",
				"Other voucher types post to GST accounts",
				"These are not in any cell: {0}. Move the tax with a Journal Entry, or give it to the "
				"auditor.".format(text),
				total=len(others),
			)
		)
	return out


def _completeness(data):
	"""C2: each GL movement on a GST account must come from a row that the report read."""
	read = {}

	def add(voucher_type, name, account, amount):
		# The clearing account of imports is not a GST account
		if data["accounts"].get(account, ("duty",))[0] != "duty":
			key = (voucher_type, name, account)
			read[key] = read.get(key, 0.0) + amount

	def in_year(r):
		return data["dates"]["start"] <= r["date"] <= data["dates"]["end"]

	for doctype, rows, sign in ((SI, data["sales"], -1), (PI, data["purchases"], 1)):
		for inv in (r for r in rows if in_year(r)):
			for tax in inv["taxes"]:
				add(
					doctype,
					inv["name"],
					tax["account_head"],
					sign * tax["amount"] * (-1 if tax.get("deduct") else 1),
				)
	for entry in (j for j in data["journals"] if in_year(j)):
		for row in entry["rows"]:
			add(JE, entry["name"], row["account"], row["debit"] - row["credit"])

	wrong = {}
	for r in data["ledger"]:
		if r["voucher_type"] not in (SI, PI, JE):
			continue
		key = (r["voucher_type"], r["voucher_no"], r["account"])
		gap = r["amount"] - read.pop(key, 0.0)
		if abs(gap) > 0.05:
			wrong[key[:2]] = (key[0], key[1], None, "{0}: {1:,.2f}".format(r["account"], gap))
	for key, amount in read.items():
		if abs(amount) > 0.05:
			wrong[key[:2]] = (key[0], key[1], None, "{0}: not in ledger {1:,.2f}".format(key[2], amount))
	if not wrong:
		return []
	action = (
		"Check that each voucher has the Company GSTIN of the filter. A voucher with a blank or other "
		"Company GSTIN is not in the report."
	)
	return [
		finding(
			"C2",
			"Block",
			"Ledger of GST accounts does not agree with the vouchers that the report read",
			action,
			sorted(wrong.values()),
		)
	]


def _formulas(cells, hsn_total):
	out = []
	if any(abs(cells["6J"][h]) > layout.TOLERANCE for h in classify.HEADS):
		out.append(
			finding(
				"C3",
				"Block",
				"6J is not zero: 6B to 6H do not equal the net ITC on the Input ledgers",
				"Clear the Unclassified and ledger findings first. Then check set-off journals.",
			)
		)
	rcm = {h: cells["4G"][h] - cells["6C"][h] - cells["6D"][h] - cells["6F"][h] for h in classify.HEADS}
	if any(abs(v) > layout.TOLERANCE for v in rcm.values()):
		out.append(
			finding(
				"C3",
				"Block",
				"4G tax is not equal to 6C + 6D + 6F",
				"Each reverse charge journal must debit an Input account for the tax it credits to RCM.",
			)
		)
	if abs(hsn_total - cells["5N"]["taxable"]) > layout.TOLERANCE:
		out.append(
			finding(
				"C3",
				"Block",
				"Table 17 total {0:,.2f} is not equal to 5N {1:,.2f}".format(
					hsn_total, cells["5N"]["taxable"]
				),
				"5N has notes, charges and estimates that Table 17 items do not have. See the notes line "
				"of the HSN view.",
			)
		)
	return out


def _sales_checks(data):
	charges, no_hsn, units = [], [], {}
	totals = {}
	for inv in data["sales"]:
		_tax, _adjust, other = classify.split_sales_taxes(inv, data["accounts"])
		if other:
			for account, amount in other.items():
				totals[account] = totals.get(account, 0.0) + amount
			charges.append(voucher(SI, inv, ", ".join(sorted(other))))
		if any(not i.get("hsn") for i in inv["items"]):
			no_hsn.append(voucher(SI, inv))
		for item in inv["items"]:
			hsn = item.get("hsn") or ""
			if hsn and not hsn.startswith("99"):
				rates = _item_rate(inv, item)
				units.setdefault((hsn, rates), set()).add(item.get("uom"))
	out = []
	blank = [voucher(SI, inv) for inv in data["sales"] if not inv.get("gst_category")]
	if blank:
		out.append(
			finding(
				"C19",
				"Block",
				"Sales invoices with no GST Category are counted as B2B (4B)",
				"Set GST Category on the Customer and address. For submitted invoices, give the amount "
				"to the auditor.",
				blank,
			)
		)
	if charges:
		text = ", ".join("{0} {1:,.2f}".format(k, v) for k, v in sorted(totals.items()))
		out.append(
			finding(
				"C5",
				"Block",
				"Charges on tax rows are not in the turnover: " + text,
				"Ask the auditor if these charges are part of the value of supply. If yes, add the amount "
				"on the portal. For new invoices, bill the charge as an item line.",
				charges,
			)
		)
	if no_hsn:
		out.append(
			finding(
				"C9",
				"Block",
				"Outward items without HSN",
				"Set GST HSN Code on the Item. Submitted invoices: give the HSN to the auditor.",
				no_hsn,
			)
		)
	mixed = sorted(
		"{0}: {1}".format(k[0], ", ".join(sorted(u for u in v if u))) for k, v in units.items() if len(v) > 1
	)
	if mixed:
		out.append(
			finding(
				"C10",
				"Warn",
				"More than one unit for one HSN and rate",
				"Table 17 takes one unit. Convert the quantity: " + "; ".join(mixed[:15]),
				total=len(mixed),
			)
		)
	return out


def _item_rate(invoice, item):
	rate = 0.0
	for tax in invoice["taxes"]:
		if tax.get("detail") and item.get("key"):
			value = json.loads(tax["detail"]).get(item["key"])
			if isinstance(value, list) and value:
				rate += float(value[0] or 0)
	return round(rate, 2)


def _purchase_checks(data):
	dates, accounts = data["dates"], data["accounts"]
	late, ineligible, unregistered, old, blank_hsn = [], [], [], [], 0
	for inv in data["purchases"]:
		taxed = any(
			accounts.get(t["account_head"], (None,))[0] == "input" and t["amount"] for t in inv["taxes"]
		)
		bill = inv.get("bill_date")
		in_year = dates["start"] <= inv["date"] <= dates["end"]
		relevant = in_year or (bill and dates["start"] <= bill <= dates["end"])
		if not relevant:
			continue
		if in_year:
			blank_hsn += sum(1 for i in inv["items"] if not i.get("hsn"))
		if not taxed:
			continue
		if bill and (bill > inv["date"] or (inv["date"] - bill).days > LATE_BILL_DAYS):
			late.append(voucher(PI, inv, "bill date {0}".format(bill)))
		if in_year and inv.get("eligibility") == "Ineligible":
			ineligible.append(voucher(PI, inv))
		if in_year and inv.get("gst_category") == "Unregistered":
			unregistered.append(voucher(PI, inv, inv.get("supplier_gstin") or ""))
		if in_year and bill and bill < dates["previous_start"]:
			old.append(voucher(PI, inv, "bill date {0}".format(bill)))
	out = []
	if old:
		out.append(
			finding(
				"C4",
				"Block",
				"6A1 has bills older than the previous year",
				"6A1 must equal Table 13 of last year. Correct Supplier Invoice Date if it is wrong. If "
				"it is right, ask the auditor if the ITC is in time.",
				old,
			)
		)
	if late:
		out.append(
			finding(
				"C6",
				"Warn",
				"Supplier bill date is after posting or more than 180 days before it",
				"Correct Supplier Invoice Date (bill_date) on the Purchase Invoice. It moves ITC between "
				"6A1, 6B and 8C. Bills more than 365 days old are not in 8C.",
				late,
			)
		)
	if ineligible:
		out.append(
			finding(
				"C7",
				"Block",
				"Purchase marked Ineligible, but the tax is in the Input account",
				"If the ITC is allowed, set Eligibility For ITC to All Other ITC. If it is not, reverse "
				"it with a Journal Entry of type Reversal Of ITC.",
				ineligible,
			)
		)
	if unregistered:
		out.append(
			finding(
				"C8",
				"Warn",
				"Supplier is Unregistered, but the invoice charges GST",
				"Set GST Category on the Supplier and its address. A foreign supplier must be Overseas.",
				unregistered,
			)
		)
	if blank_hsn:
		out.append(
			finding(
				"C18",
				"Info",
				"{0} purchase lines have no HSN".format(blank_hsn),
				"No change is needed. Table 18 is not made by this report.",
				total=blank_hsn,
			)
		)
	return out


def _differences(rows, facts, portal):
	out = []
	for row in rows:
		if row["status"] != "Difference" or row["cell"] in layout.SUBTOTALS:
			continue
		cell = row["cell"]
		theirs = portal["cells"][cell]
		gap = ", ".join(
			"{0} {1:,.2f}".format(c.upper() if c != "taxable" else "Taxable", row[c] - theirs.get(c, 0.0))
			for c in classify.AMOUNTS
			if c in row and abs(row[c] - theirs.get(c, 0.0)) > layout.TOLERANCE
		)
		reasons, action = HINTS.get(cell, DEFAULT_HINT)
		out.append(
			finding(
				"D" + cell,
				"Warn",
				"Row {0}: books minus portal: {1}".format(cell, gap),
				"Usual reason: {0} What to do: {1}".format(reasons, action),
				_fact_vouchers(facts, layout.GROUPS.get(cell, (cell,))),
			)
		)
	return out


def _gstr9c(data, rows, facts, info):
	out = []
	if info["outside"]:
		out.append(
			finding(
				"C17",
				"Warn",
				"Income accounts that are not in the turnover: "
				+ ", ".join("{0} {1:,.2f}".format(k, v) for k, v in sorted(info["outside"].items())),
				"Ask the auditor if each one is a supply. If it is, type it in 5D, 5F or a 5 adjustment. "
				"Do not move it in the books.",
				sorted(
					{
						(r["voucher_type"], r["voucher_no"], r["posting_date"], r["account"])
						for r in data.get("income_vouchers", ())
						if r["account"] in info["outside"] and r["voucher_type"] in (SI, PI, JE)
					},
					key=lambda v: (v[0], v[2], v[1]),
				),
			)
		)
	if info["unmapped"]:
		out.append(
			finding(
				"9C14",
				"Warn",
				"Expense accounts with no GSTR-9C table 14 head: "
				+ ", ".join(
					"{0} (ITC {1:,.2f})".format(k, v) for k, v in sorted(info["unmapped"].items(), key=str)
				),
				"Rohit GST Settings, table GSTR-9C Expense Heads: add each account with its head.",
				total=len(info["unmapped"]),
			)
		)
	if any(row["cell"] in ("12B", "12C") and abs(row.get("total", 0)) > layout.TOLERANCE for row in rows):
		out.append(
			finding(
				"9C12",
				"Info",
				"Confirm the placement of table 12B and 12C",
				"The report puts 8C in 12B and 6A1 in 12C, as in the filed return. The form wording can "
				"be: 12B is ITC of earlier years claimed now, 12C is ITC booked now and claimed later. "
				"Ask the CA.",
			)
		)
	for row in rows:
		if row["status"] != "Difference":
			continue
		cell = row["cell"]
		key = cell if cell in gstr9c.HINTS else cell.split("-")[0].rstrip("ABCDEFPQRT")
		reasons, action = gstr9c.HINTS.get(key, DEFAULT_HINT)
		cells = {
			"5Q": ("4I", "4J"),
			"9-18": ("4I", "4J"),
			"9-18RC": ("4G",),
			"12B": ("8C",),
			"12C": ("6A1",),
		}.get(cell, ())
		vouchers = _fact_vouchers(facts, cells)
		if cell.startswith("14-"):
			vouchers = sorted(info["vouchers"].get(cell[3:], {}).values(), key=lambda v: (v[2], v[1]))
		out.append(
			finding(
				"9C " + cell,
				"Warn",
				"GSTR-9C {0}: books and the filed return differ".format(row["label"]),
				"Usual reason: {0} What to do: {1}".format(reasons, action),
				vouchers,
			)
		)
	return out


def build(data, facts, rows, portal, hsn_total, rows_9c, info_9c, availed=None):
	cells = layout.book_cells(facts, (portal or {}).get("cells"), availed)
	out = _unclassified(data, facts) + _completeness(data) + _formulas(cells, hsn_total)
	out += _purchase_checks(data) + _sales_checks(data)
	if portal:
		out += _differences(rows, facts, portal)
	out += _gstr9c(data, rows_9c, facts, info_9c)
	if data["missing_roles"]:
		out.append(
			finding(
				"S1",
				"Info",
				"Account roles not set: " + ", ".join(data["missing_roles"]),
				"Rohit GST Settings, table GST Account Roles: add each account with its role. Cash Ledger "
				"and RCM Payable also need the GST Head. Without a role, the entries are Unclassified.",
			)
		)
	if data["unused_accounts"]:
		moved = data.get("unused_movement")
		out.append(
			finding(
				"S2",
				"Block" if moved else "Info",
				"GST Settings accounts that no invoice uses: " + ", ".join(data["unused_accounts"]),
				"The report cannot tell if they are Input or Output, and does not read them. Add each "
				"one with the role Input or Output in Rohit GST Settings, table GST Account Roles.",
			)
		)
	order = {"Block": 0, "Warn": 1, "Info": 2}
	return sorted(out, key=lambda f: order[f["severity"]])


def frozen_note(date, frozen_upto):
	return FROZEN_NOTE if date and frozen_upto and date <= frozen_upto else ""
