"""GSTR-9C rows: turnover bridge, rate-wise tax, ITC and ITC by expense head.

No database access. The audited statements are not in the books: 5A and 12A are suggestions.
"""

from rohit_common.rohit_common.gstr9 import classify, layout

SLABS = (0.1, 0.25, 3, 5, 6, 12, 18, 28)
# Table 14 codes of the portal JSON
HEADS_14 = (
	("PURCHS", "Purchases"),
	("FRTCAR", "Freight / carriage"),
	("POFUEL", "Power and fuel"),
	("IMPGDS", "Imported goods"),
	("RNTEXP", "Rent and insurance"),
	("GDSLST", "Goods lost, stolen or gifted"),
	("RYLTES", "Royalties"),
	("EMPCST", "Employees' cost"),
	("CONCHR", "Conveyance charges"),
	("BNKCHR", "Bank charges"),
	("ENTCHR", "Entertainment charges"),
	("STNEXP", "Stationery, postage and other"),
	("RPRMNT", "Repair and maintenance"),
	("OTRMIS", "Other miscellaneous"),
	("CAPGDS", "Capital goods"),
	("ANEXP1", "IGST on import of goods"),
	("ANEXP2", "Reverse charge"),
)
UNMAPPED = "Unmapped"
NOTES_14 = "Notes"

# row -> (usual reason, what to do)
HINTS = {
	"5A": (
		"The audited statements group income in another way.",
		"Type 5A from the audited statements. Give each difference as a reason in table 6.",
	),
	"5ADJ": (
		"Sale of assets, notes booked as expense or export charges.",
		"Ask the auditor which adjustment letter (5B to 5O) each amount belongs to.",
	),
	"9": (
		"A different rate or taxable value in the return. The 18RC taxable value is an estimate.",
		"Compare the rate of the items and notes. If the books are right, ask the auditor.",
	),
	"12": (
		"ITC booked in one year and claimed in another.",
		"Check bill_date of the Purchase Invoices and the deferred ITC journals.",
	),
	"14": (
		"An expense account has another head in the filed return.",
		"Rohit GST Settings, table GSTR-9C Expense Heads: change the head of the account.",
	),
}


def _row(cell, label, portal=None, books=None, status=None):
	row = {"cell": cell, "label": label, "indent": 0}
	row.update(books or {})
	theirs = (portal or {}).get(cell)
	if status is None:
		if books is None:
			status = "No books source"
		elif portal is None:
			status = "Not imported"
		else:
			# An absent row of the file is nil
			theirs = theirs or dict.fromkeys(books, 0.0)
			gap = any(abs(books[c] - theirs[c]) > layout.TOLERANCE for c in books if c in theirs)
			status = "Difference" if gap else "Match"
	row["status"] = status
	out = [row]
	if theirs and status == "Difference":
		shared = [c for c in books if c in theirs]
		diff = {c: round(books[c] - theirs[c], 2) for c in shared}
		for name, values in (("Books", books), ("Portal", theirs), ("Difference", diff)):
			out.append(dict({c: values[c] for c in shared}, cell="", label=name, indent=1, status=""))
	elif theirs and books is None:
		out.append(dict(theirs, cell="", label="Portal", indent=1, status=""))
	return out


def turnover_bridge(data, facts):
	"""Return (turnover by ledger, sale value of assets, income accounts outside the turnover)."""
	items = [i for inv in data["sales"] for i in inv["items"]]
	asset_accounts = {i["income_account"] for i in items if i.get("is_asset")}
	ledgers = {i["income_account"] for i in items if not i.get("is_asset")} - asset_accounts

	lines = {a: data["income"].get(a, 0.0) for a in ledgers if a}
	assets = sum(i["amount"] for i in items if i.get("is_asset"))

	notes = {
		f["voucher"] for f in facts if f["voucher_type"] == "Journal Entry" and f["cell"] in ("4I", "4J")
	}
	for entry in data["journals"]:
		if entry["name"] not in notes:
			continue
		for row in entry["rows"]:
			skip = row["account"] in data["accounts"] or row["account"] in ledgers
			if (
				not skip
				and not row.get("round_off")
				and row.get("party_type") not in ("Customer", "Supplier")
			):
				key = "Notes booked in " + row["account"]
				lines[key] = lines.get(key, 0.0) + row["credit"] - row["debit"]

	outside = {
		a: v
		for a, v in data["income"].items()
		if a not in ledgers and a not in asset_accounts and abs(v) > layout.TOLERANCE
	}
	return lines, assets, outside


