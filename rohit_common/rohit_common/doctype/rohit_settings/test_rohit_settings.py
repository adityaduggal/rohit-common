# -*- coding: utf-8 -*-
# Copyright (c) 2020, Rohit Industries Ltd. and Contributors
# See license.txt
from __future__ import unicode_literals

import re
import unittest

import frappe


class TestRohitSettings(unittest.TestCase):
    def setUp(self):
        self.settings = frappe.get_single("Rohit Settings")
        self._original_locked_doctypes = [d.as_dict() for d in self.settings.locked_doctypes]

    def tearDown(self):
        self.settings = frappe.get_single("Rohit Settings")
        self.settings.set("locked_doctypes", self._original_locked_doctypes)
        self.settings.save(ignore_permissions=True)

    def test_valid_lock_condition_saves(self):
        self.settings.set("locked_doctypes", [])
        self.settings.append(
            "locked_doctypes",
            {
                "document_type": "Sales Invoice",
                "days_to_keep": 30,
                "doctype_conditions": "outstanding_amount != 0",
            },
        )
        self.settings.save(ignore_permissions=True)
        self.assertEqual(len(self.settings.locked_doctypes), 1)

    def test_and_chained_lock_condition_saves(self):
        self.settings.set("locked_doctypes", [])
        self.settings.append(
            "locked_doctypes",
            {
                "document_type": "Sales Invoice",
                "days_to_keep": 700,
                "doctype_conditions": "outstanding_amount != 0 AND docstatus = 1",
            },
        )
        self.settings.save(ignore_permissions=True)
        self.assertEqual(len(self.settings.locked_doctypes), 1)

    def test_missing_document_type_throws(self):
        self.settings.set("locked_doctypes", [])
        self.settings.append("locked_doctypes", {"days_to_keep": 30})
        with self.assertRaises(frappe.ValidationError):
            self.settings.save(ignore_permissions=True)

    def test_zero_days_to_keep_throws(self):
        self.settings.set("locked_doctypes", [])
        self.settings.append(
            "locked_doctypes", {"document_type": "Sales Invoice", "days_to_keep": 0}
        )
        with self.assertRaises(frappe.ValidationError):
            self.settings.save(ignore_permissions=True)

    def test_malformed_condition_throws(self):
        self.settings.set("locked_doctypes", [])
        self.settings.append(
            "locked_doctypes",
            {
                "document_type": "Sales Invoice",
                "days_to_keep": 30,
                "doctype_conditions": "DROP TABLE tabUser",
            },
        )
        with self.assertRaises(frappe.ValidationError):
            self.settings.save(ignore_permissions=True)

    def test_file_deletion_policy_condition_must_parse(self):
        """The file auto-deletion job put this text straight into SQL and failed with 1064."""
        from rohit_common.rohit_common.doctype.rohit_settings.rohit_settings import RohitSettings

        bad = frappe._dict(document_type="Sales Invoice",
            doctype_conditions="docstatus==1 AND outstanding_amount == 0")
        with self.assertRaises(frappe.ValidationError):
            RohitSettings.validate_doctype_conditions(bad, "Auto Deletion Policy for Files")

        good = frappe._dict(document_type="Sales Invoice",
            doctype_conditions="docstatus = 1 AND outstanding_amount = 0")
        RohitSettings.validate_doctype_conditions(good, "Auto Deletion Policy for Files")

    def test_version_days_to_keep_must_be_set(self):
        from rohit_common.rohit_common.doctype.rohit_settings.rohit_settings import RohitSettings

        bad = frappe._dict(auto_delete_from_version=[
            frappe._dict(document_type="Route History", days_to_keep=0)])
        with self.assertRaises(frappe.ValidationError):
            RohitSettings.validate_version_days(bad)

        good = frappe._dict(auto_delete_from_version=[
            frappe._dict(document_type="Route History", days_to_keep=30)])
        RohitSettings.validate_version_days(good)


