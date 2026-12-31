"""Rows of GSTR-9 tables 4 to 14, their formulas and the comparison with the portal."""

from rohit_common.rohit_common.gstr9.classify import AMOUNTS, HEADS

TOLERANCE = 1.0
ALL = AMOUNTS
TXVAL = ("taxable",)
TAX = HEADS

# (cell, label, columns, source). Source: books, formula, portal or typed.
ROWS = (
	("4A", "Supplies to unregistered persons (B2C)", ALL, "books"),
	("4B", "Supplies to registered persons (B2B)", ALL, "books"),
	("4C", "Exports with payment of tax", ALL, "books"),
	("4D", "Supplies to SEZ with payment of tax", ALL, "books"),
	("4E", "Deemed exports", ALL, "books"),
	("4F", "Advances on which tax is paid", ALL, "typed"),
	("4G", "Inward supplies on reverse charge (taxable is an estimate)", ALL, "books"),
	("4G1", "Supplies by an e-commerce operator, section 9(5)", ALL, "typed"),
	("4H", "Sub-total 4A to 4G1", ALL, "formula"),
	("4I", "Credit notes (-)", ALL, "books"),
	("4J", "Debit notes (+)", ALL, "books"),
	("4K", "Amendments (+)", ALL, "portal"),
	("4L", "Amendments (-)", ALL, "portal"),
	("4M", "Sub-total 4I to 4L", ALL, "formula"),
	("4N", "Supplies on which tax is payable", ALL, "formula"),
	("5A", "Zero rated supply (export) without tax", TXVAL, "books"),
	("5B", "Supply to SEZ without tax", TXVAL, "books"),
	("5C", "Outward supplies on which the recipient pays tax", TXVAL, "books"),
	("5C1", "Supplies through e-commerce, section 9(5)", TXVAL, "typed"),
	("5D", "Exempted (items flagged nil or exempt)", TXVAL, "books"),
	("5E", "Nil rated", TXVAL, "typed"),
	("5F", "Non-GST supply", TXVAL, "books"),
	("5G", "Sub-total 5A to 5F", TXVAL, "formula"),
	("5H", "Credit notes (-)", TXVAL, "books"),
	("5I", "Debit notes (+)", TXVAL, "typed"),
	("5J", "Amendments (+)", TXVAL, "portal"),
	("5K", "Amendments (-)", TXVAL, "portal"),
	("5L", "Sub-total 5H to 5K", TXVAL, "formula"),
	("5M", "Turnover on which tax is not payable", TXVAL, "formula"),
	("5N", "Total turnover (4N + 5M - 4G)", ALL, "formula"),
	("6A", "ITC availed (books: net movement on the Input ledgers)", TAX, "formula"),
	("6A1", "ITC of earlier years in 6A", TAX, "books"),
	("6A2", "Net ITC of the year (6A - 6A1)", TAX, "formula"),
	("6B", "Inward supplies, not imports, not reverse charge", TAX, "formula"),
	("6B-CG", "of which capital goods", TAX, "books"),
	("6B-IN", "of which inputs and input services", TAX, "books"),
	("6C", "Reverse charge, unregistered suppliers", TAX, "books"),
	("6D", "Reverse charge, registered suppliers", TAX, "books"),
	("6E", "Import of goods", TAX, "books"),
	("6F", "Import of services", TAX, "books"),
	("6G", "ITC from ISD", TAX, "typed"),
	("6H", "ITC reclaimed", TAX, "books"),
	("6I", "Sub-total 6B to 6H", TAX, "formula"),
	("6J", "Difference (6I - 6A2)", TAX, "formula"),
	("6K", "TRAN-1", TAX, "typed"),
	("6L", "TRAN-2", TAX, "typed"),
	("6M", "Other ITC", TAX, "typed"),
	("6N", "Sub-total 6K to 6M", TAX, "typed"),
	("6O", "Total ITC availed (6I + 6N)", TAX, "formula"),
	("7A", "Reversal, rule 37", TAX, "typed"),
	("7B", "Reversal, rule 39", TAX, "typed"),
	("7C", "Reversal, rules 42 and 43", TAX, "books"),
	("7E", "Reversal, section 17(5)", TAX, "typed"),
	("7H", "Other reversals", TAX, "books"),
	("7I", "Total reversed (7A to 7H)", TAX, "formula"),
	("7J", "Net ITC (6O - 7I)", TAX, "formula"),
	("8A", "ITC as per GSTR-2B", TAX, "portal"),
	("8B", "ITC as per 6B", TAX, "formula"),
	("8C", "ITC of this year, availed next year", TAX, "books"),
	("8D", "Difference (8A - 8B - 8C)", TAX, "formula"),
	("8E", "ITC available but not availed", TAX, "typed"),
	("8F", "ITC available but not eligible", TAX, "typed"),
	("8G", "IGST paid on import of goods", TAX, "portal"),
	("8H", "IGST credit on import of goods (6E)", TAX, "formula"),
	("8H1", "Import ITC availed next year", TAX, "typed"),
	("8I", "Difference (8G - 8H)", TAX, "portal"),
	("8J", "Import ITC not availed", TAX, "portal"),
	("8K", "Total ITC lapsed", TAX, "portal"),
	("9P", "9. Tax payable (from 4N)", TAX, "formula"),
	("9C", "9. Paid in cash (May to next April)", TAX, "books"),
	("9I", "9. ITC used, by the head of the credit", TAX, "books"),
	("10", "Supplies declared through amendments (+)", ALL, "portal"),
	("11", "Supplies reduced through amendments (-)", ALL, "portal"),
	("12", "ITC reversed next year", TAX, "portal"),
	("13", "ITC availed next year (8C)", TAX, "formula"),
)

