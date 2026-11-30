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


# The file names in docs/user/ without ".md". Only these can be read.
GUIDES = ("file-attachments", "website-settings", "navbar", "rohit-settings")

# A markdown link to another guide or to a section: href="navbar.md#x" or href="#x"
GUIDE_HREF = re.compile(r'href="(?:([a-z-]+)\.md)?(?:#([a-z0-9-]+))?"')


@frappe.whitelist()
def get_guide(guide):
	"""Returns a guide as HTML, with each `##` section collapsed."""
	# Same access as Rohit Settings and File Attachment Rule
	frappe.only_for("System Manager")
	if guide not in GUIDES:
		frappe.throw(_("There is no guide {0}").format(escape_html(guide)))
	# get_app_path changes "-" to "_" in the parts that it joins, so join the file name here
	path = os.path.join(frappe.get_app_path("rohit_common"), "docs", "user", guide + ".md")
	with open(path, encoding="utf-8") as guide_file:
		intro, *sections = re.split(r"^## ", guide_file.read(), flags=re.MULTILINE)
	html = [md_to_html(intro)]
	for section in sections:
		title, body = section.split("\n", 1)
		section_id = get_section_id(title)
		style = ' class="text-danger"' if section_id in RED_SECTIONS else ""
		html.append('<details data-guide-section="{0}"><summary><b{1}>{2}</b></summary>{3}</details>'.format(
			section_id, style, escape_html(title), md_to_html(body)))
	return link_guides("".join(html), guide)


def link_guides(html, current_guide):
	"""Changes the markdown links between guides into links that open the guide dialog."""
	def replace(match):
		guide, section = match.group(1) or current_guide, match.group(2) or ""
		if guide not in GUIDES or not (match.group(1) or section):
			return match.group(0)
		return 'href="#" data-guide="{0}" data-section="{1}"'.format(guide, section)

	return GUIDE_HREF.sub(replace, html)


def get_section_id(title):
	return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


@frappe.whitelist()
def get_file_attachment_guide():
	return get_guide("file-attachments")


def guide_link(section, label=None):
	"""A link that opens a guide section (file_attachment_guide.js)."""
	if "System Manager" not in frappe.get_roles():
		return ""
	return '<p><a href="#" data-attachment-guide="{0}">{1}</a></p>'.format(
		section, label or _("Open the File Attachment Guide"))
