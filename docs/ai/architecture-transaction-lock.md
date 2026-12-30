[Docs index](../index.md) <!-- docs-index -->

# Architecture: transaction view-lock

**Transaction view-lock is a security/access-control feature**, not just a validation: `rohit_common/validations/transaction_lock.py`, wired via `has_permission`/`permission_query_conditions` in `hooks.py`, originally for 12 transactional doctypes (Sales/Purchase Invoice, POS Invoice, Journal Entry, Payment Entry, GL Entry, Delivery Note, Purchase Receipt, Stock Entry, Quotation, Sales/Purchase Order), now also Stock Reconciliation — check `LOCKED_DOCTYPE_DATE_FIELDS` in `transaction_lock.py` for the current, authoritative list rather than assuming it matches this doc.

Once a document is older than its configured retention window (`Rohit Settings.locked_doctypes`, reusing the `Global Search DocType` child table), ordinary users can no longer view/list/print it — only a configured bypass role (and Administrator/System Manager, always exempt) can, and bypass reads are logged to `Transaction Lock Access Log`. This is read-restriction only; ERPNext's own `Accounts Settings.acc_frozen_upto` freeze still owns edit/cancel-locking, unchanged.

`Locked Doctypes > Doctype Conditions` is an exception condition in `doc.<field>` style (#38). `validations/lock_condition.py` parses it with `ast` into one tree: `to_sql` builds the list-view SQL and `holds` checks one document, so both give the same answer. Never `eval` it. `parse_conditions` in `transaction_lock.py` is the old text grammar, kept only for the patches `convert_lock_conditions` and `move_file_settings_to_rules`.

See `docs/designs/transaction-view-lock.md` for the full design rationale, including two known/accepted gaps: General Ledger and Trial Balance (raw-SQL reports) don't respect the lock, and DocShare grants on a document must be actively revoked (daily scheduled task) since Frappe's permission engine ORs them over `has_permission`.

Time fields: a condition on a Time field, e.g. `doc.posting_time != "23:59:59"`, works with `==` and `!=`. `_compare` turns the loaded `timedelta` into text first. Do not use `>` or `<` on times: `str(timedelta)` has no leading zero below 10:00.

Stock Reconciliation: lock only the reconciliations at 23:59:59 by adding a Locked Doctypes row with `days_to_keep = 1` and the exemption `doc.posting_time != "23:59:59"`. The Stock Ledger Normal report (`get_voucher_type_lock_condition`) applies the exemption as SQL when all its fields are Stock Ledger Entry columns. When one is not, the voucher stays hidden.