class TestNavbarColors(unittest.TestCase):
    color_name = "_Test Navbar Color"

    def setUp(self):
        frappe.get_doc(
            {"doctype": "Color", "__newname": self.color_name, "color": "#1a2b3c"}
        ).insert(ignore_permissions=True)
        self.link("navbar_color", self.color_name)
        self.link("navbar_text_color", None)

    def tearDown(self):
        frappe.db.rollback()

    def link(self, field, color_name):
        frappe.db.set_value("Rohit Settings", "Rohit Settings", field, color_name)

    def boot_colors(self):
        from rohit_common.utils.rohit_common_utils import extend_bootinfo

        bootinfo = frappe._dict()
        extend_bootinfo(bootinfo)
        return bootinfo.navbar_colors

    def test_boot_has_only_linked_colors(self):
        self.assertEqual(self.boot_colors(), {"navbar_color": "#1a2b3c"})

    def test_boot_skips_value_that_is_not_hex(self):
        frappe.db.set_value("Color", self.color_name, "color", "red; } body {")
        self.assertEqual(self.boot_colors(), {})


class TestDialogCustomizations(unittest.TestCase):
    RULE = (
        '{"Update Items": {"Sales Order": [{"fieldname": "idx", "label": "Sr No", '
        '"fieldtype": "Int", "after": "item_code"}]}}'
    )

    def tearDown(self):
        frappe.db.rollback()

    def save(self, text):
        settings = frappe.get_single("Rohit Settings")
        settings.dialog_customizations = text
        settings.save(ignore_permissions=True)

    def test_valid_rule_saves_and_reaches_the_boot_data(self):
        from rohit_common.utils.rohit_common_utils import extend_bootinfo

        self.save(self.RULE)
        bootinfo = frappe._dict()
        extend_bootinfo(bootinfo)
        columns = bootinfo.dialog_customizations["Update Items"]["Sales Order"]
        self.assertEqual(columns[0]["fieldname"], "idx")

    def test_empty_value_gives_empty_boot_data(self):
        from rohit_common.utils.rohit_common_utils import get_dialog_customizations

        self.save("")
        self.assertEqual(get_dialog_customizations(), {})

    def test_text_that_is_not_json_throws(self):
        with self.assertRaises(frappe.ValidationError):
            self.save("{Update Items")

    def test_wrong_shape_throws(self):
        for text in (
            "[]",
            '{"Update Items": []}',
            '{"Update Items": {"Sales Order": {}}}',
            '{"Update Items": {"Sales Order": [{"fieldname": "idx", "label": "Sr No", "fieldtype": "Link"}]}}',
            '{"Update Items": {"Sales Order": [{"fieldname": "Idx;", "label": "Sr No", "fieldtype": "Int"}]}}',
            '{"Update Items": {"Sales Order": [{"fieldname": "idx", "label": "Sr No", "fieldtype": "Int", "x": 1}]}}',
        ):
            with self.assertRaises(frappe.ValidationError, msg=text):
                self.save(text)

    def test_value_that_is_not_valid_never_reaches_the_boot_data(self):
        from rohit_common.utils.rohit_common_utils import get_dialog_customizations

        frappe.db.set_value("Rohit Settings", "Rohit Settings", "dialog_customizations", "{bad")
        self.assertEqual(get_dialog_customizations(), {})


class TestUserGuides(unittest.TestCase):
    def pages(self):
        from rohit_common.utils.guide_utils import GUIDES, get_guide

        return {guide: get_guide(guide) for guide in GUIDES}

    def test_links_between_guides_point_to_a_section(self):
        pages = self.pages()
        links = [link for html in pages.values()
            for link in re.findall(r'data-guide="([a-z-]+)" data-section="([a-z0-9-]*)"', html)]
        self.assertTrue(links)
        for guide, section in links:
            if section:
                self.assertIn('<details data-guide-section="{}">'.format(section), pages[guide],
                    "{}.md#{}".format(guide, section))

    def test_no_markdown_link_is_left(self):
        for guide, html in self.pages().items():
            self.assertNotRegex(html, r'href="[^"]*\.md', guide)

    def test_rohit_settings_guide_names_each_field(self):
        html = self.pages()["rohit-settings"]
        skip = ("Section Break", "Column Break")
        for df in frappe.get_meta("Rohit Settings").fields:
            # The guide shows the API keys as one table of services
            if df.fieldtype in skip or "client_" in df.fieldname:
                continue
            self.assertIn("<strong>{}</strong>".format(df.label), html)

    def test_unknown_guide_throws(self):
        from rohit_common.utils.guide_utils import get_guide

        with self.assertRaises(frappe.ValidationError):
            get_guide("../hooks")
