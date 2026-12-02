#  Copyright (c) 2022. Rohit Industries Group Private Limited and Contributors.
#  For license information, please see license.txt

# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import json
import re
import time
import frappe
from frappe.utils import get_files_path

NAVBAR_COLOR_FIELDS = ("navbar_color", "navbar_text_color")
HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}){1,2}")
# Fieldtypes a Dialog Customization column can have. All of them are read only.
DIALOG_FIELDTYPES = ("Data", "Int", "Float", "Currency", "Date", "Small Text", "Text")
DIALOG_COLUMN_KEYS = ("fieldname", "label", "fieldtype", "after", "before", "columns", "hide", "override_read_only")


def extend_bootinfo(bootinfo):
    """
    Sends the desk navbar colors of this site to the browser
    """
    colors = {}
    for field in NAVBAR_COLOR_FIELDS:
        link = frappe.db.get_single_value("Rohit Settings", field, cache=False)
        value = frappe.db.get_value("Color", link, "color") if link else None
        # The value goes into CSS and a Color record can change at any time, so only hex passes
        if value and HEX_COLOR.fullmatch(value):
            colors[field] = value
    bootinfo.navbar_colors = colors
    bootinfo.dialog_customizations = get_dialog_customizations()


def get_dialog_customizations():
    """
    Returns the Dialog Customizations of Rohit Settings, or {} if they are empty or not valid,
    so that a wrong value never stops the desk from loading
    """
    text = frappe.db.get_single_value("Rohit Settings", "dialog_customizations", cache=False)
    try:
        return parse_dialog_customizations(text)
    except frappe.ValidationError:
        return {}


def parse_dialog_customizations(text):
    """
    Checks the JSON of the Dialog Customizations field:
    {dialog title: {parent doctype: [column, ...]}}. Throws if the shape is wrong.
    """
    if not text or not text.strip():
        return {}
    try:
        rules = json.loads(text)
    except ValueError as error:
        frappe.throw(f"Dialog Customizations is not valid JSON: {error}")
    if not isinstance(rules, dict):
        frappe.throw("Dialog Customizations must be a JSON object of dialog titles")
    for title, doctypes in rules.items():
        if not isinstance(doctypes, dict):
            frappe.throw(f"Dialog Customizations: {title} must be an object of document types")
        for doctype, columns in doctypes.items():
            if not isinstance(columns, list):
                frappe.throw(f"Dialog Customizations: {title} / {doctype} must be a list of columns")
            for column in columns:
                check_dialog_column(column, f"{title} / {doctype}")
    return rules


def check_dialog_column(column, where):
    if not isinstance(column, dict):
        frappe.throw(f"Dialog Customizations: each column in {where} must be an object")
    unknown = [key for key in column if key not in DIALOG_COLUMN_KEYS]
    if unknown:
        frappe.throw(f"Dialog Customizations: {where} has unknown keys {', '.join(unknown)}")
    name = column.get("fieldname")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        frappe.throw(f"Dialog Customizations: {where} needs a fieldname such as idx or description")
    if not isinstance(column.get("label"), str) or not column["label"].strip():
        frappe.throw(f"Dialog Customizations: column {name} in {where} needs a label")
    if column.get("fieldtype") not in DIALOG_FIELDTYPES:
        frappe.throw(
            f"Dialog Customizations: column {name} in {where} needs a fieldtype of "
            f"{', '.join(DIALOG_FIELDTYPES)}"
        )
    if "columns" in column and not (isinstance(column["columns"], int) and 1 <= column["columns"] <= 10):
        frappe.throw(f"Dialog Customizations: columns of {name} in {where} must be from 1 to 10")


def check_or_rename_doc(document, backend):
    """
    Compares the name of the document with sanitized docs and if found different
    Renames at backend and disallows in Frontend
    """
    new_name, entered_name = get_sanitized_name(document)
    if document.get('__islocal'):
        if new_name != document.name:
            document.name = new_name
    else:
        if new_name != document.name:
            message = (f"Special Characters not allowed in {document.doctype} ID.<br>Current \
                            {document.doctype} ID: {entered_name}.<br>Whereas Allowed \
                            {document.doctype} ID: {new_name}")
            if backend == 1:
                print(f"Renaming {document.doctype}: {entered_name} to New {document.doctype}: "
                      f"{new_name}")
                try:
                    frappe.rename_doc(document.doctype,
                                      entered_name, new_name, merge=False)
                    return 1
                except Exception as e:
                    print(f"Unable to Rename {document.doctype}: {entered_name} due to Error {e}")
            else:
                frappe.throw(message)


