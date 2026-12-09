# File Attachment Guide

A **File Attachment Rule** says which files users can attach, how large they can be, who can make a file public, and when files are deleted. This guide is for a System Manager. Click a section to open it.

Without a matching rule, a file must be private, has no name check, has only the site size limit, and is never deleted by a rule.

## Create a rule

Search for **File Attachment Rule** in the desk, and click **New**.

| Field | Meaning |
|---|---|
| Title | A short name, 3 to 50 characters: letters, digits, spaces, `-` and `_`. Two rules with the same title cannot share a DocType or a folder. |
| Apply To | **DocType** for files attached to documents. **Folder** for files in File List with no linked document. |
| Document Types | One or more DocTypes of the linked documents. Single DocTypes are allowed. Child tables and File are not. See One rule for many targets. |
| Folders | One or more folders in File List. See Folder rules. |
| Include Subfolders | The rule also applies to the folders inside the folder. |
| Enabled | A disabled rule does nothing. |
| Priority | The matching rule with the highest number wins. See Priority. |
| Valid From | Documents created before this date skip the rule. For a folder rule, this is the creation date of the file. |
| Max File Size | In bytes. See File size limit. |
| Condition | A Python expression. Empty means all. |
| Specs | The allowed files. With no rows, any file name is allowed. |
| Allow Referenced Files, Referenced From | Files from other documents can keep their names. See Referenced files. |
| Allow Public Files | Users with a listed role can create public files. |
| Roles Allowed to Create Public Files | With no rows, no user can create a public file. |
| Delete After Days | Files this old can be deleted, after a dry run and an approval. `0` means no deletion by age. Minimum 30. |
| Deletion Condition | A Python expression. True means **delete**. It also reads the File as `file`. |

### Rule names

A rule gets a short ID such as `FAR-001`. Error messages show the ID and the Title, for example `FAR-001 (Drawing Files)`.

To give the rules of one DocType their own prefix, create a **Document Naming Rule** before you create the rule:

| Field | Value |
|---|---|
| Document Type | File Attachment Rule |
| Condition | Field `applies_to`, `=`, `Important Documents` |
| Prefix | `ID-` |
| Digits | `2` |

The `=` condition matches only a rule with this one DocType. New rules for Important Documents are then named `ID-01`, `ID-02`. Existing rules keep their names.

## One rule for many targets

One rule can have many DocTypes, or many folders. It cannot mix DocTypes and folders.

- All targets share all settings of the rule. If one target needs another setting, make a second rule for it.
- A field in Condition, Deletion Condition or a Name Pattern must exist on every DocType of the rule.
- With Include Subfolders, do not add a folder that is inside another folder of the rule.
- One dry run and one approval cover the files of all targets. The time limit and the file limit are for the whole rule, so a rule with many targets can need more dry runs.
- A change of the targets removes the deletion approvals of the rules that share a target.

## Priority

Only **one** rule applies to a document or a file. The settings of other rules are never added to it.

There is one exception: a **Public Only** or **Private Only** row can apply to documents of other rules. See Public Only: reject private files.

The rule is chosen in this order:

1. Only enabled rules for the DocType are used. For a file with no linked document, only folder rules are used.
2. For folder rules, the deepest folder comes first. A rule on `Home/Catalog/2026` wins over a rule on `Home/Catalog`, also if its priority is lower.
3. The highest **Priority** comes first.
4. With equal priority, the first rule ID in alphabetical order comes first.
5. The system takes the first rule in this order whose **Valid From** date and **Condition** both match.

### Equal priority

Two rules can have the same priority if their conditions can never both be true. For example, `doc.type == "Drawing"` and `doc.type == "Standard"` never match the same document. Priority does not matter for them.

### A higher rule hides a lower rule

Take these rules for Sales Order:

| ID | Priority | Condition | Public | Delete After Days |
|---|---|---|---|---|
| FAR-001 | 0 | empty | Yes | 365 |
| FAR-002 | 5 | `doc.order_type == "Sales"` | No | 0 |

| Document | Rule used | Result |
|---|---|---|
| A Maintenance order | FAR-001 | Public files allowed. Files deleted after 365 days. |
| A Sales order | FAR-002 | Files must be private. Files are never deleted. |

If FAR-002 must also allow public files or delete files, set those fields on FAR-002 too. This also applies to rules titled **Migrated Settings**: a new rule with a higher priority hides their settings.

