# Reject Private Files Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A File Attachment Rule can reject private files per extension, and its dry run can delete or publish the existing ones.

**Architecture:** The spec row gets a `privacy` Select. A new module resolves, from a cached map of all enabled rules, which row wins for a file name in a DocType or folder. Upload checks and the existing dry run, approval and nightly job use that answer.

**Tech Stack:** Frappe / ERPNext v13, Python 3.8, MariaDB, desk JavaScript.

**Spec:** `docs/superpowers/specs/2026-11-27-reject-private-files-design.md`

Paths below are relative to `rohit_common/`. `RULE_DIR` is `rohit_common/doctype/file_attachment_rule/`.

## Global Constraints

- Frappe & ERPNext v13, branch from `version-13`. No new Python requirement. Tabs in files that use tabs, 4 spaces in `core/file.py`.
- Never run `bench migrate` or `bench run-tests`. The user runs them: site `dev-rb-v12`, always `--skip-before-tests`. "Run test" steps mean: give the user the command and wait.
- Never commit or push without the user's go. "Commit" steps mean: propose the message and wait.
- Tests use the real site. They must match only their own documents and folders, because deletion and publication move real disk files.
- `privacy` values, exact: `Any`, `Private Only`, `Public Only`. CSV values, exact: Reason `Age`, `Private rejected`; Action `Delete`, `Make Public`, blank.
- Delete After Days stays `0` or at least `30`.
- No file is deleted or published without an approval.
- No new form section and no new script.
- User messages are in Simplified Technical English and escape all user values.

## Review Focus

1. A system-generated private file (PDF, thumbnail, dry run CSV) on a rejecting DocType: rejected like any other, but a rule on `File Attachment Rule` stays impossible. Test in Task 4.
2. Extension case and compound names (`PHOTO.JPG`, `a.tar.gz` against `gz` and `tar.gz`): matched without case. Test in Task 2.
3. Two File records share one disk file, and the list says `Make Public`: skipped, both stay private and on disk. Test in Task 6.
4. A list approved before this upgrade (no Action column): the approval is removed, nothing is deleted. Test in Task 1.
5. A spreadsheet saves Action as `delete` or ` make public `: accepted. Any other text: refused. Test in Task 5.

---

### Task 1: `privacy` field and patch

**Files:**

- Modify: `rohit_common/doctype/file_attachment_rule_spec/file_attachment_rule_spec.json`
- Create: `patches/v13/migrate_spec_privacy.py`
- Modify: `patches.txt`, `utils/file_checks.py:42,73`
- Test: `RULE_DIR/test_file_attachment_rule.py`

**Interfaces:**

- Produces: spec row field `privacy` (Select, default `Any`, label `Privacy`, replaces `private_only`); `migrate_spec_privacy.execute() -> None`.

- [ ] **Step 1: Write the failing tests.** Change `test_private_only_rejects_public_upload` to `specs=[{"privacy": "Private Only"}]`. Add:

```python
 def test_patch_converts_private_only_and_removes_approvals(self):
  rule = self._rule(specs=[{}])
  frappe.db.sql("""UPDATE `tabFile Attachment Rule Spec` SET private_only = 1, privacy = NULL
   WHERE parent = %s""", rule.name)
  frappe.db.set_value("File Attachment Rule", rule.name, "dry_run_status", "Approved")
  with patch.object(frappe, "reload_doc"):
   migrate_spec_privacy.execute()
  self.assertEqual(frappe.db.get_value(
   "File Attachment Rule Spec", {"parent": rule.name}, "privacy"), "Private Only")
  self.assertFalse(frappe.db.get_value("File Attachment Rule", rule.name, "dry_run_status"))
```

On a fresh site the old column does not exist: skip this test with `self.skipTest` if `not frappe.db.has_column("File Attachment Rule Spec", "private_only")`.

