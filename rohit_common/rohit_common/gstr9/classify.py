"""Classification rules for GSTR-9. No database access.

Input: neutral rows from source_v13. Output: facts. One fact is one voucher in one
cell. Accounts are a dict: account -> (role, head). Roles: output, input, rcm,
cash, tds, duty, deferred. Heads: cgst, sgst, igst, cess.
"""

import json

HEADS = ("cgst", "sgst", "igst", "cess")
AMOUNTS = ("taxable", *HEADS)
# Rate for the taxable value of reverse charge journals. The ledgers do not hold it.
RCM_ESTIMATE_RATE = 0.18
# A next-year bill date older than this is a typing error, not ITC of the year.
MAX_CARRY_DAYS = 365
TOLERANCE = 0.005


def amounts(**values):
	out = dict.fromkeys(AMOUNTS, 0.0)
	out.update({k: round(v, 2) for k, v in values.items()})
	return out


def fact(cell, voucher_type, row, rule, values, party=None):
	out = dict(
		cell=cell,
		voucher_type=voucher_type,
		voucher=row["name"],
		date=row["date"],
		party=party or row.get("party") or "",
		rule=rule,
	)
	out.update(amounts(**values))
	return out


def _by_head(pairs):
	out = dict.fromkeys(HEADS, 0.0)
	for head, value in pairs:
		if head in out:
			out[head] += value
	return out


def _has_tax(values):
	return any(abs(values.get(h, 0)) > TOLERANCE for h in HEADS)


def allocate_tax(items, taxes, accounts, role):
	"""Spread each GST tax row over its item rows. Return per item {head: amount, rate}."""
	out = [dict.fromkeys(HEADS, 0.0) for _ in items]
	for row in out:
		row["rate"] = 0.0
	rows_of = {}
	for idx, item in enumerate(items):
		rows_of.setdefault(item.get("key"), []).append(idx)
	for tax in taxes:
		account_role, head = accounts.get(tax["account_head"], (None, None))
		if account_role != role or head not in HEADS or not tax.get("detail"):
			continue
		sign = -1 if tax.get("deduct") else 1
		for key, value in json.loads(tax["detail"]).items():
			indexes = rows_of.get(key)
			if not indexes:
				continue
			rate, amount = [*value, 0, 0][:2] if isinstance(value, list) else (value, 0)
			total = sum(items[i]["amount"] for i in indexes)
			for i in indexes:
				share = items[i]["amount"] / total if total else 1.0 / len(indexes)
				out[i][head] += sign * float(amount or 0) * share
				out[i]["rate"] += float(rate or 0)
	return out


def split_sales_taxes(invoice, accounts):
	"""Return (output tax by head, S6 taxable adjustment, S7 charges not in turnover)."""
	income = {i.get("income_account") for i in invoice["items"]}
	tax, adjust, charges = [], 0.0, {}
	for row in invoice["taxes"]:
		role, head = accounts.get(row["account_head"], (None, None))
		if role == "output":
			tax.append((head, row["amount"]))
		elif role == "rcm":
			continue
		elif row["account_head"] in income:
			adjust += row["amount"]
		elif abs(row["amount"]) > TOLERANCE:
			charges[row["account_head"]] = charges.get(row["account_head"], 0.0) + row["amount"]
	return _by_head(tax), adjust, charges


def _sales_cell(category, taxed, is_return):
	if category == "Overseas":
		cell = "4C" if taxed else "5A"
	elif category == "SEZ":
		cell = "4D" if taxed else "5B"
	elif category == "Deemed Export":
		cell = "4E"
	elif category == "Unregistered":
		cell = "4A"
	else:
		cell = "4B"
	if is_return:
		return "4I" if cell.startswith("4") else "5H"
	return cell


