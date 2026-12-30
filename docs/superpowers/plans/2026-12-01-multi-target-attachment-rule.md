# Many targets in one File Attachment Rule: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans.

**Goal:** One File Attachment Rule applies to many DocTypes or many folders (#43).

**Spec:** docs/superpowers/specs/2026-12-01-multi-target-attachment-rule-design.md

## Global Constraints

- Frappe and ERPNext v13. Tabs in the files that use tabs.
- Do not run `bench migrate` or `run-tests`. Do not commit without the user's go-ahead.
- `get_matching_rule` and `get_folder_rule` keep their signatures.

## Interfaces (`utils/file_rules.py`)

- `TARGET_TABLES = {"DocType": (child DocType, "document_types", "document_type"), "Folder": (child DocType, "folders", "folder")}`
- `get_target_kind(rule) -> "DocType" | "Folder"`
- `get_targets(rule) -> list` of names from the rows of the rule, without duplicates.
- `find_rules_with_targets(kind, targets) -> set` of rule names.
- `get_rule_advice(rule, doctype)`

## Review Focus

- A rule with no target rows (before the patch): it lists no files and matches nothing.
- The same document name on two DocTypes in one dry run: each file uses its own document.
- A change of only the target list: approvals are removed.
- Two privacy rows against a rule with several shared targets: one message, with the targets.
- Parent and child folder in one rule: rejected only with Include Subfolders.

## Tasks

- [ ] 1. Child DocTypes, rule fields, controller validation, JS. Tests: `test_file_attachment_rule.py`.
- [ ] 2. `file_rules.py`, `file_checks.py`, `file_privacy.py`. Tests: `test_file_privacy.py`.
- [ ] 3. `rule_deletion.py`. Tests: `test_rule_deletion.py`.
- [ ] 4. Patches: new `move_rule_targets`, update the two old rule patches. Tests: patch tests.
- [ ] 5. User guide, `rigpl_erpnext` test.