def _slab(taxable, tax):
	rate = tax / taxable * 100 if taxable else 0
	for slab in SLABS:
		if abs(rate - slab) <= max(slab * 0.03, 0.05):
			return "{0:g}".format(slab)
	return "Others"


def rate_rows(hsn_data, facts):
	"""Table 9: taxed outward supplies and reverse charge by rate."""
	out = {}

	def add(key, values):
		row = out.setdefault(key, layout.zero())
		layout.add(row, values)

	for item in hsn_data:
		if item["hsn"] == layout.NOTES_HSN:
			add(_slab(item["taxable"], sum(item[h] for h in classify.HEADS)), item)
		elif item.get("rate"):
			add("{0:g}".format(round(item["rate"], 2)), item)
	for f in facts:
		if f["cell"] == "4G":
			add(_slab(f["taxable"], sum(f[h] for h in classify.HEADS)) + "RC", f)
	return out


def expense_rows(data, facts):
	"""Table 14: {head: {taxable, total}} and the accounts that have no head."""
	out, unmapped, vouchers = {}, {}, {}

	def add(head, value=0.0, itc=0.0):
		row = out.setdefault(head, {"taxable": 0.0, "total": 0.0})
		row["taxable"] = round(row["taxable"] + value, 2)
		row["total"] = round(row["total"] + itc, 2)

	in_6b = {
		f["voucher"]
		for f in facts
		if f["voucher_type"] == "Purchase Invoice" and f["cell"] in ("6B-CG", "6B-IN")
	}
	year = data["dates"]
	for inv in data["purchases"]:
		# Imports of goods are on the ANEXP1 row, not in the expense heads
		imported = inv.get("gst_category") == "Overseas"
		if imported or not year["start"] <= inv["date"] <= year["end"]:
			continue
		per_item = classify.allocate_tax(inv["items"], inv["taxes"], data["accounts"], "input")
		for item, tax in zip(inv["items"], per_item):
			account = item.get("expense_account")
			head = "CAPGDS" if item.get("capital") else data["heads"].get(account, UNMAPPED)
			itc = sum(tax[h] for h in classify.HEADS) if inv["name"] in in_6b else 0.0
			add(head, item["amount"], itc)
			vouchers.setdefault(head, {})[inv["name"]] = (
				"Purchase Invoice",
				inv["name"],
				inv["date"],
				account or "",
			)
			if head == UNMAPPED:
				unmapped[account] = unmapped.get(account, 0.0) + itc

	for f in facts:
		itc = sum(f[h] for h in classify.HEADS)
		if f["cell"] == "6E":
			add("ANEXP1", itc=itc)
		elif f["cell"] in ("6C", "6D", "6F"):
			add("ANEXP2", itc=itc)
		elif f["cell"] in ("6B-CG", "6B-IN") and f["voucher_type"] == "Journal Entry":
			add("CAPGDS" if f["cell"] == "6B-CG" else NOTES_14, itc=itc)
	return out, unmapped, vouchers