SIX_PARTS = ("6B-CG", "6B-IN", "6C", "6D", "6E", "6F", "6H")

# cell -> list of (sign, cell)
FORMULAS = (
	("4H", [(1, c) for c in ("4A", "4B", "4C", "4D", "4E", "4F", "4G", "4G1")]),
	("4M", [(-1, "4I"), (1, "4J"), (1, "4K"), (-1, "4L")]),
	("4N", [(1, "4H"), (1, "4M")]),
	("5G", [(1, c) for c in ("5A", "5B", "5C", "5C1", "5D", "5E", "5F")]),
	("5L", [(-1, "5H"), (1, "5I"), (1, "5J"), (-1, "5K")]),
	("5M", [(1, "5G"), (1, "5L")]),
	("5N", [(1, "4N"), (1, "5M"), (-1, "4G")]),
	("6B", [(1, "6B-CG"), (1, "6B-IN")]),
	("6A", [(1, "6A1"), *((1, c) for c in SIX_PARTS)]),
	("6A2", [(1, "6A"), (-1, "6A1")]),
	("6I", [(1, c) for c in SIX_PARTS]),
	("6J", [(1, "6I"), (-1, "6A2")]),
	("6O", [(1, "6I"), (1, "6N")]),
	("7I", [(1, c) for c in ("7A", "7B", "7C", "7E", "7H")]),
	("7J", [(1, "6O"), (-1, "7I")]),
	("8B", [(1, "6B")]),
	("8H", [(1, "6E")]),
	("9P", [(1, "4N")]),
	("13", [(1, "8C")]),
)

NOTES_HSN = "Notes without HSN"
# Totals of other rows: a difference is reported on the parts
SUBTOTALS = ("4H", "4M", "4N", "5G", "5L", "5M", "5N", "6A", "6A2", "6I", "6J", "6O", "7I", "7J", "9P")

# Cells that show the vouchers of more than one cell
GROUPS = {
	"6B": ("6B-CG", "6B-IN"),
	"6A": ("6A1", *SIX_PARTS),
	"13": ("8C",),
	"8B": ("6B-CG", "6B-IN"),
	"8H": ("6E",),
}


def zero():
	return dict.fromkeys(AMOUNTS, 0.0)


def add(target, values, sign=1):
	for col in AMOUNTS:
		target[col] = round(target[col] + sign * values.get(col, 0.0), 2)
	return target


def book_cells(facts, portal_cells=None, availed=None):
	cells = {row[0]: zero() for row in ROWS}
	for f in facts:
		if f["cell"] in cells:
			add(cells[f["cell"]], f)
	for cell, parts in FORMULAS:
		total = zero()
		if cell == "6A" and availed is not None:
			# From the ledger, so that 6J can show a gap
			parts, total = [], add(total, availed)
		for sign, part in parts:
			add(total, cells[part], sign)
		cells[cell] = total
	if portal_cells:
		cells["8D"] = add(add(add(zero(), portal_cells["8A"]), cells["8B"], -1), cells["8C"], -1)
	return cells


