# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from __future__ import unicode_literals

import unittest

import frappe

from rohit_common.utils.contact_utils import (
    get_contact_emails,
    get_contact_phones,
    get_contacts_emails,
    get_contacts_phones,
)
from rohit_common.utils.query_guard import assert_max_queries


class TestContactUtils(unittest.TestCase):
    def test_batch_matches_single_lookups(self):
        names = frappe.get_all("Contact", pluck="name", limit=20)
        phones = get_contacts_phones(names)
        emails = get_contacts_emails(names)
        for name in names:
            self.assertEqual(phones.get(name, ""), get_contact_phones(name))
            self.assertEqual(emails.get(name, ""), get_contact_emails(name))

    def test_batch_is_one_query_per_table(self):
        names = frappe.get_all("Contact", pluck="name", limit=50)
        # Warm the DocType meta first, so the count has only the data queries.
        get_contacts_phones(names)
        get_contacts_emails(names)
        with assert_max_queries(2, test_case=self):
            get_contacts_phones(names)
            get_contacts_emails(names)

    def test_quote_in_name_is_data_not_sql(self):
        self.assertEqual(get_contact_phones("x' OR '1'='1"), "")
        self.assertEqual(get_contact_emails('x" OR "1"="1'), "")

    def test_no_names(self):
        self.assertEqual(get_contacts_phones([]), {})