def get_sanitized_name(document):
    """
    Disallow Special Characters in Name of Document
    """
    new_name = re.sub('[^A-Za-z0-9\-]+', '', document.name)
    entered_name = document.name
    return new_name, entered_name


def santize_listed_txt_fields(document, field_dict):
    """
    Does various operations on text fields based on field_dict
    field_dict is a dictionary with field_name and also the case of the field
    1. Strips All text fields (removed leading and trailing spaces)
    2. Removes extra spaces
    3. Make the field as per cases
    """
    for fld in field_dict:
        field_name = fld.get("field_name")
        casing = fld.get("case")
        if getattr(document, field_name):
            stripped_fld = getattr(document, field_name).strip()
            if stripped_fld:
                # Below code replaces all the extra spaces
                snt_strip = " ".join(stripped_fld.split())
                if snt_strip:
                    if casing == "title":
                        cased_txt = snt_strip.title()
                    elif casing == "upper":
                        cased_txt = snt_strip.upper()
                    elif casing == "lower":
                        cased_txt = snt_strip.lower()
                    else:
                        cased_txt = snt_strip
                    setattr(document, field_name, cased_txt)
            else:
                setattr(document, field_name, None)
        else:
            setattr(document, field_name, None)


def separate_csv_in_table(document, tbl_name, field_name):
    """
    Moves the Comma Separated Values in a documents Child Table to Separate Rows
    Example Contact Emails should have single email per line instead of comma separated values
    Similarly Phones table should not have comma separated values in Phone Child table of Contact
    """
    new_tbl_rows = []
    tbl_change = 0
    tbl_lst = document.get(tbl_name)
    for csv_row in tbl_lst:
        row_list = (csv_row.get(field_name)).split(",")
        if len(row_list) > 1:
            tbl_change = 1
            for row in row_list:
                if row_list.index(row) == 0:
                    new_row = csv_row.__dict__
                    new_row[field_name] = row
                    new_tbl_rows.append(new_row.copy())
                else:
                    new_row = csv_row.__dict__
                    del new_row["name"]
                    del new_row["idx"]
                    new_row[field_name] = row
                    new_tbl_rows.append(new_row.copy())
        else:
            new_tbl_rows.append(csv_row.__dict__.copy())
    if tbl_change == 1:
        if new_tbl_rows:
            document.set(tbl_name, "")
            document.set(tbl_name, new_tbl_rows)


def get_country_code(country=None, all_caps=1, backend=True):
    """
    Returns the country code in ALL CAPS if all_caps=1 else in lower
    Also if backend is true it returns None for no country but would
    throw error is backend is false
    """
    ccode = frappe.get_value("Country", country, "code")
    if ccode:
        if all_caps == 1:
            ccode = ccode.upper()
        else:
            ccode = ccode.lower()
        return ccode
    else:
        message = f"For Country = {country} there is No Country Code defined"
        if backend == 1:
            print(message)
        else:
            frappe.msgprint(message)
        return None


def remove_html(html_text):
    """
    Cleans html tags from html text and return plain text
    """
    cleanr = re.compile(r'<(?!br).*?>')
    cleantext = cleanr.sub('', html_text)
    return cleantext


def check_system_manager(user):
    """
    Returns boolean for a system manager user
    """
    return 1 if "System Manager" in frappe.get_roles(user) else 0