def sales_invoice(invoice, accounts):
	"""Rules S1 to S7."""
	tax, adjust, _charges = split_sales_taxes(invoice, accounts)
	sign = -1 if invoice.get("is_return") else 1
	exempt = sum(i["amount"] for i in invoice["items"] if i.get("is_nil_exempt"))
	non_gst = sum(i["amount"] for i in invoice["items"] if i.get("is_non_gst"))
	taxable = invoice["net_total"] + adjust - exempt - non_gst

	if invoice.get("reverse_charge") == "Y":
		cell = "5H" if invoice.get("is_return") else "5C"
	else:
		cell = _sales_cell(invoice.get("gst_category"), _has_tax(tax), invoice.get("is_return"))

	out = []
	if abs(taxable) > TOLERANCE or _has_tax(tax):
		values = {h: sign * tax[h] for h in HEADS}
		out.append(fact(cell, "Sales Invoice", invoice, "S", dict(values, taxable=sign * taxable)))
	for value, exempt_cell in ((exempt, "5D"), (non_gst, "5F")):
		if abs(value) > TOLERANCE:
			target = "5H" if invoice.get("is_return") else exempt_cell
			out.append(fact(target, "Sales Invoice", invoice, "S", {"taxable": sign * value}))
	return out


def _itc_period(bill_date, date, fy_start, fy_end):
	"""P1, P2 and P3. None: the invoice has no cell for this year."""
	if fy_start <= date <= fy_end:
		return "6A1" if bill_date and bill_date < fy_start else "6B"
	if date > fy_end and bill_date and fy_start <= bill_date <= fy_end:
		if (date - bill_date).days <= MAX_CARRY_DAYS:
			return "8C"
	return None


def purchase_invoice(invoice, accounts, fy_start, fy_end):
	period = _itc_period(invoice.get("bill_date"), invoice["date"], fy_start, fy_end)
	if not period:
		return []
	signed = [(t, accounts.get(t["account_head"], (None, None))) for t in invoice["taxes"]]
	signed = [(t["amount"] * (-1 if t.get("deduct") else 1), role, head) for t, (role, head) in signed]
	itc = _by_head((head, amount) for amount, role, head in signed if role == "input")
	rcm = _by_head((head, -amount) for amount, role, head in signed if role == "rcm")
	no_head = any(role == "rcm" and head not in HEADS and amount for amount, role, head in signed)
	if not _has_tax(itc) and not _has_tax(rcm) and not no_head:
		return []

	def make(cell, values):
		return fact(cell, "Purchase Invoice", invoice, "P", values)

	if no_head:
		return [make("U", itc)] if period != "8C" else []
	if _has_tax(rcm):
		# Reverse charge is of the year of posting, also with an older bill date
		if period == "8C":
			return []
		itc_cell = "6D" if _registered(invoice.get("gst_category")) else "6C"
		if invoice.get("gst_category") == "Overseas":
			itc_cell = "6F"
		out = [make("4G", dict(rcm, taxable=invoice["net_total"]))]
		return [*out, make(itc_cell, itc)] if _has_tax(itc) else out
	if period != "6B":
		return [make(period, itc)]

	per_item = allocate_tax(invoice["items"], invoice["taxes"], accounts, "input")
	capital = _by_head(
		(h, row[h]) for item, row in zip(invoice["items"], per_item) if item.get("capital") for h in HEADS
	)
	out = []
	if _has_tax(capital):
		out.append(make("6B-CG", capital))
	rest = {h: itc[h] - capital[h] for h in HEADS}
	if _has_tax(rest):
		out.append(make("6B-IN", rest))
	return out


def _registered(category):
	return bool(category) and category not in ("Unregistered", "Overseas")


class Journal:
	"""One Journal Entry, summed by role. Net values are debit minus credit."""

	def __init__(self, entry, accounts):
		self.entry = entry
		self.debit, self.credit, self.other, self.parties = {}, {}, 0.0, {}
		self.gst, self.no_head = False, False
		names = {}
		for row in entry["rows"]:
			role, head = accounts.get(row["account"], (None, None))
			if row.get("party_type") in ("Customer", "Supplier"):
				names.setdefault(row["party_type"], set()).add(row.get("party"))
			if role:
				self.no_head = self.no_head or (role in ("rcm", "cash") and head not in HEADS)
				# The import duty clearing account is only the other side of J2
				self.gst = self.gst or role != "duty"
				for side, store in (("debit", self.debit), ("credit", self.credit)):
					if row[side]:
						heads = store.setdefault(role, {})
						heads[head] = heads.get(head, 0.0) + row[side]
			elif row.get("party_type") in ("Customer", "Supplier"):
				self.parties[(row["party_type"], "Dr" if row["debit"] else "Cr")] = row
			elif not row.get("round_off"):
				self.other += row["debit"] - row["credit"]

		self.mixed = any(len(v) > 1 for v in names.values())

	def net(self, role):
		debit, credit = self.debit.get(role, {}), self.credit.get(role, {})
		return _by_head((h, debit.get(h, 0) - credit.get(h, 0)) for h in HEADS)

	def side(self, side, role):
		store = self.debit if side == "Dr" else self.credit
		return _by_head(store.get(role, {}).items())

	def has(self, side, role):
		return role in (self.debit if side == "Dr" else self.credit)

	def party(self, party_type, side):
		return self.parties.get((party_type, side))

	def make(self, cell, rule, values, party_row=None):
		return fact(cell, "Journal Entry", self.entry, rule, values, party=(party_row or {}).get("party"))