- [ ] **Step 2: Change the JSON and write the patch.** Follow `move_file_settings_to_rules.py`: `reload_doc` both DocTypes first. Update `private_only = 1` rows to `Private Only` only if the column exists; set empty `privacy` to `Any`. Clear every `STATE_FIELDS` value of all rules (use `rule_deletion._empty_state()`), then `clear_rule_cache()`.
- [ ] **Step 3: Add `rohit_common.patches.v13.migrate_spec_privacy` to the end of `patches.txt`.** Replace both `spec.private_only` reads with `spec.privacy == "Private Only"`.
- [ ] **Step 4: User runs `bench --site dev-rb-v12 migrate`, then `bench --site dev-rb-v12 run-tests --skip-before-tests --doctype "File Attachment Rule"`.** Expected: PASS.
- [ ] **Step 5: Commit** `feat: replace Private Only with a Privacy field on rule specs`

### Task 2: Resolve the winning privacy

**Files:**

- Create: `utils/file_privacy.py`
- Modify: `utils/file_rules.py` (`_load_rule_map`, `_has_rule_table`), `utils/file_checks.py` (`_spec_accepts`)
- Test: Create `utils/test_file_privacy.py`

**Interfaces:**

- Produces:
  - `file_privacy.ANY`, `PRIVATE_ONLY`, `PUBLIC_ONLY` (str)
  - `get_scope(file_doc) -> tuple | None`: `("DocType", attached_to_doctype)`, else `("Folder", folder)`, `None` for a folder or no folder.
  - `get_winner(scope, file_name) -> frappe._dict | None` with keys `rule` (name), `idx`, `privacy`, `priority`, `extensions`, `overridden` (list of the same dicts with the other privacy).
  - `matches_extension(file_name, extensions: list) -> bool`
  - Rule map key `"Privacy"`: `{"DocType": {doctype: [row]}, "Folder": {folder: [row + include_subfolders]}}`, only rows with privacy other than `Any`.

Resolution: candidates are the rows in scope that match the file name. Empty extensions or `*` match all. Folder scope takes rows of the folder itself, and of each ancestor with `include_subfolders`. If no candidate is `Public Only`, return `None`. Else the highest priority wins, then the lowest rule name. Condition and Valid From are ignored. Priority decides, never folder depth.

- [ ] **Step 1: Write the failing tests** (class set up like `TestFileAttachmentRule`: disable other rules, rollback).

```python
 def test_star_and_case_and_compound_extensions(self):
  self.assertTrue(matches_extension("PHOTO.JPG", ["jpg"]))
  self.assertTrue(matches_extension("a.tar.gz", ["tar.gz"]))
  self.assertTrue(matches_extension("a.tar.gz", ["gz"]))
  self.assertTrue(matches_extension("noextension", ["*"]))
  self.assertTrue(matches_extension("a.pdf", []))
  self.assertFalse(matches_extension("a.pdfx", ["pdf"]))

 def test_no_public_only_row_means_no_winner(self):
  self._rule(specs=[{"privacy": "Private Only", "allowed_extensions": "pdf"}])
  self.assertIsNone(get_winner(("DocType", "ToDo"), "a.pdf"))

 def test_priority_wins_in_both_directions(self):
  public = self._rule(priority=5, condition='doc.description == "x"', **self._public("jpg"))
  private = self._rule(priority=1,
   specs=[{"privacy": "Private Only", "allowed_extensions": "jpg"}])
  winner = get_winner(("DocType", "ToDo"), "a.jpg")
  self.assertEqual((winner.rule, winner.privacy), (public.name, "Public Only"))
  self.assertEqual([row.rule for row in winner.overridden], [private.name])
  private.priority = 9
  private.save(ignore_permissions=True)
  self.assertEqual(get_winner(("DocType", "ToDo"), "a.jpg").privacy, "Private Only")

 def test_folder_inheritance_needs_include_subfolders(self):
  # parent Public Only: child folder has a winner only with include_subfolders = 1;
  # a child Private Only rule with higher priority wins
```