def rebuild_tree(doctype, parent_field, group_field):
    """
    Rebuilds nested-set lft/rgt values for every row of `doctype` from one read,
    in memory. Only the rows whose lft/rgt changed are written, because the File
    tree is rebuilt every hour and a full rewrite locks every row (#22).
    """
    all_rows = frappe.db.sql(
        """SELECT name, lft, rgt, `{group_field}` AS group_flag, `{parent_field}` AS parent
        FROM `tab{doctype}`""".format(
            group_field=group_field, parent_field=parent_field, doctype=doctype,
        ),
        as_dict=1,
    )
    children_by_parent = {}
    current = {}
    for row in all_rows:
        current[row.name] = (row.lft, row.rgt)
        children_by_parent.setdefault(row.parent or "", []).append(row)

    updates = {}  # name -> (lft, rgt)

    def _rebuild_group(parent, left):
        right = left + 1
        siblings = sorted(children_by_parent.get(parent, []), key=lambda r: r.name)
        for row in siblings:
            if row.group_flag != 1:
                updates[row.name] = (right, right + 1)
                right += 2
        for row in siblings:
            if row.group_flag == 1:
                # The child returns its own rgt, so the next free number is one past it
                right = _rebuild_group(row.name, right) + 1
        updates[parent] = (left, right)
        return right

    lft = 1
    roots = sorted(children_by_parent.get("", []), key=lambda r: r.name)
    for r in roots:
        if r.group_flag == 1:
            lft = _rebuild_group(r.name, lft) + 1
        else:
            updates[r.name] = (lft, lft + 1)
            lft += 2

    changed = {name: lft_rgt for name, lft_rgt in updates.items() if current.get(name) != lft_rgt}
    _apply_batched_lft_rgt_updates(doctype, changed)


def _apply_batched_lft_rgt_updates(doctype, updates, chunk_size=500):
    """
    Writes {name: (lft, rgt)} in batches of `chunk_size` rows per UPDATE
    statement, using a CASE expression instead of one UPDATE per row.
    """
    names = list(updates.keys())
    for i in range(0, len(names), chunk_size):
        chunk = names[i:i + chunk_size]
        values = {}
        lft_whens = []
        rgt_whens = []
        name_placeholders = []
        for j, name in enumerate(chunk):
            lft, rgt = updates[name]
            values[f"name_{j}"] = name
            values[f"lft_{j}"] = lft
            values[f"rgt_{j}"] = rgt
            lft_whens.append(f"WHEN %(name_{j})s THEN %(lft_{j})s")
            rgt_whens.append(f"WHEN %(name_{j})s THEN %(rgt_{j})s")
            name_placeholders.append(f"%(name_{j})s")
        query = """UPDATE `tab{doctype}` SET
            lft = CASE name {lft_whens} END,
            rgt = CASE name {rgt_whens} END
            WHERE name IN ({name_list})""".format(
            doctype=doctype,
            lft_whens=" ".join(lft_whens),
            rgt_whens=" ".join(rgt_whens),
            name_list=", ".join(name_placeholders),
        )
        frappe.db.sql(query, values)


def apply_batched_field_update(doctype, fieldname, updates, chunk_size=500):
    """
    Writes {name: value} for a single field in batches of `chunk_size` rows
    per UPDATE statement (one CASE-based UPDATE per chunk), instead of one
    frappe.db.set_value() call per row. `fieldname` must be a fixed, hardcoded
    column name (interpolated into the query, not parameterized - identifiers
    can't be bind params), never user input.
    """
    names = list(updates.keys())
    for i in range(0, len(names), chunk_size):
        chunk = names[i:i + chunk_size]
        values = {}
        whens = []
        name_placeholders = []
        for j, name in enumerate(chunk):
            values[f"name_{j}"] = name
            values[f"val_{j}"] = updates[name]
            whens.append(f"WHEN %(name_{j})s THEN %(val_{j})s")
            name_placeholders.append(f"%(name_{j})s")
        query = """UPDATE `tab{doctype}` SET
            `{fieldname}` = CASE name {whens} END
            WHERE name IN ({name_list})""".format(
            doctype=doctype,
            fieldname=fieldname,
            whens=" ".join(whens),
            name_list=", ".join(name_placeholders),
        )
        frappe.db.sql(query, values)


def move_file_folder(file_name, old_folder, new_folder, is_folder=0):
    frappe.msgprint(f"File={file_name} OldFolder={old_folder} NewFolder={new_folder} IsFolder={is_folder}")


def get_folder_details(folder_name):
    return frappe.db.sql("""SELECT name, parent, parentfield, parenttype, idx, file_name, attached_to_doctype, rgt,
    lft, (rgt-lft) as diff,is_home_folder, is_folder, folder, is_private, attached_to_field
    FROM `tabFile` WHERE name = %(folder_name)s""", {"folder_name": folder_name}, as_dict=1)


def make_file_path(file_doc):
    if file_doc.is_private == 1:
        fpath = get_files_path(is_private=1)
    else:
        fpath = get_files_path()
    return fpath + '/' + file_doc.file_name


def get_email_id(email_id):
    if email_id:
        if email_id != "NA":
            return email_id
        else:
            return ""


