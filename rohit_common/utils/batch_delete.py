# Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
"""
Batched writes for clean-up jobs. Each batch is its own transaction, and a deadlocked batch
is run again.
"""

import time

import frappe
from frappe.utils import cint

DEADLOCK_RETRIES = 3


def delete_by_name(doctype, conditions, values, batch_size):
	"""
	Deletes the rows of `doctype` that match `conditions`, a list of fixed SQL with %(x)s
	parameters. A DELETE with a filter on an unindexed column locks every row it scans, so the
	names come from a plain SELECT and the DELETE uses the primary key. Returns the rows deleted.
	"""
	select = "SELECT name FROM `tab{doctype}` WHERE {conditions} LIMIT {limit}".format(
		doctype=doctype, conditions=" AND ".join(conditions), limit=cint(batch_size)
	)
	delete = f"DELETE FROM `tab{doctype}` WHERE name IN %(names)s"

	def batch():
		names = tuple(row[0] for row in frappe.db.sql(select, values))
		deleted = commit_batch(delete, {"names": names}) if names else 0
		return len(names), deleted

	total = 0
	while True:
		found, deleted = run_with_deadlock_retry(batch)
		total += deleted
		if found < batch_size:
			return total


def commit_batch(query, values):
	"""Runs one DELETE or UPDATE and commits it. Returns the rows touched."""
	frappe.db.sql(query, values)
	count = cint(frappe.db._cursor.rowcount)
	# Each batch is its own transaction, to keep the row locks short.
	# nosemgrep
	frappe.db.commit()
	return count


def run_with_deadlock_retry(batch):
	for attempt in range(1, DEADLOCK_RETRIES + 1):
		try:
			return batch()
		except frappe.QueryDeadlockError:
			frappe.db.rollback()
			time.sleep(attempt)
	return batch()