Write the last test body with `_folder` and `_folder_rule` helpers copied from `TestFileAttachmentRule`, and the three assertions named in its comment. `_public(extensions)` returns `{"allow_public": 1, "roles": [{"role": "System Manager"}], "specs": [{"privacy": "Public Only", "allowed_extensions": extensions}]}`.

- [ ] **Step 2: Implement.** One `get_all` on the child table in `_load_rule_map`. `_has_rule_table` also needs column `privacy` on the spec table for the privacy key only. `_spec_accepts` uses `matches_extension`; with `*` or empty, the stem is the name without its last extension.
- [ ] **Step 3: User runs `bench --site dev-rb-v12 run-tests --skip-before-tests --module rohit_common.utils.test_file_privacy`.** Expected: PASS.
- [ ] **Step 4: Commit** `feat: resolve the winning privacy of a file from all rules`

### Task 3: Rule validation, conflict messages and confirmation

**Files:**

- Modify: `RULE_DIR/file_attachment_rule.py`, `RULE_DIR/file_attachment_rule.js`
- Modify: `utils/file_privacy.py`
- Test: `utils/test_file_privacy.py`

**Interfaces:**

- Consumes: Task 2.
- Produces:
  - `file_privacy.find_conflicts(rule_doc) -> list[frappe._dict(extension, winner, loser)]` (unsaved values of `rule_doc` against other enabled rules in overlapping scope)
  - `file_privacy.describe_conflict(conflict) -> str` (safe HTML)
  - `file_privacy.has_public_only(rule_doc) -> bool`
  - whitelisted `file_attachment_rule.get_conflict_warnings(doc: str) -> list[str]` (System Manager only)
  - guide section id `public-only-against-private-only`

Conflict message, exact form: `{extension}: {winner link} (priority {n}, {privacy}) wins over {loser link} (priority {n}, {privacy}). Result: {result}. To change it, edit a priority or a row.` Result is `private files are rejected` or `public files are rejected`. Add `guide_link("public-only-against-private-only")` once per message box.

- [ ] **Step 1: Write the failing tests.**

```python
 def test_public_only_needs_extensions_public_and_role(self):
  for values in (
    self._public(""),
    dict(self._public("jpg"), allow_public=0),
    dict(self._public("jpg"), roles=[])):
   with self.assertRaises(frappe.ValidationError, msg=str(values)):
    self._rule(**values)

 def test_equal_priority_conflict_blocks_and_names_both_rules(self):
  first = self._rule(**self._public("jpg"))
  with self.assertRaises(frappe.ValidationError) as ctx:
   self._rule(specs=[{"privacy": "Private Only", "allowed_extensions": "*"}])
  self.assertIn(first.name, str(ctx.exception))

 def test_both_settings_in_one_rule_are_refused(self):
  values = self._public("jpg")
  values["specs"].append({"privacy": "Private Only", "allowed_extensions": "jpg"})
  with self.assertRaises(frappe.ValidationError):
   self._rule(**values)

 def test_conflict_message_says_who_wins(self):
  winner = self._rule(priority=5, **self._public("jpg"))
  frappe.clear_messages()
  loser = self._rule(specs=[{"privacy": "Private Only", "allowed_extensions": "jpg"}])
  text = str(frappe.get_message_log())
  for part in (winner.name, loser.name, "priority 5", "private files are rejected",
    "public-only-against-private-only"):
   self.assertIn(part, text)

 def test_deletion_condition_with_zero_days_needs_public_only(self):
  self._rule(deletion_condition='doc.status == "Closed"', **self._public("jpg"))
```

