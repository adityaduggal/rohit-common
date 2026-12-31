# Copyright (c) 2026, Rohit Industries Group and contributors
# For license information, please see license.txt

"""GSTR-9 working: books figures in form order, compared with the portal JSON."""

import frappe
from frappe import _
from frappe.utils import escape_html, get_url_to_form

from rohit_common.rohit_common.gstr9 import classify, findings, gstr9c, layout, portal_json, source_v13

VOUCHER_CAP = 30
REPORT = "GSTR-9 Working RIGPL"
CACHE_SECONDS = 3600
MONEY = (("taxable", "Taxable Value"), ("cgst", "CGST"), ("sgst", "SGST"), ("igst", "IGST"), ("cess", "Cess"))


def _cache_key(key):
	return "gstr9_portal:{0}".format(key)


@frappe.whitelist(methods=["POST"])
def upload_portal_json(content: str, company_gstin: str, fiscal_year: str) -> dict:
	"""Check a portal JSON and keep it for this user. The filter carries only the key."""
	report = frappe.get_doc("Report", REPORT)
	if not report.is_permitted() or not frappe.has_permission(report.ref_doctype, "report"):
		frappe.throw(_("You cannot use this report."), frappe.PermissionError)
	is_9c = '"gstr9cdata"' in content
	parse = portal_json.parse_9c if is_9c else portal_json.parse
	try:
		parse(content, company_gstin, source_v13.period(fiscal_year).end.year)
	except portal_json.PortalFileError as error:
		frappe.throw(_("The portal file is not used. {0}").format(str(error)))
	key = frappe.generate_hash(length=16)
	frappe.cache().set_value(_cache_key(key), content, user=frappe.session.user, expires_in_sec=CACHE_SECONDS)
	return {"key": key, "field": "portal_9c_key" if is_9c else "portal_key"}


def execute(filters=None):
	filters = frappe._dict(filters or {})
	for field in ("company", "company_gstin", "fiscal_year"):
		if not filters.get(field):
			frappe.throw(_("Set the filter {0}").format(field))
	view = filters.get("view") or "GSTR-9"
	columns = _columns(view)
	dates = source_v13.period(filters.fiscal_year)
	locked = source_v13.locked_out(filters.company, dates)
	if locked:
		return columns, [], _locked_message(locked)

	data = source_v13.read(filters.company, filters.company_gstin, filters.fiscal_year)
	facts = classify.classify(
		data, data["accounts"], dates.start, dates.end, dates.cash_start, dates.cash_end
	)
	portal, note = _portal(filters, dates, "portal_key", portal_json.parse)
	portal_9c, note_9c = _portal(filters, dates, "portal_9c_key", portal_json.parse_9c)
	note += note_9c
	availed = classify.availed_itc(data["ledger"], data["accounts"], facts)
	form_rows = layout.rows(facts, portal, availed)
	hsn_data = hsn_data_rows(data, facts, dates)
	hsn = layout.hsn_rows(hsn_data, (portal or {}).get("hsn"))
	rows_9c, info_9c = gstr9c.build(data, facts, hsn_data, portal_9c)
	found = findings.build(data, facts, form_rows, portal, hsn[-1]["taxable"], rows_9c, info_9c, availed)

	if view == "Vouchers":
		rows = _voucher_rows(facts, filters.get("cell"))
	elif view == "HSN (Table 17)":
		rows = hsn
	elif view == "GSTR-9C":
		rows = rows_9c
	else:
		rows = [_unclassified_row(facts), *form_rows]
	# The JS moves a hidden block below the data. With no rows there is no data: show it here
	message = note + '<div class="gstr9-explainer{0}">{1}</div>'.format(
		" hidden" if rows else "", _explainer(found, data["frozen_upto"])
	)
	return columns, rows, message


def _column(fieldname, label, fieldtype="Data", width=120, **extra):
	return dict(fieldname=fieldname, label=_(label), fieldtype=fieldtype, width=width, **extra)


