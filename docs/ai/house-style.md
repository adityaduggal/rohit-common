[Docs index](../index.md) <!-- docs-index -->

# House style

Facts that belong to this app. General Frappe v13 rules live in the shared `frappe-app-rules` skill.

## Lint

Run `pre-commit run --all-files` from the app directory. The toolchain is ruff (ai-coding#20).

## Avoid N+1 queries

Do not run `frappe.db.sql()`, `frappe.get_doc()` or `frappe.db.get_value()` once per row inside a loop.

1. To read a few fields from many records, fetch them before the loop. Use `frappe.get_all(doctype, filters=[["name", "in", names]], fields=[...])`. Build a `dict` keyed by name and use `.get(key)` inside the loop.
2. If a key is missing from the batched dict, call `frappe.throw(...)` and name the key. Do not skip it silently. `frappe.get_doc()` would have raised on the same missing reference.
3. If you must save, submit or cancel a document, `frappe.get_doc()` per row is correct. Hooks and validation need a real Document. Skipping hooks for speed is a separate decision for the owner of that code path.
4. Reuse data you already fetched. `check_correct_folders()` in `rohit_common/rohit_common/scheduled_tasks/delete_unneeded_files.py` reads the parent folder's archive flag from the folder list it already holds, with zero extra queries.
5. Pass SQL values as parameters: `frappe.db.sql(query, {"key": value})`. Never build them in with `%` or f-strings. Interpolate a table or column name only when it comes from a fixed, hardcoded source.

## Query-count regression guard

`rohit_common/utils/query_guard.py` provides `assert_max_queries`. It fails a test when more SQL statements run than the ceiling.

```python
from rohit_common.utils.query_guard import assert_max_queries

def test_something_stays_batched(self):
    with assert_max_queries(10, test_case=self):
        my_batch_processing_function()
```

Wrap the test of every new batch function in it. Set the ceiling from the number of distinct queries the function should issue, not from the number of rows.

## Test base class

This app predates `frappe.tests.utils.FrappeTestCase` (v14+). Tests use plain `unittest.TestCase`. `bench run-tests` still sets up the site and database. Call `frappe.db.rollback()` in `setUp` and `tearDown` to isolate test data. See `test_delete_unneeded_files.py` and `test_rohit_common_utils.py`.
