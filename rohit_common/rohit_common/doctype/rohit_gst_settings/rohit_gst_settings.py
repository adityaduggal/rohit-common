# Copyright (c) 2021, Rohit Industries Ltd. and contributors
# For license information, please see license.txt


import frappe
from frappe import _
from frappe.model.document import Document


class RohitGSTSettings(Document):
	def validate(self):
		# mandatory_depends_on is checked only in the browser in v13
		for row in self.get("gst_account_roles") or []:
			if row.role in ("RCM Payable", "Cash Ledger", "Input", "Output") and not row.gst_head:
				frappe.throw(_("GST Account Roles row {0}: set the GST Head.").format(row.idx))