- [ ] **Step 2: Implement `validate_privacy` in the controller** (call it after `validate_specs`; `on_update` shows the warnings with `frappe.msgprint`). Disabled rules have no conflicts. Folder rules overlap if the folders are equal, or one is an ancestor of the other and the ancestor has `include_subfolders`. A `Private Only` row conflicts only with `Public Only` rows. Relax `validate_deletion` for a rule with a Public Only row.
- [ ] **Step 3: Add the confirmation in the form.** For each conflict with a `Public Only` winner, `get_conflict_warnings` also returns the note `Public files: only the roles of the rule that matches the document can attach them.` with a link to guide section `who-can-attach-public-files-when-public-only-wins`. Show the same note as a description on `allow_public`. `before_save` returns a Promise: call `get_conflict_warnings`; with no warnings resolve; else `frappe.confirm(warnings.join('<br>'), resolve, () => { frappe.validated = false; resolve(); })`. Add field description on the rule form: with `Private Only` as winner, the dry run lists no private files for that extension.
- [ ] **Step 4: User runs the `test_file_privacy` module and checks in the desk that No in the dialog does not save.**
- [ ] **Step 5: Commit** `feat: validate privacy conflicts and confirm them on save`

### Task 4: Enforce on upload, submit, move and change

**Files:**

- Modify: `utils/file_privacy.py`, `utils/file_checks.py`, `core/file.py`
- Test: `utils/test_file_privacy.py`

**Interfaces:**

- Consumes: `get_scope`, `get_winner`.
- Produces: `file_privacy.check_privacy(file_doc, file_name, is_private) -> None` (throws, title `Attachment Must Be Public` or `Attachment Must Be Private`, with winner link, overridden links, priorities and the guide link).

Behaviour: `Public Only` winner and private file: throw, also when `convert_to_private` is set. `Public Only` winner and public file: today's check of the matching rule (Allow Public Files and roles), but never converted to private. `Private Only` winner and public file: throw. Roles of other rules never count.

- [ ] **Step 1: Write the failing tests** (`_attach(file_name, is_private)` as in `TestFileAttachmentRule`).

```python
 def test_private_upload_is_rejected_also_without_a_matching_rule(self):
  self._rule(condition='doc.description == "other"', **self._public("jpg"))
  with self.assertRaises(frappe.ValidationError) as ctx:
   self._attach("a.jpg", is_private=1)
  self.assertIn("public-only-against-private-only", str(ctx.exception))
  self._attach("a.txt", is_private=1)

 def test_only_the_matching_rule_gives_public_rights(self):
  self._rule(priority=5, condition='doc.description == "other"', **self._public("jpg"))
  self._rule(specs=[])
  for is_private in (0, 1):
   with self.assertRaises(frappe.ValidationError):
    self._attach("a.jpg", is_private=is_private)

 def test_change_to_private_and_submit_and_move_are_rejected(self):
  # 1. public a.jpg: is_private = 1 then save raises
  # 2. a private a.jpg inserted before the rule: before_submit(self.todo) raises
  # 3. a private a.jpg moved into a Public Only folder: save raises

 def test_generated_private_file_and_convert_flag_are_rejected(self):
  self._rule(**self._public("*"))
  doc = frappe.get_doc({"doctype": "File", "file_name": "print.pdf", "is_private": 0,
   "content": frappe.generate_hash(), "attached_to_doctype": "ToDo",
   "attached_to_name": self.todo.name})
  frappe.set_user(TEST_USER)
  doc.flags.convert_to_private = True
  with self.assertRaises(frappe.ValidationError):
   doc.insert(ignore_permissions=True)
```

Write the third test body from its three comment lines.

- [ ] **Step 2: Implement.** `before_insert`: call `check_privacy` before `check_public_allowed`, inside the same `try`. `check_public_allowed` does not convert a file to private if the winner is `Public Only`. `validate`: call it when an existing File changes `is_private`. `check_moved_file`: call it before the matched-rule early return. `check_attachments`: do not return early when the DocType has privacy rows; the winner replaces the row `privacy` check. Keep `test_submit_check_query_count` at 1 query.
- [ ] **Step 3: User runs both test modules.** Expected: PASS.
- [ ] **Step 4: Commit** `feat: reject files that break the winning privacy`

### Task 5: Dry run list and approval

