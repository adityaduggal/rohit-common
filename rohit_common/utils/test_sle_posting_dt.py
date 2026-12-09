# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
from unittest.mock import patch

import frappe
from erpnext.stock import stock_ledger
from frappe.tests.utils import FrappeTestCase

from rohit_common.utils import sle_posting_dt
from rohit_common.utils.sle_posting_dt import COLUMN, INDEX, rewrite

SELECT = "select name from `tabStock Ledger Entry` where item_code = %(item_code)s and "


class TestRewrite(FrappeTestCase):
    """Text only: no ledger data is needed."""

    def test_plain_timestamp_uses_the_column(self):
        query = SELECT + "timestamp(posting_date, posting_time) > timestamp(%(d)s, %(t)s) " \
            "order by timestamp(posting_date,posting_time)"
        self.assertEqual(
            rewrite(query),
            SELECT + f"{COLUMN} > timestamp(%(d)s, %(t)s) order by {COLUMN}",
        )

    def test_seconds_form_keeps_whole_second_meaning(self):
        left = "timestamp(posting_date, time_format(posting_time, %(f)s))"
        right = "timestamp(%(d)s, time_format(%(t)s, %(f)s))"
        expected = {
            "=": f"({COLUMN} >= {right} and {COLUMN} < {right} + interval 1 second)",
            ">": f"{COLUMN} >= {right} + interval 1 second",
            ">=": f"{COLUMN} >= {right}",
            "<": f"{COLUMN} < {right}",
            "<=": f"{COLUMN} < {right} + interval 1 second",
        }
        for op, condition in expected.items():
            self.assertEqual(rewrite(f"{SELECT}{left} {op} {right}"), SELECT + condition, op)

    def test_date_or_time_block(self):
        block = """(posting_date < %(posting_date)s or (posting_date = %(posting_date)s and
            time_format(posting_time, %(time_format)s) < time_format(%(posting_time)s, %(time_format)s)))"""
        right = "timestamp(%(posting_date)s, time_format(%(posting_time)s, %(time_format)s))"
        self.assertEqual(
            rewrite(SELECT + block + " order by timestamp(posting_date, posting_time)"),
            SELECT + f"{COLUMN} < {right} order by {COLUMN}",
        )

    def test_query_builder_form_gets_the_column_and_a_limit(self):
        # Bin.update_qty: the whole ledger of the item is read and only the first row is used
        head = "SELECT `qty_after_transaction` FROM `tabStock Ledger Entry` WHERE `item_code`=%(param1)s "
        tail = "ORDER BY TIMESTAMP(`posting_date`,`posting_time`) DESC,`creation` DESC"
        self.assertEqual(
            rewrite(head + tail),
            head + f"ORDER BY {COLUMN} DESC,`creation` DESC limit 1",
        )
        self.assertEqual(
            rewrite(head + tail + " LIMIT 1"),
            head + f"ORDER BY {COLUMN} DESC,`creation` DESC LIMIT 1",
        )

    def test_forced_index_is_swapped_only_for_a_time_range(self):
        base = "select count(name) from `tabStock Ledger Entry` force index (item_warehouse) where "
        self.assertEqual(
            rewrite(base + "timestamp(posting_date, posting_time) >= %(t)s"),
            f"select count(name) from `tabStock Ledger Entry` force index ({INDEX}) where {COLUMN} >= %(t)s",
        )
        valuation = base + "valuation_rate >= 0 order by posting_date desc, posting_time desc"
        self.assertEqual(rewrite(valuation), valuation)

    def test_other_queries_are_not_changed(self):
        for query in (
            "select name from `tabStock Entry` where timestamp(posting_date, posting_time) > %(t)s",
            "select 1 from `tabStock Ledger Entry` sle, `tabItem` i "
            "where timestamp(posting_date, posting_time) > %(t)s",
            "select name from `tabStock Ledger Entry` where posting_date > %(d)s",
            f"select name from `tabStock Ledger Entry` where {COLUMN} > %(t)s",
        ):
            self.assertEqual(rewrite(query), query)


class TestAgainstLedger(FrappeTestCase):
    """The rewritten queries must return the same rows as ERPNext's own text."""

    def setUp(self):
        if not frappe.db.has_column("Stock Ledger Entry", COLUMN):
            self.skipTest(f"Run bench migrate first: {COLUMN} is not on the Stock Ledger Entry")
        sle_posting_dt.state.clear()
        self.points = self.get_points()
        if not self.points:
            self.skipTest("No item with 200 to 3000 ledger entries on this site")

    def test_previous_sle_of_current_voucher(self):
        for point in self.points:
            for operator in ("<", "<="):
                self.assert_same(lambda: [stock_ledger.get_previous_sle_of_current_voucher(dict(point), operator)])

    def test_stock_ledger_entries(self):
        for point in self.points:
            for operator in ("<", "<=", ">", ">="):
                for order in ("asc", "desc"):
                    self.assert_same(
                        lambda: stock_ledger.get_stock_ledger_entries(dict(point), operator, order, "limit 5")
                    )

    def test_whole_second_comparisons(self):
        query = (
            SELECT + "warehouse = %(warehouse)s and is_cancelled = 0 and "
            "timestamp(posting_date, time_format(posting_time, %(time_format)s)) {op} "
            "timestamp(%(posting_date)s, time_format(%(posting_time)s, %(time_format)s)) order by name"
        )
        for point in self.points:
            values = dict(point, time_format="%H:%i:%s")
            for op in ("=", ">", ">=", "<", "<="):
                self.assert_same(lambda: frappe.db.sql(query.format(op=op), values, as_dict=1))

    def test_the_index_is_used(self):
        plan = frappe.db.sql(
            "explain " + SELECT + "warehouse = %(warehouse)s and is_cancelled = 0 and "
            "timestamp(posting_date, posting_time) < timestamp(%(posting_date)s, %(posting_time)s) "
            "order by timestamp(posting_date, posting_time) desc, creation desc limit 1",
            self.points[0],
            as_dict=1,
        )
        self.assertEqual(plan[0].key, INDEX)

    def assert_same(self, run):
        """Runs the lookup with ERPNext's own text, then rewritten, and compares the rows."""
        with patch.object(sle_posting_dt, "rewrite", side_effect=lambda query: query):
            original = self.keys(run())
        self.assertEqual(self.keys(run()), original)

    @staticmethod
    def keys(rows):
        """
        The sort keys of the rows, or the names when a query has no sort key. Two entries of
        one item with the same time and creation are tied: ERPNext does not say which comes
        first, and each plan picks one. So a tie must not fail the test.
        """
        return [(row.get("timestamp"), row.get("creation")) if "timestamp" in row else row.get("name")
                for row in rows]

    @staticmethod
    def get_points():
        """Five moments of one item, taken from its own entries so that equal times occur."""
        item = frappe.db.sql(
            "select item_code, warehouse from `tabStock Ledger Entry` where is_cancelled = 0 "
            "group by item_code, warehouse having count(*) between 200 and 3000 "
            "order by count(*) desc limit 1",
            as_dict=1,
        )
        if not item:
            return []
        entries = frappe.get_all(
            "Stock Ledger Entry",
            fields=["posting_date", "posting_time", "voucher_no"],
            filters={"item_code": item[0].item_code, "warehouse": item[0].warehouse, "is_cancelled": 0},
            order_by="posting_date, posting_time, creation",
        )
        last = len(entries) - 1
        return [
            dict(item[0], posting_date=entries[i].posting_date, posting_time=str(entries[i].posting_time),
                 voucher_no=entries[i].voucher_no)
            for i in (0, last // 4, last // 2, 3 * last // 4, last)
        ]