def _columns(view):
	money = [_column(f, label, "Currency", 130) for f, label in MONEY]
	status = _column("status", "Status", width=120)
	if view == "Vouchers":
		return [
			_column("cell", "Cell", width=70),
			_column("voucher_type", "Voucher Type", width=120),
			_column("voucher", "Voucher", "Dynamic Link", 150, options="voucher_type"),
			_column("date", "Date", "Date", 100),
			_column("party", "Party", width=200),
			_column("rule", "Rule", width=60),
			*money,
		]
	if view == "HSN (Table 17)":
		return [
			_column("hsn", "HSN", width=110),
			_column("rate", "Rate %", "Float", 70),
			_column("uom", "Unit", width=90),
			_column("qty", "Quantity", "Float", 110),
			*money,
			status,
		]
	if view == "GSTR-9C":
		return [
			_column("cell", "Cell", width=90),
			_column("label", "Description", width=380),
			_column("taxable", "Value", "Currency", 140),
			*money[1:4],
			_column("total", "Total ITC", "Currency", 140),
			status,
		]
	return [
		_column("cell", "Cell", width=70),
		_column("label", "Description", width=330),
		*money,
		status,
		_column("vouchers", "Vouchers", "Int", 90),
	]


def _locked_message(locked):
	lines = "".join(
		"<li>{0}</li>".format(
			escape_html(_("You can read {0} of {1} {2} records.").format(readable, total, doctype))
		)
		for doctype, readable, total in locked
	)
	return "<p><b>{0}</b></p><ul>{1}</ul><p>{2}</p>".format(
		_("No totals: you cannot read all vouchers of this period."),
		lines,
		_("Ask a System Manager for the Transaction Lock bypass role, or remove your User Permission."),
	)


def _portal(filters, dates, field, parse):
	key = filters.get(field)
	if not key:
		return None, ""
	content = None
	if str(key).isalnum():
		content = frappe.cache().get_value(_cache_key(key), user=frappe.session.user, expires=True)
	if not content:
		return None, '<p class="text-danger">{0}</p>'.format(
			escape_html(_("The portal file has expired. Load it again."))
		)
	try:
		return parse(content, filters.company_gstin, dates.end.year), ""
	except portal_json.PortalFileError as error:
		return None, '<p class="text-danger">{0}</p>'.format(
			escape_html(_("The portal file is not used. {0}").format(str(error)))
		)


def _unclassified_row(facts):
	unknown = [f for f in facts if f["cell"] == "U"]
	row = {
		"cell": "U",
		"label": _("Unclassified GST entries (must be zero)"),
		"indent": 0,
		"vouchers": len(unknown) or None,
		"status": "Difference" if unknown else "Match",
	}
	for head in classify.HEADS:
		row[head] = sum(f[head] for f in unknown)
	return row


def _voucher_rows(facts, cell):
	cells = layout.GROUPS.get(cell, (cell,)) if cell else None
	rows = [f for f in facts if not cells or f["cell"] in cells]
	return sorted(rows, key=lambda f: (f["cell"], f["date"], f["voucher"]))


def hsn_data_rows(data, facts, dates):
	"""Table 17 input rows: outward items, then the journal notes, which have no HSN."""
	out = []
	for inv in data["sales"]:
		if not dates.start <= inv["date"] <= dates.end:
			continue
		per_item = classify.allocate_tax(inv["items"], inv["taxes"], data["accounts"], "output")
		_tax, adjust, _charges = classify.split_sales_taxes(inv, data["accounts"])
		total = sum(i["amount"] for i in inv["items"])
		for item, tax in zip(inv["items"], per_item):
			share = item["amount"] / total if total else 0
			service = (item.get("hsn") or "").startswith("99")
			out.append(
				dict(
					tax,
					hsn=item.get("hsn") or "",
					uom="" if service else item.get("uom"),
					qty=0.0 if service else item.get("qty") or 0.0,
					taxable=item["amount"] + adjust * share,
				)
			)
	for f in facts:
		if f["voucher_type"] == "Journal Entry" and f["cell"] in ("4I", "4J"):
			sign = -1 if f["cell"] == "4I" else 1
			row = {h: sign * f[h] for h in classify.AMOUNTS}
			out.append(dict(row, hsn=layout.NOTES_HSN, rate=0, uom="", qty=0.0))
	return out