def _negate(values):
	return {h: -values[h] for h in HEADS}


def _rule_reversal(j):
	net = j.net("input")
	if not _has_tax(net):
		return None
	if sum(net.values()) > 0:
		return [j.make("6H", "J10", net)]
	reversal = j.entry.get("reversal_type") or ""
	cell = "7C" if "42" in reversal else "7H"
	return [j.make(cell, "J10", _negate(net))]


def _rule_journal(j):
	"""Return the facts of one Journal Entry, or None when no rule matches."""
	if j.entry.get("voucher_type") == "Reversal Of ITC":
		return _rule_reversal(j)
	# More than one party cannot be split, and a role account needs a head
	if j.no_head or (j.mixed and any(j.has(s, r) for s in ("Dr", "Cr") for r in ("input", "output", "rcm"))):
		return None
	if j.has("Cr", "deferred") and j.has("Dr", "input"):
		return [j.make("TAKEBACK", "J9", j.net("input"))]
	if j.has("Dr", "deferred") and j.has("Cr", "input"):
		return [j.make("DEFER", "J9", j.net("input"))]
	if j.has("Cr", "rcm") and j.has("Dr", "input"):
		return _rcm_journal(j)
	if j.has("Dr", "input") and j.has("Cr", "duty"):
		return [j.make("6E", "J2", j.net("input"))]

	customer_cr, customer_dr = j.party("Customer", "Cr"), j.party("Customer", "Dr")
	if j.has("Dr", "output") and customer_cr:
		values = dict(j.net("output"), taxable=j.other)
		return [j.make("4I", "J5", values, customer_cr)]
	if j.has("Cr", "output") and customer_dr:
		values = dict(_negate(j.net("output")), taxable=-j.other)
		return [j.make("4J", "J6", values, customer_dr)]
	for note_rule, input_side, party_side in (("J7", "Cr", "Dr"), ("J8", "Dr", "Cr")):
		supplier = j.party("Supplier", party_side)
		if j.has(input_side, "input") and supplier:
			cell = "6B-CG" if supplier.get("capital") else "6B-IN"
			return [j.make(cell, note_rule, j.net("input"), supplier)]

	paid = j.has("Dr", "output") or j.has("Dr", "rcm")
	if paid and (j.has("Cr", "input") or j.has("Cr", "cash")) and not j.parties:
		return _payment_journal(j)
	movement = set(j.debit) | set(j.credit)
	if movement <= {"cash", "tds"} and not j.has("Cr", "cash"):
		return []
	return None


def _rcm_journal(j):
	tax = j.net("input")
	supplier = j.party("Supplier", "Cr") or j.party("Supplier", "Dr")
	if supplier and _registered(supplier.get("gst_category")):
		cell = "6D"
	elif tax["igst"] and not (supplier and supplier.get("gst_category") != "Overseas"):
		cell = "6F"
	else:
		cell = "6C"
	# 4G is the liability; 6C, 6D and 6F are the credit taken
	liability = _negate(j.net("rcm"))
	estimate = sum(liability.values()) / RCM_ESTIMATE_RATE
	return [
		j.make("4G", "J1", dict(liability, taxable=estimate), supplier),
		j.make(cell, "J1", tax, supplier),
	]


def _payment_journal(j):
	"""J3 (ITC used) and J4 (cash). One entry can be both."""
	out = []
	used = _negate(j.net("input"))
	if _has_tax(used):
		out.append(j.make("9I", "J3", used))
	cash = j.side("Cr", "cash")
	if _has_tax(cash):
		out.append(j.make("9C", "J4", cash))
	return out


