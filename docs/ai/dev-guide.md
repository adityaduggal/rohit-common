[Docs index](../index.md) <!-- docs-index -->

# Dev guide

## Skills needed to work in this repo

- **Frappe framework fluency**: doc_events/hooks lifecycle, DocType metadata vs. controller code, `permission_query_conditions`/`has_permission`, background jobs via `frappe.enqueue`, patches vs. migrations.
- **ERPNext accounting/transaction domain**: GL Entry semantics, invoice/journal/payment entry submit-cancel lifecycle, period-close and freeze conventions — most validations and the transaction view-lock feature sit on top of this.
- **Indian GST compliance domain**: e-Invoicing (IRN/QR code via ASP/GSP), e-Way Bill lifecycle, GSTIN verification — needed for anything touching `india_gst_api/`.
- **MySQL/MariaDB**: several hot paths (reports, cleanup jobs, the transaction lock's `doctype_conditions` conditions) work directly in SQL, not just the ORM.
- See `docs/ai/house-style.md` for this repo's house style (batched-query pattern for N+1s, query-count test guard, lint invocation).

## Commands

All commands run from the bench root, not from this app directory, using `bench`:

- Run this app's tests: `bench --site <sitename> run-tests --skip-before-tests --skip-test-records --app rohit_common`
- Run a single test file: `bench --site <sitename> run-tests --skip-before-tests --skip-test-records --module rohit_common.rohit_common.doctype.eway_bill.test_eway_bill`
- Always use `--skip-before-tests` and `--skip-test-records`. Do not use `--doctype`; use `--module`. See the two "Why" sections below.
- Apply migrations (schema + `before_migrate` patches): `bench --site <sitename> migrate`
- Open a bench Python console: `bench --site <sitename> console`
- Site-local Python environment: `<bench-root>/env/bin/python`
- Install or update this app's Python packages (`requirements.txt`, read by `setup.py`): `bench setup requirements --python`. A plain `bench migrate` does **not** install packages. Run this first after a pull that changes `requirements.txt` — e.g. the `backfill_signed_qr_code` patch fails migrate with these steps if `zxing-cpp` is missing. Keep `requirements.txt` compatible with Frappe/ERPNext `version-13` pins — see "Python requirements" in `CLAUDE.md`.

There is no separate lint/build/frontend toolchain in this app — JS assets in `public/js/` are plain Desk form scripts loaded via `doctype_js` in `hooks.py`, not bundled.

## Why `--skip-test-records`

Without the flag, `--doctype` and `--app` make the Frappe test records of every linked DocType on the real site, and commit them. A test rollback does not remove them. The tests of this app make their own data.

The run also fails. `sites/<site>/.test_log` lists the DocTypes whose test records exist, so Frappe does not make them again, also when the records are gone. Errors seen:

- `LinkValidationError: Could not find Row #1: Role: _Test Role`
- `MandatoryError` for `mobile_no` of `test@example.com`

Do not delete `.test_log` to repair this. Add the flag.

## Why `--skip-before-tests`

Without the flag, ERPNext runs `erpnext.setup.utils.before_tests` and commits the result. A test rollback does not undo it. The hook does these things:

- Deletes all rows of Item Price, Leave Allocation, Leave Application and Salary Slip.
- Sets `auto_insert_price_list_rate_if_missing` in Stock Settings to 0.
- Enables all domains and gives Administrator all roles.
- Saves root values as the customer group and territory in Selling Settings. This fails if a mandatory setting is empty (`MandatoryError ... sales_update_frequency`).

### History

- 2026-11-26: `run-tests` commands without the flag ran on `dev-rigpl-v12`. Item Price was empty after the run. The same four tables were also empty on `dev-rb-v12`. We restored all four tables on `dev-rigpl-v12` from a production SQL dump of 2026-11-03: Item Price (91434 rows), Leave Allocation (6), Leave Application (4852) and Salary Slip (18241). We did not restore the settings and roles that the hook changed. We did not restore `dev-rb-v12`.

### Restore a table from a SQL dump

1. Make sure that the table is empty.
2. Get the `CREATE TABLE` and `INSERT INTO` lines of the table from the dump.
3. Compare the dump columns with the live columns.
4. Do not run the `DROP TABLE` line. It replaces the live schema with the dump schema.
5. Add the dump column names to each `INSERT INTO` line. A new live column then gets its default value.
6. Run the `INSERT INTO` lines in one transaction.
7. If a new column needs a value, fill it in the same transaction. Use the ERPNext patch of that column as the source.
8. Compare the row count with the dump.

`bench mariadb` uses safe update mode. An `UPDATE` needs a key in `WHERE` or a `LIMIT`.

On 2026-11-26 the live tables had these differences from the dump:

| Table | Difference | Action |
| --- | --- | --- |
| Item Price | New column `batch_no`, wider decimals | None |
| Leave Application | Wider decimals | None |
| Leave Allocation | New columns `company`, `leave_policy_assignment`, wider decimals | Set `company` from the Employee (`set_company_in_leave_ledger_entry`) |
| Salary Slip | New currency, base amount and year to date columns, wider columns | Set `currency`, `exchange_rate` and the base amounts (`updates_for_multi_currency_payroll`). The year to date, month to date and days columns stay 0 |

## User guides

`rohit_common/docs/user/*.md` are the guides for users. A `Help` button shows them in a desk dialog (`utils/guide_utils.py`, `public/js/file_attachment_guide.js`).

- Write for the user of the form. Name the labels on the screen, not field names or code.
- Each `##` heading is a collapsed section. Use only letters, digits and spaces in a heading, so the link anchor is the same on GitHub and in the dialog.
- Settings depend on each other. Link the guides: `[text](navbar.md#desk-navbar-colors)` for another guide, `[text](#brand)` for the same guide. Link only to a `##` section.
- A new guide needs its file name in `GUIDES` and a `Help` button: `rohit_common.add_guide_button(frm, "<name>")`.
- When you change a field of a settings form, change its guide. `TestUserGuides` checks the links and the `Rohit Settings` labels.
