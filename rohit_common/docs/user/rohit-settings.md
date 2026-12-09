# Rohit Settings Guide

**Rohit Settings** holds the company settings of this system. Only a System Manager can open it. Each section of this guide is one section of the form. Click a section to open it.

Related guides:

- [File Attachment Guide](file-attachments.md): rules for attached files.
- [Navbar Guide](navbar.md): the desk logo, menus and colors.
- [Website Settings Guide](website-settings.md): website and login page.

## File Deletion

A **File Attachment Rule** decides which files to delete. These three fields only control how fast the deletion runs. See [Dry run and approval](file-attachments.md#dry-run-and-approval).

| Field | What it does | If empty |
|---|---|---|
| **Batch Size** | Number of files in one batch of the dry run and of the nightly deletion. | 500 |
| **Run Time per Night (Minutes)** | The deletion starts at 3:00. It stops after this time and continues the next night. | 30 |
| **Dry Run Minutes** | A dry run stops after this time and saves a partial list. | 10 |

## Desk Navbar

| Field | What it does |
|---|---|
| **Navbar Color** | Background of the desk navbar. |
| **Navbar Text Color** | Text and icons of the desk navbar. |

Empty fields keep the standard colors. For the steps, see [Desk Navbar colors](navbar.md#desk-navbar-colors).

## Auto Delete Version

A **Version** records each change of a document. Old versions use disk space. A weekly job deletes them. **A deleted version cannot come back.**

| Field | What it does |
|---|---|
| **Max Days to Keep Version** | Age in days. Older versions are deleted. This applies to each document type that is not in the table. If empty, the system keeps 30 days. |
| **Auto Delete from Version** | Table of document types with their own age. **Document Type** is the type. **Days to Keep** is the age of the versions to keep. It must be more than 0. |

## ERPNext API Section

This connects to a second ERPNext system. A daily job copies the Shipping Bill Number and Date from that system into export Sales Invoices that do not have them.

| Field | What it does |
|---|---|
| **ERPNext App Base Link** | Web address of the second system. |
| **API Key** | Key of a user of that system. |
| **API Secret** | Secret of the same user. |

If **API Key** is empty, the job does nothing.

## Background Submit Cancel Docs

Use this for documents that take a long time to submit or cancel. An hourly job does the work.

| Field | What it does |
|---|---|
| **Docs Enabled for Background Submit and Cancel** | Document types that the job processes. Each type needs a **Background Processing** checkbox on its form. |

1. Add the document type to the table, and save.
2. On a document, tick **Background Processing**, and save.
3. The job submits a draft, or cancels a submitted document.

If the job fails, it clears the checkbox and adds a comment with the error. Correct the problem and tick the checkbox again.

## Email Validation API

The system checks new email addresses of Address, Contact, Lead and Employee records with the Bouncify service. Each check uses a paid credit. The system saves a checked address in **Global Emails** and does not check it again.

| Field | What it does |
|---|---|
| **Base Link** | Web address of the Bouncify service. If empty, the system shows a message and accepts each address without a check. |
| **Email Stale Days** | This field has no effect now. The system does not check a saved address again. |
| **API Key** | Key of your Bouncify account. |
| **Minimum Credits** | If the account has fewer credits and a check fails, the system asks you to recharge. |

## Transaction View Lock

This hides old transactions from most users. It does not stop edits or cancels. For that, use the freeze date in **Accounts Settings**.

| Field | What it does |
|---|---|
| **Transaction Lock Bypass Role** | Users with this role can still see old documents. The system records which old documents they open. Administrator and System Manager always see all documents. |
| **Locked Doctypes** | One row for each document type to lock. |

Columns of **Locked Doctypes**:

| Column | What it does |
|---|---|
| **Document Type** | One of: Sales Invoice, Purchase Invoice, POS Invoice, Journal Entry, Payment Entry, GL Entry, Delivery Note, Purchase Receipt, Stock Entry, Quotation, Sales Order, Purchase Order. Other types are not locked. |
| **Days to Keep** | A document with a date this many days old, or older, is hidden. It must be more than 0. |
| **Doctype Conditions** | Optional exception. A document that meets the condition stays visible. Example: `doc.outstanding_amount != 0 and doc.docstatus == 1`. Write it as in a File Attachment Rule, but only with the parts listed below the table. |

A Doctype Conditions text can use only these parts, because the list views run it as SQL:

| Need | Condition |
|---|---|
| Compare a field with a fixed value | `doc.status == "Paid"`, `!=`, `>`, `<`, `>=`, `<=` |
| One of many values | `doc.status in ("Paid", "Closed")` or `not in` |
| Field is empty or not | `doc.customer is None`, `doc.customer is not None` |
| Join conditions | `and`, `or`, and brackets: `doc.docstatus == 1 and (doc.status == "Paid" or doc.outstanding_amount == 0)` |

Other Python (functions, `not`, two fields compared with each other) cannot be saved. An empty field is not equal to anything, so `doc.outstanding_amount != 0` is true for an empty field. Write `doc.outstanding_amount is not None and doc.outstanding_amount != 0` to skip empty fields. The list view compares text without case, a single document compares it with case.

The reports General Ledger and Trial Balance do not use the lock.

## Dialog Customization

This adds read-only columns to a pop-up table of the desk, for example **Update Items** of a Sales Order. The standard table of ERPNext shows no row number and, before version 16, no description. The columns are for reference only. The system never saves them.

| Field | What it does |
|---|---|
| **Dialog Customizations** | A JSON text. It names the pop-up, the document it opens on, and the extra columns. Empty means no change. |

After a change, each user must reload the browser page with Ctrl+Shift+R.

Example. This puts **Sr No** before **Item Code**, adds **Description** after it, and narrows the standard columns so that **Qty** and **Rate** stay visible:

```json
{
  "Update Items": {
    "Sales Order": [
      {"fieldname": "idx", "label": "Sr No", "fieldtype": "Int", "before": "item_code", "columns": 1},
      {"fieldname": "description", "label": "Description", "fieldtype": "Small Text", "after": "item_code", "columns": 2},
      {"fieldname": "item_code", "label": "Item Code", "fieldtype": "Data", "columns": 2},
      {"fieldname": "delivery_date", "label": "Delivery Date", "fieldtype": "Date", "columns": 2},
      {"fieldname": "qty", "label": "Qty", "fieldtype": "Float", "columns": 1},
      {"fieldname": "rate", "label": "Rate", "fieldtype": "Currency", "columns": 2}
    ],
    "Purchase Order": [
      {"fieldname": "idx", "label": "Sr No", "fieldtype": "Int", "before": "item_code"}
    ]
  }
}
```

The grid of a pop-up has 10 width units in all. Each standard column takes 2 units unless it has `columns`. If the widths add up to more than 10, the last columns disappear, and you must open the row with **Edit** to see them. A rule for a column the pop-up already has only changes its width. It does not change the label or type.

The text has three levels: the title of the pop-up, the document type, and the list of columns. The title is the heading of the pop-up window, in English.

Keys of a column:

| Key | What it does |
|---|---|
| `fieldname` | Field of the row in the document. It must exist in the item table, for example `idx`, `description` or `item_name`. Required. |
| `label` | Heading of the column. Required. |
| `fieldtype` | One of: Data, Int, Float, Currency, Date, Small Text, Text. Required. |
| `before` | The column goes before this column, for example `item_code`. |
| `after` | The column goes after this column. Used if `before` is empty or not found. If neither is found, it goes last. |
| `columns` | Width of the column, from 1 to 10. Optional. Also works on a column the pop-up already has. |
| `hide` | Use `1` to take a column the pop-up already has out of the grid. The column stays in the detail form of the row, which opens with **Edit**. See the example below. |
| `override_read_only` | Use `1` if the pop-up already has this column but you can edit it. ERPNext 16 lets you edit **Description** in **Update Items**. The system makes it read only. |

If the pop-up already has a column with the same `fieldname`, the system does not add it again. The same text works on version 13 and on version 16.

**Move a column to the detail form**

A grid with many columns hides **Qty** or **Rate**. To make room, move a standard column out of the grid and keep it in the detail form. The user opens the detail form with **Edit** at the end of the row and can still change the value there.

Example. This removes **Delivery Date** from the grid of a Sales Order. The date stays in the detail form, so the user can still change it:

```json
{
  "Update Items": {
    "Sales Order": [
      {"fieldname": "delivery_date", "label": "Delivery Date", "fieldtype": "Date", "hide": 1}
    ]
  }
}
```

The freed width goes to the other columns. You can combine this with the rules above in the same list. Do not use `hide` for a column you added yourself. Remove its rule instead.

The system checks the text when you save. A wrong text gives an error and is not saved.

## WhiteBooks GST

All GST services go through WhiteBooks.in. WhiteBooks gives the values of this section.

**Account and test mode**

| Field | What it does |
|---|---|
| **GSTIN** | GSTIN of your company for the GST services. |
| **Sandbox Mode** | Uses the test system and the sandbox keys. A developer site always uses the test system for e-Invoice and e-Way Bill. |
| **Sandbox GSTIN** | Seller GSTIN in the test system. |
| **GST API Username** | API user of the GSTIN for e-Invoice and e-Way Bill. |
| **GST API Password** | Password of that user. |
| **WhiteBooks Registered Email** | Email address of the WhiteBooks account. |
| **WhiteBooks Server IP Address** | Public IP address of this server, as registered with WhiteBooks. |

**GSTIN validation**

| Field | What it does |
|---|---|
| **Auto Validate GSTIN After** | A nightly job checks an Address GSTIN again after this many days. |
| **Stale GSTIN Validation Days** | A transaction stops if the last check of the GSTIN is older than this. Open the Address and update it from the GST website. |
| **Disable GSTIN Validation** | Stops all GSTIN checks. Use it only while the GST portal or WhiteBooks does not work. Clear it afterwards. |

**e-Invoice and e-Way Bill**

| Field | What it does |
|---|---|
| **Enable eInvoice** | The system sends submitted Sales Invoices that need an e-Invoice to the GST portal. It retries a missed invoice only on its posting date. Make older ones by hand. |
| **eInvoice Applicable Date** | Invoices before this date get no e-Invoice. Required if e-Invoice is enabled. |
| **eWay Bill Limit** | Invoice total from which an e-Way Bill is made with the IRN. Must be 1 or more if e-Invoice is enabled. |
| **Send Item-wise Details in e-Invoice** | Off: one line for each HSN code and unit. Item prices are not sent. On: each item row. |
| **Auto Generate e-Way Bill with IRN** | After the IRN (e-Invoice number), the system also makes the e-Way Bill for an invoice at or above the **eWay Bill Limit**. |

**API keys**

WhiteBooks gives one Client ID and one Client Secret for each service, and a second pair for the test system. **Sandbox Mode** selects the pair.

| Service | Live fields | Test fields |
|---|---|---|
| GSTIN checks and returns | **Public GST API Client ID** and **Client Secret** | **Public GST API Sandbox Client ID** and **Client Secret** |
| e-Invoice | **e-Invoice Client ID** and **Client Secret** | **e-Invoice Sandbox Client ID** and **Client Secret** |
| e-Way Bill | **e-Way Bill Client ID** and **Client Secret** | **e-Way Bill Sandbox Client ID** and **Client Secret** |