def check_sales_taxes_integrity(document):
    template = frappe.get_doc(
        "Sales Taxes and Charges Template", document.taxes_and_charges)
    if len(template.taxes) != len(document.taxes):
        frappe.throw("Tax Template {} Data does not match with Document# {}'s Tax {}".
                     format(template.name, document.name, document.taxes_and_charges))
    if document.taxes:
        for tax in document.taxes:
            for temp in template.taxes:
                if tax.idx == temp.idx:
                    if tax.charge_type != temp.charge_type or tax.row_id != temp.row_id or tax.account_head != \
                            temp.account_head or tax.included_in_print_rate != temp.included_in_print_rate or tax.rate !=\
                            temp.rate:
                        frappe.throw(("Selected Tax {0}'s table does not match with tax table of Sales Order# {1}. Check "
                                      "Row # {2} or reload Taxes").format(document.taxes_and_charges, document.name,
                                                                          tax.idx))
    else:
        frappe.throw(
            "Empty Tax Table is not Allowed for Sales Invoice {0}".format(document.name))


def sanitize_dynamic_link(parenttype=None):
    """
    Deletes the Dynamic Link rows of Address or Contact whose parent no longer exists.
    Runs daily (hooks.py) as one DELETE per parenttype, not on each save (#20).
    """
    parenttypes = ("Address", "Contact")
    if parenttype:
        parenttypes = [ptype for ptype in parenttypes if ptype == parenttype]
    for ptype in parenttypes:
        # ptype comes only from the fixed tuple above, so the table name is safe
        frappe.db.sql(f"""DELETE dl FROM `tabDynamic Link` dl
            LEFT JOIN `tab{ptype}` p ON p.name = dl.parent
            WHERE dl.parenttype = %(ptype)s AND p.name IS NULL""", {"ptype": ptype})
    frappe.db.commit()


def check_dynamic_link(parenttype, parent, link_doctype, link_name):
    if not frappe.db.exists("Dynamic Link", {"docstatus": 0, "parenttype": parenttype,
            "parent": parent, "link_doctype": link_doctype, "link_name": link_name}):
        frappe.throw("{} {} does not belong to {} {}".format(
            parenttype, parent, link_doctype, link_name))


def replace_java_chars(string):
    replace_dict = {
        "false": "False",
        "true": "True",
        "&&": " and ",
        "||": " or ",
        "&gt;": ">",
        "&lt;": "<"
    }
    for k, v in replace_dict.items():
        string = string.replace(k, v)
    return string


def fn_check_digit(id_without_check):
    # This code generates the checkdigit for a given string
    # allowable characters within identifier
    valid_chars = "0123456789ABCDEFGHJKLMNPQRSTUVYWXZ"

    # remove leading or trailing whitespace, convert to uppercase
    id_without_checkdigit = id_without_check.strip().upper()

    # this will be a running total
    sum = 0

    # loop through digits from right to left
    for n, char in enumerate(reversed(id_without_checkdigit)):

        if not valid_chars.count(char):
            frappe.throw(
                'Invalid Character has been used for Item Code check Attributes')

        # our "digit" is calculated using ASCII value - 48
        digit = ord(char) - 48

        # weight will be the current digit's contribution to
        # the running total
        weight = None
        if (n % 2 == 0):

            # for alternating digits starting with the rightmost, we
            # use our formula this is the same as multiplying x 2 &
            # adding digits together for values 0 to 9.  Using the
            # following formula allows us to gracefully calculate a
            # weight for non-numeric "digits" as well (from their
            # ASCII value - 48).
            weight = (2 * digit) - int((digit / 5)) * 9
        else:
            # even-positioned digits just contribute their ascii
            # value minus 48
            weight = digit

        # keep a running total of weights
        sum += weight

    # avoid sum less than 10 (if characters below "0" allowed,
    # this could happen)
    sum = abs(sum) + 10

    # check digit is amount needed to reach next number
    # divisible by ten. Return an integer
    return int((10 - (sum % 10)) % 10)


def fn_next_string(doc, s):
    # This function would increase the serial number by One following the
    # alpha-numeric rules as well
    if len(s) == 0:
        return '1'
    head = s[0:-1]
    tail = s[-1]
    if tail == 'Z':
        return fn_next_string(doc, head) + '0'
    if tail == '9':
        return head+'A'
    if tail == 'H':
        return head+'J'
    if tail == 'N':
        return head+'P'
    return head + chr(ord(tail)+1)