def _link(doctype, name):
	return '<a href="{0}">{1}</a>'.format(escape_html(get_url_to_form(doctype, name)), escape_html(name))


def _finding_html(found, frozen_upto):
	items = []
	for doctype, name, date, note in found["vouchers"][:VOUCHER_CAP]:
		notes = [n for n in (note, findings.frozen_note(date, frozen_upto)) if n]
		items.append(
			"<li>{0} {1} {2}</li>".format(
				escape_html(doctype), _link(doctype, name), escape_html("; ".join(notes))
			)
		)
	more = len(found["vouchers"]) - len(items)
	if more > 0:
		items.append("<li>{0}</li>".format(escape_html(_("and {0} more").format(more))))
	return "<p><b>[{0}] {1}</b> ({2})<br>{3}</p><ul>{4}</ul>".format(
		escape_html(found["severity"]),
		escape_html(found["title"]),
		found["total"],
		escape_html(found["action"]),
		"".join(items),
	)


def _explainer(found, frozen_upto):
	body = "".join(_finding_html(f, frozen_upto) for f in found) or "<p>{0}</p>".format(_("No findings."))
	frozen = (
		_(
			"Accounts are frozen up to {0}. Do not edit frozen or filed vouchers: give the amount "
			"to the auditor for Tables 10 to 14."
		).format(frozen_upto)
		if frozen_upto
		else ""
	)
	return """<details open><summary>{findings_title}</summary>
<p>{rule} {frozen}</p>{body}</details>
<details><summary>{columns_title}</summary><ul>
<li><b>Cell, Description</b>: the row of the GSTR-9 form.</li>
<li><b>Taxable Value, CGST, SGST, IGST, Cess</b>: the books figure. Table 9 shows tax payable, cash
paid and ITC used. ITC used is by the head of the credit, not of the liability.</li>
<li><b>Status</b>: Match (within Rs 1), Difference, Not imported (no portal file), No books source,
Type a figure.</li>
<li><b>Vouchers</b>: the number of vouchers behind the figure. Click it to see them.</li>
<li><b>Estimate</b>: the 4G taxable value is tax / 18%.</li>
<li><b>Table 17</b>: items by HSN, rate and unit. Journal notes are on their own line.</li>
<li><b>GSTR-9C</b>: Value is turnover, taxable or expense value. Total ITC is all tax heads
together. 5A and 12A are suggestions from the books: use the audited statements. Reason tables 6, 8,
10, 13 and 15 are not made: write them from the differences.</li>
</ul></details>
<details><summary>{managers_title}</summary><ul>
<li><b>Filters</b>: Company, Company GSTIN, Fiscal Year, View, and Cell for the Vouchers view. Journal
Entries have no GSTIN: all of the company are read.</li>
<li><b>Load Portal JSON</b>: reads a GSTR-9 or GSTR-9C JSON from your computer. The
server keeps it for one hour and does not save it.</li>
<li><b>Rohit GST Settings</b>, table GSTR-9C Expense Heads: the table 14 head of each expense
account. Cost of Goods Sold accounts are Purchases.</li>
<li><b>GST Settings</b>: the Input and Output accounts.</li>
<li><b>Rohit GST Settings</b>, table GST Account Roles: RCM Payable, Cash Ledger, TDS/TCS Credit,
Import Duty Clearing, Deferred Input, and Input or Output for an account that no invoice uses.</li>
<li><b>Permission</b>: you must be able to read all vouchers of the period. The Transaction Lock
bypass role in Rohit Settings gives this.</li>
</ul></details>""".format(
		findings_title=_("Findings and help"),
		columns_title=_("Columns"),
		managers_title=_("For managers"),
		rule=_("Do not change books only to match a filed return."),
		frozen=escape_html(frozen),
		body=body,
	)