## Allowed files (specs)

Each row in **Specs** describes one kind of file.

| Column | Meaning |
|---|---|
| Label | The name of this kind of file, for error messages. For example, 2D Drawing. |
| Name Pattern | The file name without the extension. Write a field of the document in braces. Empty means any name. |
| Name Pattern is a Regular Expression | The Name Pattern is a regular expression. See Regular expressions. |
| Allowed Extensions | A comma list, for example `pdf, dwg`. Upper and lower case are equal. Empty or `*` means any. |
| Min Count | The smallest number of files at submit. |
| Max Count | The largest number of files at submit. `0` means no limit. |
| Max File Size | In bytes. `0` uses the limit of the rule. |
| Privacy | `Any`: private, or public if the rule allows it. `Private Only`: the file must be private. `Public Only`: private files are rejected. |

Name Pattern examples for a document with name `DWG0011` and field `drawing_no` = `D-77`:

| Name Pattern | Accepted file name |
|---|---|
| `{name}` | `DWG0011.pdf` |
| `{name}-2D` | `DWG0011-2D.pdf` |
| `{drawing_no} Rev A` | `D-77 Rev A.pdf` |

Without a regular expression, the name must match exactly, also in upper and lower case. A `/` in a field value is removed, because file names cannot contain it. If the field is empty, set it and save the document before the upload. A file belongs to the first row that accepts it.

### Many files on one document

One spec row accepts any number of files. **Min Count** and **Max Count** set how many. Do not make one row for each file.

Example: a Sales Order `SO-26-00123` has 10 drawings. Document Type `Sales Order`, two spec rows:

| Label | Name Pattern | Regular Expression | Allowed Extensions | Min | Max |
|---|---|---|---|---|---|
| Drawing | `{name}-DRG-\d{2}` | Yes | `pdf, dwg` | 1 | 0 |
| Other Document | empty | No | `xlsx, docx, jpg, msg` | 0 | 0 |

| Upload | Result |
|---|---|
| `SO-26-00123-DRG-01.pdf` to `SO-26-00123-DRG-10.pdf` | Accepted: Drawing |
| `SO-26-00123-DRG-01.dwg` | Accepted: Drawing |
| `customer mail.msg` | Accepted: Other Document |
| `SO-26-00123-DRG-1.pdf` | Rejected: the number needs two digits |
| `drawing.pdf` | Rejected: Wrong Attachment Name |

Choose the rule that fits your need:

| Need | Name Pattern | Regular Expression | Min | Max |
|---|---|---|---|---|
| Any number of PDF files with any name | empty | No | 0 | 0 |
| At least one drawing with a numbered name | `{name}-DRG-\d{2}` | Yes | 1 | 0 |
| At most 10 drawings | `{name}-DRG-\d{2}` | Yes | 0 | 10 |
| Names that start with the order number | `{name}.*` | Yes | 0 | 0 |

- A file belongs to the first row that accepts it. Put the strict row first.
- A row with an empty Name Pattern accepts every name with its extensions. If the Other Document row also had `pdf`, a wrong drawing name would be accepted there.
- Without a row for other files, the rule rejects them.
- Min Count and Max Count are fixed numbers. A rule cannot require one drawing for each item row.
- To accept drawings that come from a Quotation with their own names, see Referenced files.

### Regular expressions

Tick **Name Pattern is a Regular Expression** to describe a group of names. The system uses Python regular expressions.

- The pattern must match the **whole** name without the extension.
- Upper and lower case are different. Start the pattern with `(?i)` to ignore case.
- `{name}` and other fields in braces still work. Their values are plain text, so a `.` in a value means only a dot.
- A number in braces, such as `{2}`, belongs to the regular expression.
- Write `\.` for a dot, because `.` means any character.
- Do not repeat a repeated group, such as `(a+)+`. It can make an upload very slow.

| Pattern | Meaning | Accepts |
|---|---|---|
| `{name}-\d+` | Order number, `-`, one or more digits | `SO-26-00123-7` |
| `{name}-DRG-\d{2}` | Exactly two digits | `SO-26-00123-DRG-07` |
| `{name}-DRG-\d{2}(-R\d)?` | Optional revision | `SO-26-00123-DRG-07-R2` |
| `{name}-(2D\|3D)` | One of two endings | `DWG0011-2D` |
| `{name}.*` | Starts with the order number | `SO-26-00123 final` |
| `(?i){name}-drg-\d+` | Ignores case | `so-26-00123-DRG-4` |

