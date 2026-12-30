[Docs index](../index.md) <!-- docs-index -->

# Stock Ledger Entry index (`rc_posting_dt`)

## Why

ERPNext v13 orders and filters the Stock Ledger Entry on `timestamp(posting_date, posting_time)`.
No index serves that expression. Each lookup of the previous entry of an item reads and sorts
the whole ledger of that item. With 175k entries of item `SP` it takes 1.4 s, and a backdated
invoice of 79 `SP` rows does it hundreds of times (Sales Invoice R2703921 timed out the
800 s submit sweep).

## What

- `patches/v13/add_sle_posting_dt.py` adds a persistent generated column `rc_posting_dt`
  (the same expression) and the index `rc_item_wh_dt (item_code, warehouse, is_cancelled,
  rc_posting_dt, creation)`. It rebuilds the table: run the migrate when nobody posts stock.
- `utils/sle_posting_dt.py` patches `Database.sql` when the app is imported. It rewrites the SQL
  text of ERPNext's stock ledger lookups to use the column. A query with another table is
  left alone. Until the column exists, nothing is rewritten.
- The whole-second forms (`time_format(posting_time, '%H:%i:%s')`) become range conditions on
  the column. `utils/test_sle_posting_dt.py` proves they return the same rows as ERPNext's text.

## Upgrade

ERPNext v14+ has its own `posting_datetime` column and index. When upgrading, remove
`utils/sle_posting_dt.py`, the `install()` call in `rohit_common/__init__.py`, the patch, and
drop the column `rc_posting_dt` with its index.