**Files:**

- Modify: `utils/rule_deletion.py`, `RULE_DIR/file_attachment_rule.json`, `RULE_DIR/file_attachment_rule.js`
- Test: `utils/test_rule_deletion.py`

**Interfaces:**

- Consumes: `get_winner`, `has_public_only`.
- Produces:
  - `get_reason(rule, file, parents) -> str | None` replaces `is_due`: `Private rejected` if the file is private, the winner is `Public Only` from this rule, and the document exists; else `Age` if days > 0 and today's checks pass; else `None`. Both need age >= days and a true Deletion Condition.
  - `CSV_HEADER` gains `"Reason", "Action"` at the end (size stays column 7).
  - `get_approval_summary` returns `files`, `delete_files`, `publish_files`, `size`, `list_file`, `hash`.
  - `_read_actions(content, dry_run_rows) -> dict[file_id, str]`, normalised to `Delete`, `Make Public`, or omitted if blank.
  - state field `published_files` (Int, in `APPROVAL_FIELDS` and `NUMBER_STATE_FIELDS`).

Rules: `Age` rows prefill Action `Delete`; `Private rejected` rows are blank. The Reason comes from the Dry Run List, never from the Edited List. Other edited columns are ignored. `Make Public` on an `Age` row, an unknown Action, or no filled Action: refused with title `Wrong Deletion List`. `get_old_files` adds `is_private` to the fields, and filters `is_private = 1` when days is 0; folder rules without Include Subfolders still decide per file. `has_matching_change` also compares `(privacy, allowed_extensions)` of the spec rows. `start_dry_run` accepts a rule with a Public Only row and days 0.

- [ ] **Step 1: Write the failing tests.** Add a helper `_public_rule(days=0)` that adds to `self.rule` `allow_public`, role `System Manager` and one `Public Only` row `txt`, and keeps its condition. Privacy is DocType wide and ignores that condition, so the helper must also set `deletion_condition='doc.description == "rule-deletion-test"'`. Then no real ToDo file can be listed.

```python
 def test_zero_days_lists_new_private_files_with_blank_action(self):
  self._public_rule()
  new = self._file(self.todo)
  rows = rule_deletion._read_rows(self._list_content(self._dry_run()))
  self.assertEqual(rows[new.name][-2:], ["Private rejected", ""])

 def test_days_limit_private_files_and_mark_old_public_files(self):
  self._public_rule(days=30)
  old, new = self._old_file(self.todo), self._file(self.todo)
  rows = rule_deletion._read_rows(self._list_content(self._dry_run()))
  self.assertEqual(rows[old.name][-2], "Private rejected")
  self.assertNotIn(new.name, rows)

 def test_actions_are_normalised_and_checked(self):
  # " make public " and "delete" are accepted and counted; "Keep" raises;
  # all blank raises; "Make Public" on an Age row raises

 def test_privacy_change_removes_the_approval(self):
  # approve, change the row to "Any" (days 30), save: dry_run_status is empty
```

Write the last two bodies from their comments, using `_upload` with edited CSV lines.

- [ ] **Step 2: Implement.** Update the form: `sb_dry_run` `depends_on` and `show_deletion_buttons` also true with a Public Only row; confirm text: `Delete {0} files, make {1} files public and recover {2}? Deleted files cannot be restored. A file made public gets a new link: links in text keep the old one and stop working.`
- [ ] **Step 3: Update existing tests** that approve a Dry Run List: `Age` rows are prefilled, so they pass unchanged. User runs `--module rohit_common.utils.test_rule_deletion`.
- [ ] **Step 4: Commit** `feat: list rejected private files in the dry run`

### Task 6: Nightly job, Delete and Make Public

**Files:**

- Create: `utils/file_publish.py`
- Modify: `utils/rule_deletion.py` (`delete_listed_files`, `_delete_if_still_due`)
- Test: `utils/test_rule_deletion.py`

**Interfaces:**