def build(data, facts, hsn_data, portal=None):
	"""Return (report rows, bridge) for the GSTR-9C view."""
	cells = layout.book_cells(facts)
	lines, assets, outside = turnover_bridge(data, facts)
	books_5a = round(sum(lines.values()), 2)
	books_5p = round(books_5a + assets, 2)
	declared = cells["5N"]["taxable"]
	portal = portal["rows"] if portal else None

	def value(cell, label, amount, column="taxable", status=None):
		return _row(cell, label, portal, {column: round(amount, 2)}, status)

	rows = value("5A", "5A Turnover per audited statements (books suggestion)", books_5a)
	for name, amount in sorted(lines.items()):
		rows.append({"cell": "", "label": name, "indent": 1, "status": "", "taxable": round(amount, 2)})
	rows += value("5ADJ", "5B-5O Adjustments: sale value of assets (books suggestion)", assets)
	rows += value("5P", "5P Turnover after adjustments", books_5p)
	rows += value("5Q", "5Q Turnover in GSTR-9 (5N + 10 - 11)", declared)
	rows += value("5R", "5R Unreconciled turnover (5Q - 5P)", declared - books_5p)

	exempt = sum(cells[c]["taxable"] for c in ("5D", "5E", "5F"))
	zero_rated = cells["5A"]["taxable"] + cells["5B"]["taxable"]
	reverse = cells["5C"]["taxable"] + cells["5C1"]["taxable"]
	taxable = books_5p - exempt - zero_rated - reverse
	rows += value("7A", "7A Turnover after adjustments (5P)", books_5p)
	rows += value("7B", "7B Exempt, nil and non-GST", exempt)
	rows += value("7C", "7C Zero rated without tax", zero_rated)
	rows += value("7D", "7D Reverse charge outward", reverse)
	rows += value("7E", "7E Taxable turnover", taxable)
	rows += value(
		"7F", "7F Taxable turnover in GSTR-9 (4N - 4G)", cells["4N"]["taxable"] - cells["4G"]["taxable"]
	)
	rows += value(
		"7G", "7G Unreconciled taxable turnover", cells["4N"]["taxable"] - cells["4G"]["taxable"] - taxable
	)

	rates = rate_rows(hsn_data, facts)
	keys = set(rates) | {k[2:] for k, v in (portal or {}).items() if k.startswith("9-") and any(v.values())}
	payable = layout.zero()
	for key in sorted(keys):
		values = rates.get(key, layout.zero())
		layout.add(payable, values)
		rows += _row("9-" + key, "9 Rate " + key, portal, values)
	payable = {h: payable[h] for h in classify.HEADS}
	rows += _row("9P", "9P Total tax payable", portal, payable)
	rows += _row("9Q", "9Q Total tax paid", portal)

	def total(cell):
		return round(sum(cells[cell][h] for h in classify.HEADS), 2)

	claimed, earlier, later = total("7J"), total("6A1"), total("8C")
	books_12a = claimed + earlier - later
	for cell, label, amount in (
		("12A", "12A ITC per audited statements (books suggestion)", books_12a),
		("12B", "12B ITC booked in another year, claimed now (8C)", later),
		("12C", "12C ITC booked now, to take out (6A1)", earlier),
		("12D", "12D ITC per statements (12A + 12B - 12C)", books_12a + later - earlier),
		("12E", "12E ITC claimed in GSTR-9 (7J)", claimed),
		("12F", "12F Unreconciled ITC", books_12a + later - earlier - claimed),
	):
		rows += value(cell, label, amount, "total")

	heads, unmapped, vouchers = expense_rows(data, facts)
	grand = {"taxable": 0.0, "total": 0.0}
	others = ((NOTES_14, "Notes and adjustments without a head"), (UNMAPPED, "Other / unmapped"))
	for head, label in (*HEADS_14, *others):
		values = heads.get(head)
		if values is None and not any(((portal or {}).get("14-" + head) or {}).values()):
			continue
		values = values or {"taxable": 0.0, "total": 0.0}
		for col in grand:
			grand[col] = round(grand[col] + values[col], 2)
		status = "Add to a head" if head in (NOTES_14, UNMAPPED) else None
		rows += _row("14-" + head, "14 " + label, portal, values, status)
	rows += _row("14T", "14 Total ITC", portal, {"total": grand["total"]})
	return rows, {"outside": outside, "unmapped": unmapped, "vouchers": vouchers}
