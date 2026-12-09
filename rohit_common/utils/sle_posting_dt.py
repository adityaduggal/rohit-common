# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Makes ERPNext v13 stock ledger lookups use an index.

ERPNext v13 orders and filters Stock Ledger Entry on timestamp(posting_date, posting_time).
No index can serve that expression, so each lookup of the previous entry reads and sorts the
whole ledger of the item (1.4 s for 175k rows of one item). A backdated invoice with many
rows of one item does it hundreds of times.

The fix: a persistent generated column rc_posting_dt (the same expression) with an index,
and a rewrite of the SQL text of ERPNext's queries to use it. The values are the same, so
the results are the same. ERPNext v14+ has its own posting_datetime column: drop this module
and the column when upgrading.
"""
import functools
import re
import time

import frappe

TABLE = "tabStock Ledger Entry"
COLUMN = "rc_posting_dt"
INDEX = "rc_item_wh_dt"
# Re-check for a missing column at most this often, so a worker sees a new column without restart
RECHECK_SECONDS = 300

PARAM = r"%\(\w+\)s"
# timestamp(posting_date, posting_time), also as the query builder writes it, with backticks
PLAIN = re.compile(r"timestamp\(\s*`?posting_date`?\s*,\s*`?posting_time`?\s*\)", re.I)
# Bin.update_qty reads the whole ledger of the item sorted and uses only the first row
FIRST_QTY = re.compile(
    r"^(\s*select\s+`qty_after_transaction`\s+from\s+`tabStock Ledger Entry`\s+where\b.*?"
    r"\border\s+by\s+timestamp\(`posting_date`\s*,\s*`posting_time`\)\s+desc\s*,\s*`creation`\s+desc)\s*$",
    re.I | re.S,
)
# ERPNext forces item_warehouse, which cannot serve a range on the time
FORCED_INDEX = re.compile(r"force\s+index\s*\(\s*item_warehouse\s*\)", re.I)
# timestamp(posting_date, time_format(posting_time, F)) <op> timestamp(D, time_format(T, F))
SECONDS = re.compile(
    r"timestamp\(\s*posting_date\s*,\s*time_format\(\s*posting_time\s*,\s*" + PARAM + r"\s*\)\s*\)"
    r"\s*(?P<op><=|>=|<|>|=)\s*"
    r"(?P<right>timestamp\(\s*" + PARAM + r"\s*,\s*time_format\(\s*" + PARAM + r"\s*,\s*" + PARAM + r"\s*\)\s*\))",
    re.I,
)
# (posting_date < D or (posting_date = D and time_format(posting_time, F) <op> time_format(T, F)))
DATE_OR_TIME = re.compile(
    r"\(\s*posting_date\s*<\s*(?P<date>" + PARAM + r")\s+or\s*\(\s*posting_date\s*=\s*(?P=date)\s+and\s+"
    r"time_format\(\s*posting_time\s*,\s*(?P<fmt>" + PARAM + r")\s*\)\s*(?P<op><=|<)\s*"
    r"time_format\(\s*(?P<time>" + PARAM + r")\s*,\s*(?P=fmt)\s*\)\s*\)\s*\)",
    re.I,
)
TABLE_NAME = re.compile(r"`(tab[^`]+)`")
# The time part is cut to whole seconds on the ERPNext side, so a row is "equal" within its second
SECOND = "interval 1 second"
SECONDS_TEMPLATE = {
    "=": "(%(c)s >= %(y)s and %(c)s < %(y)s + " + SECOND + ")",
    ">": "%(c)s >= %(y)s + " + SECOND,
    ">=": "%(c)s >= %(y)s",
    "<": "%(c)s < %(y)s",
    "<=": "%(c)s < %(y)s + " + SECOND,
}

state = {}  # site -> (column exists, time of check)


def rewrite(query):
    """
    Returns the query using rc_posting_dt, or the same query when it is not a lookup of the
    stock ledger alone. A query with another table is left alone: its posting_date may be
    from that table.
    """
    if TABLE not in query or "timestamp(" not in query.lower() or COLUMN in query:
        return query
    if set(TABLE_NAME.findall(query)) != {TABLE}:
        return query
    query = FIRST_QTY.sub(r"\1 limit 1", query)
    query = DATE_OR_TIME.sub(_date_or_time, query)
    query = SECONDS.sub(_seconds, query)
    query = PLAIN.sub(COLUMN, query)
    if COLUMN in query:
        query = FORCED_INDEX.sub(f"force index ({INDEX})", query)
    return query


def ensure_column():
    """Adds the column and its index, with one rebuild of the table. Safe to run again."""
    parts = []
    if not frappe.db.has_column("Stock Ledger Entry", COLUMN):
        parts.append(f"add column {COLUMN} datetime(6) as (timestamp(posting_date, posting_time)) persistent")
    if not frappe.db.has_index(TABLE, INDEX):
        parts.append(f"add index {INDEX} (item_code, warehouse, is_cancelled, {COLUMN}, creation)")
    if parts:
        frappe.db.sql_ddl(f"alter table `{TABLE}` {', '.join(parts)}")
    state.clear()


def install():
    """Patches Database.sql once per process. Called when the app is imported."""
    from frappe.database.database import Database

    if getattr(Database.sql, "rc_wrapped", False):
        return
    Database.sql = _wrap(Database.sql)


def _wrap(original):
    @functools.wraps(original)
    def sql(self, query, *args, **kwargs):
        if isinstance(query, str):
            new_query = rewrite(query)
            if new_query != query and _column_exists(self, original):
                query = new_query
        return original(self, query, *args, **kwargs)

    sql.rc_wrapped = True
    return sql


def _column_exists(db, original):
    """Cached per site. A yes is kept for the process, a no is checked again later."""
    site = getattr(frappe.local, "site", None)
    exists, checked = state.get(site, (False, 0))
    if exists or time.time() - checked < RECHECK_SECONDS:
        return exists
    rows = original(
        db,
        "select 1 from information_schema.columns where table_schema = database() "
        "and table_name = %s and column_name = %s",
        (TABLE, COLUMN),
    )
    state[site] = (bool(rows), time.time())
    return bool(rows)


def _seconds(match):
    return _seconds_condition(match.group("op"), match.group("right"))


def _date_or_time(match):
    right = f"timestamp({match.group('date')}, time_format({match.group('time')}, {match.group('fmt')}))"
    return _seconds_condition(match.group("op"), right)


def _seconds_condition(op, right):
    return SECONDS_TEMPLATE[op] % {"c": COLUMN, "y": right}
