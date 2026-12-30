# Design: reject private attachments (File Attachment Rule)

## Context

Blog Post files are for public viewing, so private attachments are wrong there. A rule
**Condition** cannot express this: in a DocType rule `doc` is the document, not the File, and a
condition only selects a rule. No setting rejects private files today. The existing private files
must be listed by the dry run, then deleted or made public, only after approval.

Goals: reject private files per extension; clean existing ones in the current dry run.
Non-goals: new form sections or scripts; rewriting file links inside post content.
Anti-goal: any deletion or publication without approval.

## Approaches

1. **Spec row Privacy (chosen).** Per extension, for example reject private jpg, allow private pdf.
2. Rule checkbox. Simpler, but all-or-nothing, and must be copied to related rules.
3. Spec row limited to its own rule. Rejected: another rule would still accept the private file.

## Behaviour

### Spec row

- `private_only` (Check) becomes `privacy` (Select: `Any`, `Private Only`, `Public Only`).
- A `Public Only` row needs Allowed Extensions: a list, or `*` for all. `*` works on any row.
- A `Public Only` row needs Allow Public Files and at least one role on its rule (my call).

### Scope and priority

- DocType: a Public Only / Private Only setting from an enabled rule applies by extension to all
  documents of the DocType, also when no rule matches or the form is new. Condition and
  Valid From of the setting rule are ignored here (my call).
- It takes effect only for extensions that some rule marks `Public Only`. Without one,
  `Private Only` works per row as today (my call).
- Conflict: the highest priority wins. Equal priority, or both settings in one rule: save blocked.
- Folders: a Public Only row reaches sub-folders only with Include Subfolders, and then all of
  them reject. A sub-folder rule with `Any` does not change that. A sub-folder rule with
  `Private Only` is a conflict, and **priority wins** (not folder depth).
- Public rights: only the rule that matches the document (or folder file) decides who can attach
  a public file: its Allow Public Files and its roles. Roles of any other rule never count, also
  when that rule's `Public Only` row wins. Where the matching rule gives no public right, or no
  rule matches, a user cannot attach that type at all.
- This is explained in its own guide section with a **red heading**, in a note on the rule form,
  and in the save confirmation.
- Make Public skips a file if the rule that matches its document does not allow public files.
- Save shows a JavaScript confirmation that names the overridden rules and rows. Other rules are
  **not edited** (replaces the earlier idea of unticking Private Only).

### Conflict: one rule rejects private, another accepts only private

The higher priority wins, in both directions:

| Higher priority row | Private file | Public file |
| --- | --- | --- |
| `Public Only` | Rejected | Accepted only for the public roles of the matching rule |
| `Private Only` | Accepted | Rejected on all documents in scope |

Every message is explicit. It names the extension, the winning rule and the overridden rule
(links), both priorities, the result, and how to change it (edit a priority or a row):

- **Save:** the confirmation dialog lists each conflict before the rule is saved. It also shows
  when the saved rule is the losing one.
- **Equal priority:** save is blocked, and the message names both rules.
- **Upload, submit, move, privacy change:** the rejection says which rule won and why, with a
  link to the guide section.
- **Dry run:** a `Private Only` winner means no `Private rejected` rows for that extension, and
  the form says so.

### Where private files are rejected

Upload (never silently converted), submit, folder move, and a change from public to private.

### Existing files: current dry run and approval

- Dry Run is available if Delete After Days > 0 **or** the rule has a Public Only row.
  Delete After Days stays 0 or at least 30.
- CSV gets `Reason` and `Action` columns.
  - `Age`: as today (days > 0, files matched by this rule). Action prefilled `Delete`.
  - `Private rejected`: private files of a rejected extension in the whole scope of the winning
    rule. Days 0 = any age, else that age or older. Action blank.
  - A file in both is listed once, as `Private rejected`.
- Deletion Condition limits both, and is allowed with days 0 on a Public Only rule.
- User fills Action (`Delete`, `Make Public`; blank = keep) and attaches the Edited List. Only
  Action edits and row removal are accepted. `Make Public` only on `Private rejected` rows.
- Approval shows the delete count, publish count and space. No filled Action: refused.
- The 3:00 job rechecks each file and does the approved action. Any Privacy change removes
  approvals.
- Make Public skips and logs: archive file, disk file shared with another File, name already in
  public files, missing disk file. It updates the document's Attach field if the file came from
  one. Links inside content keep the old URL and break (stated in the confirmation and guide).

## Files (under `rohit_common/`)

- `rohit_common/doctype/file_attachment_rule_spec/*.json`: `privacy` field.
- `rohit_common/doctype/file_attachment_rule/file_attachment_rule.{py,js,json}`: validation,
  conflict warning, dry run button and section visibility.
- `utils/file_rules.py`: one cached lookup "winning privacy for (scope, extension)".
- `utils/file_checks.py`: `*` support; enforce in `check_upload`, `check_attachments`
  (reuse `get_extensions`, longest suffix match).
- `core/file.py`: `check_public_allowed`, `get_public_allowed`, `is_public_doctype`,
  `check_moved_file`, `validate`; Make Public mirrors `move_stored_file_to_private`, reuses
  `check_other_files_with_same_file`.
- `utils/rule_deletion.py`: `get_old_files`, `is_due`, CSV columns, summary, approval,
  `delete_listed_files`, `MATCHING_FIELDS`. Deletion keeps using `delete_file_dt`.
- One new patch + `patches.txt`: `private_only = 1` becomes `Private Only`.
- `docs/user/file-attachments.md`: new section "Public Only: reject private files" (priority,
  folders, `*`, Blog Post example, Action column), plus updates to Specs, Public files, Dry run
  and Errors.
- Same guide: a separate long section "Public Only against Private Only". It covers why the
  conflict happens, the priority order, both directions, equal priority, DocType and folder
  examples with several rules, rules with conditions, who can still attach, effect on existing
  files and the dry run, each message with its meaning and fix, and how to check which rule wins.
  Save and rejection messages link to it.
- Tests: `test_file_attachment_rule.py`, `utils/test_rule_deletion.py`.

## Blog Post after delivery

1. Rule on Blog Post: row `*`, `Public Only`; Allow Public Files; roles; Delete After Days 0.
2. Dry Run Deletion, set Action per row, attach Edited List, save, Approve.

## Verification

Tests for: private rejected, priority in both directions, conflict message text, equal-priority
block, folder inheritance, `*`, dry run
at 0 and 30 days, each Action, skip cases, no change without approval, patch.
You run `bench migrate` and `run-tests --skip-before-tests` on `dev-rb-v12`; I run neither.

## After approval

Save this as `docs/superpowers/specs/2026-11-27-reject-private-files-design.md` in a worktree,
then write the implementation plan (superpowers:writing-plans). Repo is `adityaduggal/rohit-common`.
