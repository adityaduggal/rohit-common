# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""User guides in `docs/user/`, shown in a desk dialog."""
from __future__ import unicode_literals

import os
import re

import frappe
from frappe import _
from frappe.utils import escape_html, md_to_html

# These headings are shown in red, so that a reader does not miss them
RED_SECTIONS = {"who-can-attach-public-files-when-public-only-wins"}


@frappe.whitelist()
def get_file_attachment_guide():
	"""Returns the guide as HTML, with each `##` section collapsed."""
	# Same access as File Attachment Rule
	frappe.only_for("System Manager")
	# get_app_path changes "-" to "_" in the parts that it joins, so join the file name here
	path = os.path.join(frappe.get_app_path("rohit_common"), "docs", "user", "file-attachments.md")
	with open(path, encoding="utf-8") as guide_file:
		intro, *sections = re.split(r"^## ", guide_file.read(), flags=re.MULTILINE)
	html = [md_to_html(intro)]
	for section in sections:
		title, body = section.split("\n", 1)
		section_id = get_section_id(title)
		style = ' class="text-danger"' if section_id in RED_SECTIONS else ""
		html.append('<details data-guide-section="{0}"><summary><b{1}>{2}</b></summary>{3}</details>'.format(
			section_id, style, escape_html(title), md_to_html(body)))
	return "".join(html)


def get_section_id(title):
	return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def guide_link(section, label=None):
	"""A link that opens a guide section (file_attachment_guide.js)."""
	if "System Manager" not in frappe.get_roles():
		return ""
	return '<p><a href="#" data-attachment-guide="{0}">{1}</a></p>'.format(
		section, label or _("Open the File Attachment Guide"))
