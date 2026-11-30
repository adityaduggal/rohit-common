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
| **Doctype Conditions** | Optional exception. A document that meets all conditions stays visible. Example: `outstanding_amount != 0 AND docstatus = 1`. Use `=`, `!=`, `>`, `<` or `is None`, joined with `AND`. |

The reports General Ledger and Trial Balance do not use the lock.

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
