# rohit_common

This file gives guidance to every coding agent that works in this repository.
Shared rules: adityaduggal/ai-coding `rules/frappe-rules.md` (read its v13 notes) and `rules/env-check.md`.

## The user does these, never the agent

- Never run `bench migrate` or `run-tests`. The user runs them.
- Never commit, push or close an issue without the user's go-ahead. The user runs the tests first.
- Bare issue numbers (for example "#250") are rigpl-erpnext issues. rohit-common issues are written `rohit-common#30`.

## What this is

`rohit_common` is a custom Frappe/ERPNext app developed by Rohit Industries Group. **Requires Frappe & ERPNext v13** (branch `version-13`) — it is not a standalone project, it's installed as an app inside a Frappe bench and only runs in that context. Bench-root paths in this doc (e.g. `bench --site <sitename> ...`) are relative to wherever the bench lives on the machine you're running on — don't assume a fixed absolute path.

It acts as a central extension/validation/integration layer for ERPNext: Indian GST compliance (E-Invoicing and E-Way Bills via ASP/GSP APIs), custom document validations, transaction-level view security, and background housekeeping tasks. See README.md for the full directory/module breakdown — don't duplicate it here.

**Migration context**: `v14_migration_notes.md` documents that in Frappe/ERPNext v14, Indian GST/localisation features move to the standalone `india-compliance` app, and several other domains (HR, payments, chat, education, etc.) are decoupled into separate apps. Keep this in mind if asked about upgrade work — the `india_gst_api/` module here is the v13-era equivalent of what `india-compliance` will own post-upgrade. This app's ASP/GSP vendor is WhiteBooks.in for every GST API (Charteredinfo/TaxPro was removed 2026-10-27) — see `docs/claude/architecture-gst-integration.md`.

## Where to look

Detailed guidance lives in `docs/claude/`, split by topic to keep this file short — read the relevant one when the task touches that area:

- `docs/claude/dev-guide.md` — skills/domain knowledge needed, and all `bench` commands (tests, migrate, console).
- `docs/claude/architecture-hooks.md` — how `hooks.py` wires the app together (`doc_events`, `scheduler_events`, permission overrides, `before_migrate`), and the `Rohit Settings` DocType that drives runtime config.
- `docs/claude/architecture-stock-ledger-index.md` — the `rc_posting_dt` column and SQL rewrite that make backdated stock submits fast (remove on the v14 upgrade).
- `docs/claude/architecture-transaction-lock.md` — the transaction view-lock feature (read-restriction on aged transactional docs), locked doctypes, bypass role, known gaps.
- `docs/claude/architecture-gst-integration.md` — the `india_gst_api/` GST/ASP client layer, the WhiteBooks.in client and what each API family does, the async/background job pattern, and where custom DocTypes/validations live.

## Tests

Each `run-tests` command for the user has `--skip-before-tests --skip-test-records`, and uses `--module`, never `--doctype`. The reasons are in `docs/claude/dev-guide.md`.

Write tests that use a real site, not stub mocks. rohit_common tests run on `dev-rb-v12`. rigpl_erpnext tests run on `dev-rigpl-v12`.

## Code

- Reports use `frappe.get_list` or permitted names. `get_all`, `frappe.qb` and SQL skip User Permissions.
- To re-run a patch, edit it and bump its suffix in `patches.txt`. Never add a `_v2` patch file.

## Python requirements

On branch `version-13`, `requirements.txt` must stay compatible with `frappe/requirements.txt` and `erpnext/requirements.txt` on their `version-13` branches, so `pip install -e apps/frappe` reports no `rohit-common` conflict.

- List only packages that Frappe and ERPNext do not already pin (today: `phonenumbers`, `zxing-cpp`).
- Never list a package Frappe or ERPNext pins (`cryptography`, `pycryptodome`, `Pillow`, `PyQRCode`, `pypng`, ...). Frappe supplies it.
- If you must list one, the specifier must accept Frappe's pinned version. Never use a floor above Frappe's pin (e.g. `pycryptodome>=3.15` vs Frappe `~=3.10.1`).
- Before editing `requirements.txt`, compare against both files.

## GitHub

All GitHub repos, issues and PRs for this project are in `adityaduggal`, never in `erpnext-apps`. The `erpnext-apps` git remote is a read-only upstream: do not create issues or PRs there. Push to the `upstream` remote (adityaduggal/rohit-common). Always pass `-R adityaduggal/<repo>` to `gh`: `adityaduggal/rohit-common` and `adityaduggal/rigpl-erpnext`.

## Bash output

Pipe noisy commands through `head`, `tail` or `grep`. Never `cat` large files; use Read with offset/limit.
