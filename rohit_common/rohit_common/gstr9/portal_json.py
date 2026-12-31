"""Read a GSTR-9 JSON file from the portal into cell ids. No database access."""

import json
import re
from functools import wraps

MAX_BYTES = 5 * 1024 * 1024
TAX_KEYS = {"taxable": "txval", "cgst": "camt", "sgst": "samt", "igst": "iamt", "cess": "csamt"}
HEAD_KEYS = {"cgst": "camt", "sgst": "samt", "igst": "iamt", "cess": "csamt"}

# cell id -> (table, key)
SIMPLE_CELLS = {
	"4A": ("table4", "b2c"),
	"4B": ("table4", "b2b"),
	"4C": ("table4", "exp"),
	"4D": ("table4", "sez"),
	"4E": ("table4", "deemed"),
	"4F": ("table4", "at"),
	"4G": ("table4", "rchrg"),
	"4G1": ("table4", "ecom"),
	"4H": ("table4", "sub_totalAG1"),
	"4I": ("table4", "cr_nt"),
	"4J": ("table4", "dr_nt"),
	"4K": ("table4", "amd_pos"),
	"4L": ("table4", "amd_neg"),
	"4M": ("table4", "sub_totalIL"),
	"4N": ("table4", "sup_adv"),
	"5A": ("table5", "zero_rtd"),
	"5B": ("table5", "sez"),
	"5C": ("table5", "rchrg"),
	"5C1": ("table5", "ecom_14"),
	"5D": ("table5", "exmt"),
	"5E": ("table5", "nil"),
	"5F": ("table5", "non_gst"),
	"5G": ("table5", "sub_totalAF"),
	"5H": ("table5", "cr_nt"),
	"5I": ("table5", "dr_nt"),
	"5J": ("table5", "amd_pos"),
	"5K": ("table5", "amd_neg"),
	"5L": ("table5", "sub_totalHK"),
	"5M": ("table5", "tover_tax_np"),
	"5N": ("table5", "total_tover"),
	"6A": ("table6", "itc_3b"),
	"6A1": ("table6", "itc_otr"),
	"6A2": ("table6", "itc_net"),
	"6B": ("table6", "supp_non_rchrg"),
	"6C": ("table6", "supp_rchrg_unreg"),
	"6D": ("table6", "supp_rchrg_reg"),
	"6E": ("table6", "iog"),
	"6F": ("table6", "ios"),
	"6G": ("table6", "isd"),
	"6H": ("table6", "itc_clmd"),
	"6I": ("table6", "sub_totalBH"),
	"6J": ("table6", "difference"),
	"6K": ("table6", "tran1"),
	"6L": ("table6", "tran2"),
	"6M": ("table6", "other"),
	"6N": ("table6", "sub_totalKM"),
	"6O": ("table6", "total_itc_availed"),
	"8A": ("table8", "itc_2b"),
	"8B": ("table8", "itc_tot"),
	"8C": ("table8", "itc_inwd_supp"),
	"8D": ("table8", "differenceABC"),
	"8E": ("table8", "itc_nt_availd"),
	"8F": ("table8", "itc_nt_eleg"),
	"8G": ("table8", "iog_taxpaid"),
	"8H": ("table8", "iog_itc_availd"),
	"8H1": ("table8", "iog_nxt_yr"),
	"8I": ("table8", "differenceGH"),
	"8J": ("table8", "iog_itc_ntavaild"),
	"8K": ("table8", "tot_itc_lapsed"),
	"10": ("table10", "dbn_amd"),
	"11": ("table10", "cdn_amd"),
	"12": ("table10", "itc_rvsl"),
	"13": ("table10", "itc_availd"),
}


class PortalFileError(ValueError):
	pass


# The file can have text that the report shows: take only these shapes
HSN = r"\d{0,8}"
UNIT = r"[A-Za-z0-9 ().\-]{0,40}"
RATE = r"[A-Za-z0-9.]{1,10}"
CODE = r"[A-Z0-9]{1,10}"


def _text(value, pattern):
	text = "" if value is None else str(value)
	if not re.fullmatch(pattern, text):
		raise PortalFileError("The file has a text value in an unknown format.")
	return text


def _checked(parser):
	@wraps(parser)
	def wrapper(*args):
		try:
			return parser(*args)
		except (AttributeError, TypeError, KeyError, RecursionError):
			raise PortalFileError("The file is in an unknown format.")

	return wrapper


def _num(value):
	try:
		return round(float(value or 0), 2)
	except (TypeError, ValueError):
		raise PortalFileError("The file has a value that is not a number.")


def _amounts(node):
	"""Sum a row. A row is a dict, or a list of dicts split by ITC type."""
	rows = node if isinstance(node, list) else [node]
	out = dict.fromkeys(TAX_KEYS, 0.0)
	for row in rows:
		if not isinstance(row, dict):
			raise PortalFileError("The file has a row in an unknown format.")
		for col, key in TAX_KEYS.items():
			out[col] = round(out[col] + _num(row.get(key)), 2)
	return out


def _table(data, name):
	node = data.get(name) or {}
	if not isinstance(node, dict):
		raise PortalFileError("{0} is in an unknown format.".format(name))
	return node