def journal_entry(entry, accounts):
	"""Rules J1 to J12. An entry with no GST account has no fact."""
	j = Journal(entry, accounts)
	if not j.gst:
		return []
	facts = _rule_journal(j)
	if facts is None:
		values = _by_head(
			(h, row["debit"] - row["credit"])
			for row in entry["rows"]
			for role, h in [accounts.get(row["account"], (None, None))]
			if role
		)
		return [j.make("U", "J12", values)]
	return facts


def _consume(queue, amount, tag):
	"""Take amount from the open deferrals: first those of its own year, then the oldest.
	Return {tag of the deferral: amount}. None: there is no deferral on record."""
	out = {}
	for entry in sorted(queue, key=lambda e: e[0] != tag):
		take = min(amount, entry[1])
		if take > TOLERANCE:
			entry[1] -= take
			amount -= take
			out[entry[0]] = out.get(entry[0], 0.0) + take
	if abs(amount) > TOLERANCE:
		out[None] = amount
	return out


def resolve_deferred(facts, fy_start, fy_end):
	"""J9: place deferred ITC and its take-back for the year [fy_start, fy_end].

	Deferred in the year: out of 6B. Taken back in the same year: back into 6B.
	Taken back in the year for an older deferral: 6A1. Taken back next year
	for a deferral of this year: 8C. The open balance is kept for each head.
	"""

	def tag_of(date):
		if date < fy_start:
			return "prior"
		return "year" if date <= fy_end else "next"

	queues = {h: [] for h in HEADS}
	out = []
	for f in sorted(facts, key=lambda f: (f["date"], f["cell"] == "TAKEBACK")):
		if f["cell"] not in ("DEFER", "TAKEBACK"):
			out.append(f)
			continue
		tag = tag_of(f["date"])
		if f["cell"] == "DEFER":
			for h in HEADS:
				queues[h].append([tag, -f[h]])
			if tag == "year":
				out.append(dict(f, cell="6B-IN"))
			continue
		parts = {"6B-IN": {}, "6A1": {}, "8C": {}}
		for h in HEADS:
			for source, amount in _consume(queues[h], f[h], tag).items():
				if tag == "year":
					cell = "6B-IN" if source == "year" else "6A1"
				elif tag == "next" and source == "year":
					cell = "8C"
				else:
					continue
				parts[cell][h] = parts[cell].get(h, 0.0) + amount
		for cell, values in parts.items():
			if values:
				out.append(dict(f, cell=cell, **{h: round(values.get(h, 0.0), 2) for h in HEADS}))
	return out


def availed_itc(ledger, accounts, facts):
	"""6A: net movement on the Input ledgers, without set-off and reversal entries."""
	excluded = {
		f["voucher"]
		for f in facts
		if f["voucher_type"] == "Journal Entry"
		and (f["rule"] in ("J3", "J4") or (f["rule"] == "J10" and f["cell"] != "6H"))
	}
	pairs = []
	for r in ledger:
		role, head = accounts.get(r["account"], (None, None))
		if role == "input" and not (r["voucher_type"] == "Journal Entry" and r["voucher_no"] in excluded):
			pairs.append((head, r["amount"]))
	return {h: round(v, 2) for h, v in _by_head(pairs).items()}


def in_window(f, fy_start, fy_end, cash_start, cash_end):
	"""Keep the facts that belong to the year."""
	if f["cell"] == "9C":
		return cash_start <= f["date"] <= cash_end
	if f["cell"] in ("8C", "DEFER", "TAKEBACK"):
		return True
	return fy_start <= f["date"] <= fy_end


def classify(data, accounts, fy_start, fy_end, cash_start, cash_end):
	"""All facts of one year. 6A1 and 8C come from the bill date or the take-back."""
	facts = []
	for inv in data["sales"]:
		if fy_start <= inv["date"] <= fy_end:
			facts += sales_invoice(inv, accounts)
	for inv in data["purchases"]:
		facts += purchase_invoice(inv, accounts, fy_start, fy_end)
	for entry in data["journals"]:
		facts += [
			f for f in journal_entry(entry, accounts) if in_window(f, fy_start, fy_end, cash_start, cash_end)
		]
	return resolve_deferred(facts, fy_start, fy_end)