def differs(books, portal, columns):
	return any(abs(books.get(c, 0.0) - portal.get(c, 0.0)) > TOLERANCE for c in columns)


def rows(facts, portal=None, availed=None):
	"""Report rows in form order. Books, Portal and Difference child rows when they differ."""
	portal_cells = (portal or {}).get("cells")
	cells = book_cells(facts, portal_cells, availed)
	counts = {}
	for f in facts:
		counts[f["cell"]] = counts.get(f["cell"], 0) + 1
	out = []
	for cell, label, columns, source in ROWS:
		count = sum(counts.get(c, 0) for c in GROUPS.get(cell, (cell,)))
		row = {"cell": cell, "label": label, "indent": 0, "vouchers": count or None}
		# 8D needs 8A, which only the portal has
		has_books = source in ("books", "formula") and not (cell == "8D" and not portal_cells)
		if has_books:
			row.update({c: cells[cell][c] for c in columns})
		theirs = portal_cells.get(cell) if portal_cells else None
		row["status"] = _status(source, has_books, cells[cell], theirs, columns)
		out.append(row)
		if theirs is None:
			continue
		if row["status"] == "Difference":
			diff = add(add(zero(), cells[cell]), theirs, -1)
			for name, values in (("Books", cells[cell]), ("Portal", theirs), ("Difference", diff)):
				child = {"cell": "", "label": name, "indent": 1, "status": ""}
				child.update({c: values.get(c, 0.0) for c in columns})
				out.append(child)
		elif not has_books and any(theirs.get(c) for c in columns):
			child = {"cell": "", "label": "Portal", "indent": 1, "status": ""}
			child.update({c: theirs.get(c, 0.0) for c in columns})
			out.append(child)
	return out


def _status(source, has_books, books, theirs, columns):
	if not has_books:
		return "Type a figure" if source == "typed" else "No books source"
	if theirs is None:
		return "Not imported"
	return "Difference" if differs(books, theirs, columns) else "Match"


def hsn_rows(data_rows, portal_rows=None):
	"""data_rows: dicts with hsn, rate, uom, qty and amounts. Grouped by HSN and rate."""
	groups = {}
	for r in data_rows:
		key = (r["hsn"], round(r.get("rate") or 0, 2))
		units = groups.setdefault(key, {})
		unit = units.setdefault(r.get("uom") or "", dict(zero(), qty=0.0))
		add(unit, r)
		unit["qty"] = round(unit["qty"] + r.get("qty", 0.0), 3)
	theirs = {}
	for r in portal_rows or []:
		total = theirs.setdefault((r["hsn"], round(r["rate"], 2)), dict(zero(), qty=0.0))
		add(total, r)
		total["qty"] = round(total["qty"] + r["qty"], 3)

	out, grand = [], dict(zero(), qty=0.0)
	for key in sorted(set(groups) | set(theirs)):
		units = groups.get(key, {})
		books = dict(zero(), qty=0.0)
		for unit in units.values():
			add(books, unit)
			books["qty"] = round(books["qty"] + unit["qty"], 3)
		add(grand, books)
		portal = theirs.get(key, dict(zero(), qty=0.0))
		status = "Not imported"
		if key[0] == NOTES_HSN:
			status = "Add to an HSN"
		elif portal_rows:
			status = "Difference" if differs(books, portal, (*AMOUNTS, "qty")) else "Match"
		out.append(
			dict(
				books,
				hsn=key[0],
				rate=key[1],
				uom=", ".join(sorted(u for u in units if u)),
				status=status,
				indent=0,
			)
		)
		if len(units) > 1:
			out += [dict(v, hsn="", uom=u, label=u, indent=1) for u, v in sorted(units.items())]
		if status == "Difference":
			diff = dict(add(add(zero(), books), portal, -1), qty=round(books["qty"] - portal["qty"], 3))
			out += [
				dict(v, hsn=name, indent=1)
				for name, v in (("Books", books), ("Portal", portal), ("Difference", diff))
			]
	out.append(dict(grand, hsn="Total", indent=0, qty=None))
	return out