Learn and test patterns:

- [Python regular expression reference](https://docs.python.org/3.8/library/re.html)
- [regex101](https://regex101.com/): choose the **Python** flavor. It is a public website, so do not paste confidential file names.

In regex101, replace `{name}` with a sample value, and add `^` at the start and `$` at the end.

### When the checks run

1. **Upload.** A file that no spec accepts is rejected. A public file for a **Private Only** spec is rejected. A file that is too large is rejected.
2. **Submit.** All attached files are checked again, including Min Count and Max Count.

## Referenced files

A user can attach a file that is already in the system: click **Attach**, then **Library**, and select the file. For example, a drawing on a Quotation is also attached to the Sales Order. The file on disk is not copied. The new attachment follows the rule of the **new** document.

The name of such a file often does not match the Name Pattern. To accept it, set these fields on the rule of the new document:

| Field | Value |
|---|---|
| Allow Referenced Files | Yes |
| Referenced From | The DocTypes that the files can come from, for example `Quotation`. At least one is required. |

A file is a referenced file if the same file was attached earlier to another document of a DocType in **Referenced From**.

| Check | Referenced file |
|---|---|
| Name Pattern | Not checked |
| Allowed Extensions | Checked. The first spec row with this extension applies. |
| Privacy, Max File Size, public files | Checked |
| Min Count, Max Count | Not counted, if the name does not match a Name Pattern |

If the name matches a Name Pattern, the file counts as a normal file.

Example: rule for Sales Order with one spec (Label `Order Drawing`, Name Pattern `{name}`, extension `pdf`, Min 0), Allow Referenced Files, Referenced From `Quotation`.

| Action on a Sales Order | Result |
|---|---|
| Library: `QTN-001-drawing.pdf` from a Quotation | Accepted |
| Library: `QTN-001-drawing.dwg` from a Quotation | Rejected: the extension is not allowed |
| Library: a PDF from a Purchase Order | Rejected: Wrong Attachment Name |
| Upload a new file `drawing.pdf` | Rejected: Wrong Attachment Name |

An upload with exactly the same content as a file in Referenced From is also a referenced file, because the system stores it once.

## File size limit

Sizes are in **bytes**, the same as `max_file_size` in the site configuration.

| Size | Bytes |
|---|---|
| 500 KB | `512000` |
| 1 MB | `1048576` |
| 5 MB | `5242880` |
| 10 MB | `10485760` |
| 50 MB | `52428800` |

The limit for a file is chosen in this order:

1. **Max File Size** of the spec row, if it is above 0.
2. Else **Max File Size** of the rule, if it is above 0.
3. Else the site limit.

A rule can never allow more than the site limit. The form shows the site limit below the field. A value above it cannot be saved.

The site limit is `max_file_size` in `sites/<site>/site_config.json`. The default is `10485760`. The server administrator changes it with:

```
bench --site <site> set-config max_file_size 20971520
```

The web server has its own upload limit (`client_max_body_size` in nginx). It must also be large enough.

## Public files

A file can be public only if all of these are true:

1. A rule matches the document or the folder.
2. The rule has **Allow Public Files**.
3. The user has a role in **Roles Allowed to Create Public Files**.
4. No **Private Only** row applies to the file.

So, to allow public files for a DocType, create a rule for that DocType. To allow public files for uploads with no linked document, create a folder rule.

A new form attaches files before the document exists. Then only a rule with an **empty Condition** is used.

If a public upload is not allowed, the user sees **Public File Not Allowed**. Attach the file again as a private file.

## Public Only: reject private files

Use **Public Only** for files that everybody must be able to see, for example images of a Blog Post. A condition cannot do this, because a condition only selects a rule and does not read the File.

| Privacy | Private file | Public file |
|---|---|---|
| `Any` | Accepted | Accepted if the matching rule allows it |
| `Private Only` | Accepted | Rejected |
| `Public Only` | Rejected | Accepted if the matching rule allows it |

### Requirements

A Public Only row needs:

- **Allowed Extensions**, for example `jpg, png, pdf`, or `*` for every file.
- **Allow Public Files** on its rule.
- At least one role in **Roles Allowed to Create Public Files**.

### Where it applies

| Rule | Public Only and Private Only rows apply to |
|---|---|
| DocType | All documents of the DocType, by extension. Also to documents that match no rule, and to new forms. |
| Folder | Files with no linked document in the folder. With **Include Subfolders**, also in all folders inside it. |

The **Condition** and **Valid From** of the rule with the row are ignored for this. A disabled rule has no effect.

A **Private Only** row applies to all documents only if some Public Only row is for the same extension. Else it works only on the documents of its own rule.

### When it is checked

- At upload. A private file is rejected. It is never made public or private without your action.
- At submit.
- When a file moves into a folder.
- When a user changes a file between private and public.

An amended document can copy the old attachments. They are checked at submit.

Files that the system creates, for example generated PDF files, are private. A Public Only row for their extension rejects them.

### Example: Blog Post

1. Create a rule for Document Type `Blog Post`.
2. Add one spec: Label `Public File`, Allowed Extensions `*`, Privacy `Public Only`.
3. Tick **Allow Public Files**, and add the roles that write blog posts, for example `Blogger`.
4. Save.

A user with the role can attach public files only. A user without the role cannot attach any file.

For the files that are already private, see Dry run and approval. Delete After Days `0` lists all of them.

## Public Only against Private Only

Two rules of one DocType can say the opposite: one rejects private files (**Public Only**), another accepts only private files (**Private Only**). A file cannot meet both. **The rule with the higher priority wins, for the extensions that both rows name.**

### How the winner is found

1. Only enabled rules of the DocType, or of the folder and its parent folders, are used.
2. Only rows with Public Only or Private Only that accept the extension of the file are used.
3. If no such row is Public Only, no winner is needed.
4. The row of the rule with the highest priority wins. Conditions are ignored.

For folders, priority decides, not the depth of the folder.

### Both directions

| Row with the higher priority | Private file | Public file |
|---|---|---|
| `Public Only` | Rejected | Accepted only for the public roles of the matching rule |
| `Private Only` | Accepted | Rejected on all documents in scope |

### Equal priority

The system cannot choose, so you cannot save the rule. Give one rule a higher priority. One rule also cannot have both settings for the same extension.

### Example with three rules for one DocType

| ID | Priority | Condition | Row |
|---|---|---|---|
| FAR-001 | 10 | `doc.published` | `jpg, png`, Public Only |
| FAR-002 | 5 | empty | `*`, Private Only |
| FAR-003 | 0 | `not doc.published` | `pdf`, Public Only |

| File | Winner | Private | Public |
|---|---|---|---|
| `photo.jpg` | FAR-001 | Rejected | Needs the public roles of the matching rule |
| `report.pdf` | FAR-002 (it wins over FAR-003) | Accepted | Rejected |
| `data.xlsx` | none: no Public Only row names it | Only the matching rule decides | Only the matching rule decides |

### Example with folders

| Rule | Folder | Include Subfolders | Priority | Row |
|---|---|---|---|---|
| FAR-010 | `Home/Catalog` | Yes | 1 | `*`, Public Only |
| FAR-011 | `Home/Catalog/Prices` | No | 5 | `pdf`, Private Only |

| File | Result |
|---|---|
| `Home/Catalog/Prices/list.pdf` | FAR-011 wins: it must be private |
| `Home/Catalog/Prices/photo.jpg` | FAR-010: it must be public |
| `Home/Catalog/2026/list.pdf` | FAR-010: it must be public |

A sub-folder rule with `Any` does not remove the Public Only of its parent folder. Without **Include Subfolders**, the parent row does not reach the sub-folders.

### Messages

| Message | Meaning | Action |
|---|---|---|
| Confirmation at save: `jpg: FAR-001 ... wins over FAR-002 ... Result: private files are rejected` | Priority decides this conflict. The other rule is not changed. | Click Yes to save, or click No and change a priority or a row. |
| **Privacy Conflict**, both have the same priority | The rule is not saved. | Give one rule a higher priority. |
| **Attachment Must Be Public** | A Public Only row won. | Attach the file as a public file. The message names the winning rule and the overridden rules. |
| **Attachment Must Be Private** | A Private Only row won. | Attach the file as a private file. |
| **Public File Not Allowed**, you cannot attach this file | The file must be public, but you have no public right in the matching rule. | A System Manager adds your role to that rule. |

To find which rule wins, list the enabled rules of the DocType, keep the rows that name the extension, and take the highest priority.

## Who can attach public files when Public Only wins

**Only the rule that matches the document gives public rights.** Roles of other rules never count, also not the roles of the rule whose Public Only row wins.

Rule A (priority 10) has `jpg` Public Only and the public role `Blogger`. Rule B (priority 0) matches the document.

| Rule B | User | Public jpg | Private jpg |
|---|---|---|---|
| Public role `Website Manager` | Website Manager | Accepted | Rejected |
| Public role `Website Manager` | Blogger only | Rejected | Rejected |
| No public files | Any user | Rejected | Rejected |
| No rule matches | Any user | Rejected | Rejected |

A new form that is not saved uses only a rule without a condition.

To let a role attach the file, add the role to **Roles Allowed to Create Public Files** of the rule that matches the document. To remove the right, remove the role from that rule.

## Auto deletion

Set **Delete After Days** on a rule to delete files that are this old or older. A **Deletion Condition** limits this to the documents or files where it is true. Files marked as **Important Document for Archive** are never deleted.

**No file is deleted until a System Manager approves a list of files.** See Dry run and approval.

Example: delete the files of closed ToDos. Document Type `ToDo`, Delete After Days `90`, Deletion Condition `doc.status in ("Closed", "Cancelled")`.

### Conditions on the file

In a **Deletion Condition**, `doc` is the document (for a folder rule, the File) and `file` is the File that is checked. `file` has all fields of the File DocType.

| Need | Deletion Condition |
|---|---|
| Only files larger than 500 KB | `file.file_size > 500 * 1024` |
| Large files of closed ToDos | `doc.status == "Closed" and file.file_size > 500 * 1024` |
| Only JPG files | `(file.file_name or "").lower().endswith(".jpg")` |
| Only files of one user | `file.owner == "user@example.com"` |

A **Condition** cannot use `file`.

## Dry run and approval

1. Save the rule. It must be enabled and have **Delete After Days** or a **Public Only** row.
2. Click **Dry Run Deletion**. The run works in the background and deletes nothing. Reload the rule to see the result.
3. Check the result:

| Field | Meaning |
|---|---|
| Matching Files | The files that this run found for deletion |
| Files in List | The files in the CSV, at most 20,000, oldest first |
| Dry Run Coverage | Empty if the run checked all files. Else it says what the run did not check. |
| Space Recovered | The disk space that the listed files free. A disk file that another record also uses is not counted. |
| Dry Run List (CSV) | One row for each file |
| First Files of the Dry Run | The first 100 rows |

4. Fill the **Action** column, if needed, and attach the CSV in **Edited List**.
5. Click **Approve Deletion**, check the numbers of files and the space, and confirm.

### Reason and Action

| Reason | Meaning | Action in the new list |
|---|---|---|
| `Age` | The file is as old as Delete After Days, and the rule matches its document. | `Delete` |
| `Private rejected` | The file is private, and a Public Only row of this rule wins for it. Documents of all rules are listed. | Empty |

| Delete After Days | The dry run lists |
|---|---|
| `0` | All rejected private files, of any age |
| 30 or more | Files of this age: files of the rule, and rejected private files |

A **Deletion Condition** limits both kinds.

| Action | Result |
|---|---|
| `Delete` | The file is deleted. |
| `Make Public` | The file is moved to the public files. Only for `Private rejected`. |
| Empty | The file is kept. |

Only the Action column and removed rows have an effect. Other changes in the CSV are ignored.

**Warning:** a file that becomes public gets a new link. Links inside text, for example an image in a blog post, keep the old link and stop working. An Attach field that holds the file is updated.

**Make Public** skips a file, and writes an Error Log, if:

- it is an archive file,
- the rule that matches its document does not allow public files,
- another File uses the same file on disk,
- a public file with the same name exists, or
- the file is not on disk.

### Large rules

A dry run stops at 20,000 listed files, or after **Dry Run Minutes** ([Rohit Settings, section **File Deletion**](rohit-settings.md#file-deletion), default 10). It saves the list found so far, and **Dry Run Coverage** starts with **Partial**.

1. Approve the list, if you want to delete these files.
2. Wait until the status is **Completed**. A new dry run removes the approval and the old list.
3. Click **Dry Run Deletion** again. The run continues after the last checked file.

After the newest file, the next run starts at the oldest file. A change that removes the approval also makes the next run start at the oldest file.

The run pauses after each batch. It stops if the rule changes. The job timeout is **Dry Run Minutes** plus 10 minutes.

### Old lists

A new dry run deletes the older CSV lists of the rule that no deletion used. A list that was used for a deletion becomes an **Important Document for Archive**. It is the record of the deleted files, so it stays. A rule with such a list cannot be deleted. Disable it.

### Keep some files

1. Download the CSV from **Dry Run List**.
2. Delete the rows of the files that you want to keep.
3. Save the file as CSV with commas. Do not change the first row or the **File ID** column.
4. Attach the edited file in **Edited List**, and save the rule.
5. Click **Approve Deletion**.

With an **Edited List**, only its files are approved. Without it, the Dry Run List is approved with its actions.

You can only remove rows. A file that was not in the dry run is refused. If you change the list after the approval, approve it again.

A removed file is kept in this run. The next dry run lists it again. To keep a file for ever, mark it as **Important Document for Archive**.

### The nightly deletion

- A job starts at 3:00 and deletes only the approved files, in batches.
- It stops after the run time and goes on the next night. A large first list can need several nights.
- [**Rohit Settings**, section **File Deletion**](rohit-settings.md#file-deletion), sets the batch size (default 500) and the run time (default 30 minutes).
- Each file is checked again before it is deleted or made public. It is kept if the rule no longer matches, the condition is no longer true, or it is now an archive file.
- When the list is finished, the status is **Completed**. Files that become old later need a new dry run and approval.

### When the approval is removed

A change to a rule can change which files other rules delete. The approval and the dry run are removed from all rules of the same DocType (for a folder rule: all folder rules) when one of these happens:

- A rule is created or deleted.
- Apply To, Document Type, Folder, Include Subfolders, Enabled, Priority, Valid From, Condition, Delete After Days or Deletion Condition changes.

A change of the Title or the public settings keeps the approval. A change of the specs also keeps it, except for Privacy and the extensions of a Public Only or Private Only row.

## Folder rules

A folder rule applies to files in **File List** that have no linked document. A file attached to a document follows the DocType rules, in whatever folder it is.

| Rule part | For a folder rule |
|---|---|
| `doc` in a condition | The File, for example `doc.file_name`, `doc.owner`, `doc.file_size`, `doc.is_private` |
| Name Pattern | Fields of the File. `{name}` is not allowed. |
| Min Count, Max Count | Not used |
| Checks | At upload, and when a file moves into the folder |

Uploads into `Home` go to `Home/Attachments`.

| Need | Rule |
|---|---|
| Only PDF files in the catalog folder | Folder `Home/Catalog`, one spec with Allowed Extensions `pdf` |
| Website images can be public | Folder `Home/All Images`, Allow Public Files, role `Website Manager` |
| Delete temporary files after 30 days | Folder `Home/Temp`, Delete After Days `30` |
| Delete only files that start with `tmp` | Add Deletion Condition `doc.file_name.startswith("tmp")` |

## Example: Important Documents

Drawings need two files, a PDF and a SolidWorks part. Standards need one PDF. Create **two rules** for Important Documents. Give both the same priority, because their conditions never both match.

**Rule 1.** Title `Drawing Files`, Document Type `Important Documents`, Condition `doc.type == "Drawing"`.

| Label | Name Pattern | Allowed Extensions | Min | Max | Private Only |
|---|---|---|---|---|---|
| 2D Drawing | `{name}-2D` | `pdf` | 1 | 1 | Yes |
| 3D Model | `{name}-3D` | `SLDPRT` | 1 | 1 | Yes |

To accept more CAD formats, add them to the 3D row, for example `SLDPRT, SLDASM, step`.

**Rule 2.** Title `Standard Files`, Document Type `Important Documents`, Condition `doc.type == "Standard"`.

| Label | Name Pattern | Allowed Extensions | Min | Max | Private Only |
|---|---|---|---|---|---|
| Standard | `{name}` | `pdf` | 1 | 1 | Yes |

Result for the drawing `DWG0011`:

| Action | Result |
|---|---|
| Upload `DWG0011-2D.pdf` | Accepted |
| Upload `DWG0011-3D.sldprt` | Accepted |
| Upload `DWG0011 final.pdf` | Rejected: Wrong Attachment Name |
| Submit with only the PDF | Rejected: Missing Attachment |

## How to write Python conditions

**Condition** and **Deletion Condition** use the same form: one Python expression that is true or false. Every field starts with `doc.`. A Deletion Condition can also use `file.`, see Conditions on the file in Auto deletion.

| Need | Condition |
|---|---|
| One value | `doc.type == "Drawing"` |
| Document state (0 Draft, 1 Submitted, 2 Cancelled) | `doc.docstatus == 2` |
| One of many values | `doc.status in ("Closed", "Cancelled")` |
| Two conditions | `doc.type == "Drawing" and doc.docstatus == 0` |
| Either condition | `doc.status == "Closed" or doc.docstatus == 2` |
| Field is empty | `not doc.item` |
| Field has a value | `doc.customer` |
| Text starts with | `(doc.title or "").startswith("DWG")` |
| Text contains | `"urgent" in (doc.description or "").lower()` |
| Number | `doc.grand_total and doc.grand_total > 100000` |
| Date by year | `doc.transaction_date and doc.transaction_date.year >= 2026` |
| A row in a child table | `[row for row in doc.get("items") if row.item_group == "Drills"]` |

The last example is true if at least one row matches.

### Common mistakes

| Wrong | Reason | Use |
|---|---|---|
| `doc.docstatus=2` | One `=` does not compare | `doc.docstatus == 2` |
| `docstatus == 2` | The field needs `doc.` | `doc.docstatus == 2` |
| `doc.docstatus == 1 AND doc.customer` | `AND`, `OR` and `NOT` must be lower case | `doc.docstatus == 1 and doc.customer` |
| `len(doc.items) > 1` | `len`, `str`, `any`, `all`, `sum` and `getdate` do not exist. Only `int`, `float` and `round` exist. | `doc.get("items")[1:]` |
| `frappe.db.get_value(...)` | `frappe` does not exist. A condition reads only the document. | A field that fetches the value |
| `doc.items` | This is not the child table | `doc.get("items")` |
| `"{}".format(doc.name)` | `format` is blocked | `doc.name == "DWG0011"` |
| `doc.grand_total > 100` with an empty field | An empty value cannot be compared | `doc.grand_total and doc.grand_total > 100` |
| `doc.transaction_date >= "2026-01-01"` | A date cannot be compared with text | `doc.transaction_date and doc.transaction_date.year >= 2026`, or **Valid From** |
| `[r for r in doc.get("items") if r.qty > doc.total_qty]` | `doc` is not visible after `if` inside `[...]` | A fixed value after `if` |

The Doctype Conditions of Locked Doctypes in Rohit Settings use the same form, with fewer parts. See Transaction View Lock in the Rohit Settings guide.

The rule cannot be saved if the condition has a syntax error, uses an unknown name or reads a field that the DocType does not have. Fields inside child table rows are not checked. A wrong field name there is always empty.

If a condition fails for a document, the upload or submit stops with **Wrong Attachment Rule Condition**.

## Errors

| Error title | Action |
|---|---|
| Wrong Attachment Name | Rename the file as the message shows, and attach it again. |
| Attachment Must Be Private | Attach the file as a private file. |
| Attachment Must Be Public | Attach the file as a public file. See Public Only against Private Only. |
| Privacy Conflict | Give one rule a higher priority, or change a row. |
| Wrong Privacy | A Public Only row needs extensions, Allow Public Files and a role. |
| File Too Large | Make the file smaller, or change Max File Size. |
| Missing Attachment | Attach the missing file, then submit. |
| Too Many Attachments | Delete the extra file, then submit. |
| Missing Value for Attachment Name | Set the field, save the document, then attach the file. |
| Public File Not Allowed | Attach the file as a private file, or change the rule. |
| Wrong Attachment Rule Condition | A System Manager must correct the rule. |
| Wrong Deletion List | Attach the dry run CSV, with rows removed only. |
| No Deletion List | Run a new dry run. |

## Limits

- A DocType that cannot be submitted has only the upload check. Min Count and Max Count are not checked.
- Attach files after the first save. Name patterns of a file attached to an unsaved document are checked only at submit.
- A rename of a document does not rename its files. Submit then rejects the old names.
- An amended document accepts the file names of the documents before it.
- A change from private to public needs the public rights of the matching rule. A change must also obey a Public Only or Private Only winner.
- Files that the system creates, for example generated PDF files and thumbnails, must also match the specs.
- A web link as an attachment must also match the specs. Its size is not checked.
- With **Valid From** on a deletion rule, documents created before that date keep their files.
