# Design (#43): many DocTypes or folders in one File Attachment Rule

## Context

A rule has one `document_type` or one `folder`. Similar DocTypes need the same rule, so users make copies and keep them equal by hand. One rule must cover many DocTypes, or many folders.

## Goals and non-goals

- Goal: one rule, one set of settings, many targets.
- Not in scope: per-target settings, a rule that mixes DocTypes and folders, automatic merge of existing rules.

## Approaches

- **A (chosen): multi-select tables replace the single fields.** One source of truth. Needs a patch and changes in all readers.
- B: keep the single fields and add "Also Apply To". No patch, but every reader must combine two places.
- C: "Copy to DocTypes" button. Little code, but the copies drift apart.

## Design

**Fields** (`file_attachment_rule.json`)

- `document_types`: Table MultiSelect of a new child DocType `File Attachment Rule DocType`.
  Change from the first design: `Global Search DocType` is not used, because core
  `get_doctypes_for_global_search` reads all its rows, from every parent.
- `folders`: Table MultiSelect of a new child DocType `File Attachment Rule Folder` (Link to File).
- `applies_to`: read-only text summary that the form does not show, set before naming and on validate.
  It keeps the list column, search and Document Naming Rule conditions.
- Remove `document_type` and `folder`. `include_subfolders` applies to all folders.

**Validation** (`file_attachment_rule.py`)

- At least one target. Remove duplicate rows. The current checks (child table, File, is a folder) run for each target.
- Each field in `condition`, `deletion_condition` and name patterns must exist on every target. The sample evaluation runs for each target.
- With Include Subfolders, reject a folder inside another listed folder.
- Two rules with the same Title must not share a target.

**Matching** (`utils/file_rules.py`)

- `_load_rule_map` and `_add_privacy_rows` add one entry for each target. `get_matching_rule` and `get_folder_rule` keep their signatures, so `rigpl_erpnext` code does not change.
- `_has_rule_table` also checks the child tables, for hooks that run during migrate.
- `get_rule_advice` receives the DocType of the document.

**Privacy** (`utils/file_privacy.py`)

- Collect the rows of all targets, and remove duplicates by (rule, row). `_folders_overlap` compares each folder pair. A conflict message names the targets.

**Deletion** (`utils/rule_deletion.py`)

- `get_old_files`: `attached_to_doctype in [...]`. For folders, use `or_filters` with one `like` for each folder.
- `_get_subject`, `_is_rejected_by`: use `file.attached_to_doctype`.
- The `parents` cache key becomes `(doctype, name)`, also in `_apply_if_still_due`. A name-only key can load the wrong document.
- A change of the target list resets approvals. `reset_approvals` includes each rule that shares an old or new target.
- The 20,000 file limit and the time limit stay per rule. A large group needs more dry runs.

### Migration

- New patch: reload the DocTypes, copy the old column values into the child tables and `applies_to`. A second run changes nothing.
- Update `patches/v13/move_file_settings_to_rules.py` to write the new tables.
- The patch warns about each Document Naming Rule on File Attachment Rule that uses `document_type`.

### Other

- `file_attachment_rule.js` queries, `docs/user/file-attachments.md` (including the Document Naming Rule example), `README.md` if affected.
- Tests: `test_file_attachment_rule.py`, `utils/test_file_privacy.py`, `utils/test_rule_deletion.py`, the patch test, and `rigpl_erpnext` `test_important_documents.py`.
- New tests: two targets match; a missing field is rejected; the same document name on two DocTypes in a dry run; privacy conflict across targets; patch run twice.

## Verification

You run `bench migrate` and the tests: `run-tests --skip-before-tests --skip-test-records --module ...` on `dev-rb-v12` (rigpl_erpnext tests on `dev-rigpl-v12`). Then check by hand: one rule with two DocTypes accepts and rejects uploads on both, and its dry run lists files of both.
