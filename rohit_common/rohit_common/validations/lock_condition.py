# -*- coding: utf-8 -*-
# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Doctype Conditions of Rohit Settings > Locked Doctypes (#38).

A condition is a small subset of Python, written like a File Attachment Rule
condition: `doc.outstanding_amount != 0 and doc.docstatus == 1`. It allows:
  - doc.<field> compared with a constant: == != > < >= <=
  - doc.<field> in / not in a tuple of constants
  - doc.<field> is None / is not None
  - and / or, and brackets

`ast` parses the text into one tree. The same tree gives the SQL for list views
and reports (to_sql) and the check for one document (holds). The text never goes
through eval or into SQL. Constants go through frappe.db.escape.

An empty (NULL) value follows Python: `!=` and `not in` are true for it, `==`, `in`
and the ordering operators are false. to_sql adds IS NULL to match.
"""
from __future__ import unicode_literals

import ast
import datetime
from functools import lru_cache

import frappe
from frappe import _
from frappe.utils import escape_html

TITLE = "Wrong Lock Condition"

COMPARE_OPS = {
    ast.Eq: "==", ast.NotEq: "!=", ast.Gt: ">", ast.Lt: "<", ast.GtE: ">=", ast.LtE: "<=",
    ast.In: "in", ast.NotIn: "not in", ast.Is: "is None", ast.IsNot: "is not None",
}
SQL_OPS = {"==": "=", "!=": "!=", ">": ">", "<": "<", ">=": ">=", "<=": "<="}
CONSTANT_TYPES = (str, int, float)


class ConditionError(ValueError):
    """The condition is valid Python but outside the allowed subset. The message says what to change."""


def parse(code, columns=None):
    """
    Returns the condition tree: ("and"|"or", (child, ...)) or ("cmp", field, op, value).
    Raises SyntaxError or ConditionError. With `columns`, a field outside it is an error.
    """
    return _parse_node(ast.parse(code.strip(), mode="eval").body, columns)


@lru_cache(maxsize=256)
def parse_cached(code):
    """For each request path. A condition that fails is not cached, so it raises again."""
    return parse(code)


def get_tree(code):
    """The tree for a saved condition, or None if the condition is empty or no longer valid."""
    if not code or not code.strip():
        return None
    try:
        return parse_cached(code)
    except (SyntaxError, ConditionError):
        # Save-time validation stops this. None keeps the document locked, which is the safe side.
        return None


def get_fields(tree):
    """The set of fields that a condition reads."""
    if tree[0] == "cmp":
        return {tree[1]}
    return set().union(*(get_fields(child) for child in tree[1]))


def holds(tree, doc):
    """True if the condition is true for a document or a dict of its fields."""
    if tree[0] == "and":
        return all(holds(child, doc) for child in tree[1])
    if tree[0] == "or":
        return any(holds(child, doc) for child in tree[1])
    field, op, value = tree[1:]
    return _compare(doc.get(field), op, value)


def to_sql(tree, doctype):
    """
    The SQL of the condition for list views and reports. permission_query_conditions hooks
    return one string with no separate parameters, so values go through frappe.db.escape.
    """
    if tree[0] in ("and", "or"):
        joiner = " {0} ".format(tree[0].upper())
        return "({0})".format(joiner.join(to_sql(child, doctype) for child in tree[1]))
    field, op, value = tree[1:]
    column = "`tab{0}`.`{1}`".format(doctype, field)
    if op == "is None":
        return "{0} IS NULL".format(column)
    if op == "is not None":
        return "{0} IS NOT NULL".format(column)
    if op in ("in", "not in"):
        values = ", ".join(frappe.db.escape(item) for item in value)
        sql = "{0} {1} ({2})".format(column, op.upper(), values)
    else:
        sql = "{0} {1} {2}".format(column, SQL_OPS[op], frappe.db.escape(value))
    # Python says an empty value is not equal to anything. SQL says nothing, so add it.
    if op in ("!=", "not in"):
        return "({0} OR {1} IS NULL)".format(sql, column)
    return sql


def validate(code, doctype, label):
    """Stops a condition that cannot work, with the hints of a File Attachment Rule condition."""
    from rohit_common.utils.file_rules import explain_condition_error, throw_condition_error

    columns = set(frappe.get_meta(doctype).get_valid_columns())
    try:
        parse(code, columns)
    except SyntaxError as error:
        throw_condition_error(label, code, explain_condition_error(code, error, columns),
                              error, TITLE)
    except ConditionError as error:
        throw_condition_error(label, code, escape_html(str(error)), title=TITLE)


def _compare(actual, op, value):
    # SQL compares a date column with text, so a date field does too. ISO text sorts like dates.
    # A Time field loads as timedelta. str() gives 23:59:59, so == and != work; ordering of times below 10:00 does not.
    if isinstance(actual, (datetime.date, datetime.time, datetime.timedelta)) and isinstance(value, str):
        actual = str(actual)
    if op == "is None":
        return actual is None
    if op == "is not None":
        return actual is not None
    if op == "==":
        return actual == value
    if op == "!=":
        return actual != value
    if op == "in":
        return actual in value
    if op == "not in":
        return actual not in value
    if actual is None:
        return False
    try:
        return {">": actual > value, "<": actual < value,
                ">=": actual >= value, "<=": actual <= value}[op]
    except TypeError:
        return False


def _parse_node(node, columns):
    if isinstance(node, ast.BoolOp):
        kind = "and" if isinstance(node.op, ast.And) else "or"
        return (kind, tuple(_parse_node(child, columns) for child in node.values))
    if isinstance(node, ast.Compare):
        return _parse_compare(node, columns)
    raise ConditionError(_("Write a comparison such as {0}, or join comparisons with and / or.").format(
        "doc.docstatus == 1"))


def _parse_compare(node, columns):
    if len(node.ops) != 1:
        raise ConditionError(_("Compare one value at a time and join the comparisons with and."))
    field = _parse_field(node.left, columns)
    op = COMPARE_OPS[type(node.ops[0])]
    right = node.comparators[0]
    if op in ("in", "not in"):
        return ("cmp", field, op, _parse_list(right))
    value = _parse_constant(right)
    if op in ("is None", "is not None"):
        if value is not None:
            raise ConditionError(_("Use is only with None, for example {0}.").format("doc.status is None"))
        return ("cmp", field, op, None)
    if value is None:
        if op not in ("==", "!="):
            raise ConditionError(_("None can only be used with ==, != or is."))
        return ("cmp", field, "is None" if op == "==" else "is not None", None)
    return ("cmp", field, op, value)


def _parse_field(node, columns):
    is_doc_field = (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id == "doc")
    if not is_doc_field:
        shown = node.id if isinstance(node, ast.Name) else None
        if shown and columns and shown in columns:
            raise ConditionError(_("Write {0}, not {1}.").format("doc." + shown, shown))
        raise ConditionError(_("The left side must be a field written as {0}.").format("doc.<field>"))
    if columns is not None and node.attr not in columns:
        raise ConditionError(_("{0} is not a field of this DocType.").format("doc." + node.attr))
    return node.attr


def _parse_list(node):
    if not isinstance(node, (ast.Tuple, ast.List, ast.Set)) or not node.elts:
        raise ConditionError(_("Write the values as a list, for example {0}.").format('("Paid", "Unpaid")'))
    values = tuple(_parse_constant(item) for item in node.elts)
    if None in values:
        raise ConditionError(_("A list cannot contain None. Use {0} for an empty field.").format("is None"))
    return values


def _parse_constant(node):
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _parse_constant(node.operand)
        if isinstance(value, (int, float)):
            return -value if isinstance(node.op, ast.USub) else value
    elif isinstance(node, ast.Constant):
        if node.value is None:
            return None
        if isinstance(node.value, bool):
            return int(node.value)
        if isinstance(node.value, CONSTANT_TYPES):
            return node.value
    raise ConditionError(_("Compare with a fixed text, number or None, for example {0}.").format(
        'doc.status == "Paid"'))