def _load(content, gstin, fy_end_year, is_9c):
	if len(content.encode("utf-8")) > MAX_BYTES:
		raise PortalFileError("The file is larger than 5 MB.")
	try:
		data = json.loads(content)
	except ValueError:
		raise PortalFileError("The file is not valid JSON.")
	if not isinstance(data, dict):
		raise PortalFileError("The file is not a GSTR-9 return.")
	if is_9c:
		data = (data.get("gstr9cdata") or {}).get("audited_data")
		if not isinstance(data, dict):
			raise PortalFileError("The file is not a GSTR-9C return.")
	if data.get("gstin") != gstin:
		raise PortalFileError("The GSTIN in the file is not the GSTIN in the filter.")
	if data.get("fp") != "03{0}".format(fy_end_year):
		raise PortalFileError("The period in the file is not the Fiscal Year in the filter.")
	return data


@_checked
def parse(content, gstin, fy_end_year):
	"""Return {"cells": {cell: amounts}, "hsn": [rows]}. An absent row is nil."""
	data = _load(content, gstin, fy_end_year, False)
	cells = {}
	for cell, (table, key) in SIMPLE_CELLS.items():
		node = _table(data, table).get(key)
		cells[cell] = _amounts(node or {})
	goods = _table(data, "table6").get("supp_non_rchrg") or []
	cg = [r for r in goods if isinstance(r, dict) and r.get("itc_typ") == "cg"]
	cells["6B-CG"] = _amounts(cg)
	cells["6B-IN"] = _amounts([r for r in goods if isinstance(r, dict) and r.get("itc_typ") != "cg"])
	cells.update(_table_9(_table(data, "table9")))
	cells.update(_table_7(_table(data, "table7"), cells["6O"]))

	hsn = []
	for item in _table(data, "table17").get("items") or []:
		row = _amounts(item)
		row.update(
			hsn=_text(item.get("hsn_sc"), HSN),
			rate=_num(item.get("rt")),
			uom=_text(item.get("uqc"), UNIT),
			qty=_num(item.get("qty")),
		)
		hsn.append(row)
	return {"cells": cells, "hsn": hsn}


def _table_7(table, total_itc):
	"""A return with no reversal has only net_itc_aval. The other keys of table 7 are not known.
	7J is computed, not imported."""
	if set(table) - {"net_itc_aval", "chksum"}:
		return {}
	out = {cell: _amounts({}) for cell in ("7A", "7B", "7C", "7E", "7H", "7I")}
	out["7J"] = total_itc
	return out


def _table_9(table):
	"""9P tax payable, 9C paid in cash, 9I ITC used (by the head of the credit used)."""
	payable, cash, used = {}, {}, {}
	for head, key in HEAD_KEYS.items():
		node = table.get(key) or {}
		payable[head] = _num(node.get("txpyble"))
		cash[head] = _num(node.get("txpaid_cash"))
		used[head] = round(
			sum(_num((table.get(other) or {}).get("tax_paid_itc_" + key)) for other in HEAD_KEYS.values()), 2
		)
	return {"9P": payable, "9C": cash, "9I": used}


@_checked
def parse_9c(content, gstin, fy_end_year):
	"""Return {"rows": {row id: {column: amount}}} of a GSTR-9C file."""
	data = _load(content, gstin, fy_end_year, True)
	rows = {}
	t5, t7, t12 = (_table(data, name) for name in ("table5", "table7", "table12"))
	for cell, node, key, column in (
		("5A", t5, "turnovr", "taxable"),
		("5P", t5, "annul_turn_adj", "taxable"),
		("5Q", t5, "annul_turn_decl", "taxable"),
		("5R", t5, "unrec_turnovr", "taxable"),
		("7A", t7, "annul_turn_adj", "taxable"),
		("7B", t7, "othr_turnovr", "taxable"),
		("7C", t7, "zero_sup", "taxable"),
		("7E", t7, "tax_turn_annul", "taxable"),
		("7F", t7, "tax_turn_adj", "taxable"),
		("7G", t7, "unrec_tax_turn", "taxable"),
		("12A", t12, "itc_avail", "total"),
		("12B", t12, "itc_book_earl", "total"),
		("12C", t12, "itc_book_curr", "total"),
		("12D", t12, "itc_avail_audited", "total"),
		("12E", t12, "itc_claim", "total"),
		("12F", t12, "unrec_itc", "total"),
	):
		rows[cell] = {column: _num(node.get(key))}
	rows["5ADJ"] = {"taxable": round(rows["5P"]["taxable"] - rows["5A"]["taxable"], 2)}
	rows["7D"] = {"taxable": round(_num(t7.get("rev_sup")) + _num(t7.get("rev_sup_ecom")), 2)}

	t9 = _table(data, "table9")
	for rate in t9.get("rate") or []:
		values = _amounts(
			dict(
				rate,
				txval=rate.get("tax_val"),
				camt=rate.get("cgst"),
				samt=rate.get("sgst"),
				iamt=rate.get("igst"),
				csamt=rate.get("cess"),
			)
		)
		rows["9-{0}".format(_text(rate.get("desc"), RATE))] = values
	for cell, key in (("9P", "tot_amt_payable"), ("9Q", "tot_amt_paid")):
		node = t9.get(key) or {}
		rows[cell] = {h: _num(node.get(h)) for h in HEAD_KEYS}

	for item in _table(data, "table14").get("items") or []:
		rows["14-{0}".format(_text(item.get("desc"), CODE))] = {
			"taxable": _num(item.get("val")),
			"total": _num(item.get("itc_avail")),
		}
	rows["14T"] = {"total": round(sum(v["total"] for k, v in rows.items() if k.startswith("14-")), 2)}
	return {"rows": rows}
