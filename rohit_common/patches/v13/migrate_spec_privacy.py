# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Replaces the Private Only check of a rule spec with the Privacy field. It also removes every
deletion approval, because an approved list has no Action column. A second run changes nothing
in the specs.
"""
from __future__ import unicode_literals

import frappe

from rohit_common.utils.file_rules import RULE, clear_rule_cache
from rohit_common.utils.rule_deletion import reset_all_approvals

SPEC = "File Attachment Rule Spec"


def execute():
	# v13 runs patches before the schema sync
	for doctype in ("file_attachment_rule_spec", "file_attachment_rule_doctype",
			"file_attachment_rule_folder", "file_attachment_rule"):
		frappe.reload_doc("rohit_common", "doctype", doctype)
	# The old column stays in the database after the field is removed
	if frappe.db.has_column(SPEC, "private_only"):
		# private_only goes to 0, so that a second run keeps a later change of the user
		frappe.db.sql("""UPDATE `tabFile Attachment Rule Spec`
			SET privacy = 'Private Only', private_only = 0 WHERE private_only = 1""")
	frappe.db.sql("""UPDATE `tabFile Attachment Rule Spec` SET privacy = 'Any'
		WHERE IFNULL(privacy, '') = ''""")
	reset_all_approvals(frappe.get_all(RULE, pluck="name"))
	clear_rule_cache()