- Consumes: `get_reason`, `_read_actions`, `core.file.check_other_files_with_same_file`, `get_file_path_from_doc`.
- Produces: `file_publish.make_public(file_doc, comment: str) -> bool`.

`make_public` returns False and logs the reason (`frappe.log_error`, title `File Not Made Public: <name>`) for: archive file, URL not under `/private/files/`, shared disk file, file name already in `public/files`, file missing on disk. Else: move the file, `frappe.db.set_value` `is_private = 0` and the new `file_url`, set the document field `attached_to_field` if it holds the old URL, add the comment to the document, commit. On a database error, move the file back and roll back. Never overwrite a file.

The job: blank Action is skipped. `Delete` needs a reason that is not `None`. `Make Public` needs reason `Private rejected`. It counts `deleted_files` and `published_files`.

- [ ] **Step 1: Write the failing tests** (each uses files made by the test; add cleanup of published paths with `addCleanup`).

```python
 def test_each_action_is_done_and_blank_keeps_the_file(self):
  # three private files: "Delete" -> gone; "Make Public" -> is_private 0, URL starts
  # with /files/, disk file moved; blank -> unchanged. counts are (1, 1).

 def test_shared_disk_file_is_not_published(self):
  # second File with the same content and URL: both stay private and on disk

 def test_name_clash_is_not_overwritten(self):
  # write other content to public/files/<name> first: it keeps that content

 def test_nothing_is_published_without_approval(self):
  # dry run only, then delete_approved_files(): file stays private

 def test_privacy_removed_after_approval_publishes_nothing(self):
  # db.set_value the spec row to "Any", clear_rule_cache, run: file stays private
```

Write each body from its comment.

- [ ] **Step 2: Implement.**
- [ ] **Step 3: User runs all three test modules.** Expected: PASS.
- [ ] **Step 4: Commit** `feat: delete or publish approved private files`

### Task 7: Guide

**Files:**

- Modify: `docs/user/file-attachments.md`, `utils/guide_utils.py` (in `rohit_common/`), `README.md` (repo root, only if it lists the changed modules)
- Test: `RULE_DIR/test_file_attachment_rule.py`

- [ ] **Step 1: Add `public-only-reject-private-files` and `public-only-against-private-only` to the section list of `test_guide_sections_are_collapsible_and_linked_sections_exist`.**
- [ ] **Step 2: Write section `## Public Only: reject private files`:** Privacy values, `*`, requirements, scope (DocType wide, Condition and Valid From ignored, folders), where it is checked, Blog Post example (row `*` `Public Only`, public role, days 0, Action column, Approve), broken links.
- [ ] **Step 3: Write section `## Public Only against Private Only`,** long: why it happens, priority order, table of both directions, equal priority, DocType example with three rules, folder example with parent and sub-folder, rules with conditions, who can attach, existing files and dry run, every message with meaning and fix, how to find the winning rule.
- [ ] **Step 3a: Write section `## Who can attach public files when Public Only wins` with a red heading.** Cover: only the matching rule gives public rights, Allow Public Files needed, no matching rule, unsaved form, other overridden rules, a role table for these cases, and how to remove the right of a role. In `guide_utils.py` add `RED_SECTIONS = {"who-can-attach-public-files-when-public-only-wins"}`; for these sections the `<b>` of the summary gets `class="text-danger"`. Test:

```python
 def test_public_rights_section_has_a_red_heading(self):
  self.assertIn('<details data-guide-section="who-can-attach-public-files-when-public-only-wins">'
   '<summary><b class="text-danger">', get_file_attachment_guide())
```

- [ ] **Step 4: Update** Allowed files table, Priority ("only one rule applies" now has this exception), Public files, Auto deletion, Dry run and approval, Keep some files, Errors, Limits.
- [ ] **Step 5: User runs the DocType tests.** Expected: PASS.
- [ ] **Step 6: Commit** `docs: explain Public Only rows and privacy conflicts`
