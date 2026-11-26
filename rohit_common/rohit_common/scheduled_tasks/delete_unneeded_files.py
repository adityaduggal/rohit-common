# -*- coding: utf-8 -*-
# Copyright (c) 2020, Rohit Industries Group Pvt Ltd. and contributors
# For license information, please see license.txt

# This Scheduled Tasks Would check all files marked for Deletion and Delete them.
# It would also check the files which are attached to some doctypes which need to be deleted as per deletion policy

from __future__ import unicode_literals
import time
import frappe
from frappe.utils import add_days, date_diff, now_datetime, nowdate
from ...utils.rohit_common_utils import rebuild_tree, apply_batched_field_update
from rohit_common.core.file import check_file_availability, delete_file_dt, check_and_move_file, correct_file_name_url
from rohit_common.core.file import is_public_doctype
from rohit_common.utils.file_rules import (
    evaluate_condition, get_deletion_rules, get_folder_rule, get_matching_rule, get_rule_label)


def execute():
    st_time = time.time()
    # Check and delete files without File Name and File URL
    print("Deleting Files without File Name and File URL")
    delete_files = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_name IS NULL
    AND file_url IS NULL""", as_dict=1)
    for files in delete_files:
        fd = frappe.get_doc("File", files.name)
        delete_file_dt(fd)
    print(f"Total Files Deleted due to no File Name and File URL {len(delete_files)}")
    print("Converting the Incorrect File Names and File URL for Files")
    incorrect_file_name = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_name IS NULL
    AND is_folder=0""", as_dict=1)
    for file in incorrect_file_name:
        fd = frappe.get_doc("File", file.name)
        correct_file_name_url(fd)
    print(f"Total Files Corrected with File Names {len(incorrect_file_name)}")
    null_file_url = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_url IS NULL
    AND is_folder=0""", as_dict=1)
    for file in null_file_url:
        fd = frappe.get_doc("File", file.name)
        correct_file_name_url(fd)
    frappe.db.commit()
    print(f"Total Files Corrected with NULL File URL {len(null_file_url)}")
    print(f"Checking the Files with http URL and Trying to Correct it")
    http_file_url = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_url LIKE 'http%'
    AND is_folder=0""", as_dict=1)
    for file in http_file_url:
        fd = frappe.get_doc("File", file.name)
        correct_file_name_url(fd)
    print(f"Total Files Corrected with http in File URL {len(http_file_url)}")
    frappe.db.commit()
    print("Checking for Archive Folders and Making All Files Under them Archive Files")
    time.sleep(2)
    arch_folders = frappe.db.sql("""SELECT name, lft, rgt FROM `tabFile` WHERE is_folder=1
    AND important_document_for_archive=1 AND is_home_folder=0 AND is_attachments_folder=0""", as_dict=1)
    # Single query for all descendant files across every archive folder's lft/rgt range,
    # instead of one SELECT per archive folder (N+1). DISTINCT guards against a file being
    # picked up twice if one archive folder is nested inside another.
    files_to_archive = []
    if arch_folders:
        range_conditions = " OR ".join(
            "(f.rgt <= %(rgt_{i})s AND f.lft >= %(lft_{i})s)".format(i=i) for i in range(len(arch_folders))
        )
        range_values = {}
        for i, folder in enumerate(arch_folders):
            range_values[f"rgt_{i}"] = folder.rgt
            range_values[f"lft_{i}"] = folder.lft
        files_to_archive = frappe.db.sql(
            f"""SELECT DISTINCT f.name, f.file_name FROM `tabFile` f
            WHERE f.important_document_for_archive = 0 AND ({range_conditions})""",
            range_values, as_dict=1,
        )
    for file in files_to_archive:
        print(f"{file.name} with File Name={file.file_name} is being made Archive File")
        fd = frappe.get_doc("File", file.name)
        fd.important_document_for_archive = 1
        fd.save()
    frappe.db.commit()
    print("Checking for Files Marked to Delete")
    time.sleep(1)
    marked = 0
    files_marked_to_delete = frappe.db.sql("""SELECT name, file_name, file_url, attached_to_doctype, attached_to_name
    FROM `tabFile` WHERE mark_for_deletion = 1""", as_dict=1)
    for file in files_marked_to_delete:
        marked += 1
        fd = frappe.get_doc("File", file.name)
        comment = f"Removed {file.name} as it was Marked for Deletion"
        delete_file_dt(fd, comment=comment)
        if marked % 500 == 0 and marked > 0:
            frappe.db.commit()
            print(f"Committing Changes after {marked} files Marked for Delete Deleted.")
    frappe.db.commit()
    mark_time = int(time.time() - st_time)

    # Now delete the files as the File Attachment Rules say
    print("Checking for Auto Deletion of Files")
    time.sleep(1)
    tot_auto_delete = delete_by_attachment_rules()
    del_time = int(time.time() - st_time)

    # Lastly Check all files in DB which are not Marked as Available on Server and Delete those files
    # Also note that if File is Public It would need to be converted into Private if Available and If attached to
    # Doctype where Public Files are not allowed
    print("Check for File Availability and Updating the Same")
    avail_count = 0
    non_validated_files = frappe.db.sql("""SELECT name, attached_to_doctype, attached_to_name FROM `tabFile`
    WHERE file_available_on_server = 0 AND is_folder=0""", as_dict=1)
    print(f"Total Non Available Files = {len(non_validated_files)}")
    time.sleep(1)
    non_avail_dt = 0

    # Pre-fetch existence of every referenced (attached_to_doctype, attached_to_name) in one
    # query per doctype, instead of a frappe.db.exists() call per file inside the loop below.
    names_by_doctype = {}
    for file in non_validated_files:
        if file.attached_to_doctype and file.attached_to_name:
            names_by_doctype.setdefault(file.attached_to_doctype, set()).add(file.attached_to_name)
    existing_refs_by_doctype = {}
    for doctype, names in names_by_doctype.items():
        existing_refs_by_doctype[doctype] = set(
            frappe.get_all(doctype, filters=[["name", "in", list(names)]], pluck="name")
        )

    def ref_doc_exists(doctype, name):
        return name in existing_refs_by_doctype.get(doctype, set())

    for file in non_validated_files:
        avail_count += 1
        dont_save = 0
        # print(f"Checking {file.name}")
        fd = frappe.get_doc("File", file.name)
        file_available = check_file_availability(fd)
        if file_available == 1:
            # File is available and now check if its public and attached to DT where Public Files are not allowed
            # Then change the file to private and also mark as available
            if fd.is_private != 1:
                if fd.attached_to_doctype:
                    try:
                        pub_allowed = is_public_doctype(fd)
                    except Exception:
                        frappe.log_error(frappe.get_traceback(), f"Public File Check Failed: {fd.name}")
                        continue
                    if not pub_allowed:
                        fd.file_available_on_server = 1
                        fd.is_private = 1
            if fd.attached_to_name:
                if not ref_doc_exists(fd.attached_to_doctype, fd.attached_to_name):
                    non_avail_dt += 1
                    dont_save = 1
                    delete_file_dt(fd, ref_doc_exists=0)
                    print(f"Deleting {fd.name} since Attached to Non-Existent Document")
            else:
                fd.file_available_on_server = 1
            if dont_save != 1:
                fd.save()
        elif file_available == 2:
            check_and_move_file(fd)
        else:
            file_exists = 0
            if fd.attached_to_doctype:
                file_exists = 1 if ref_doc_exists(fd.attached_to_doctype, fd.attached_to_name) else 0
            comment = f"File Removed Since Not Available on Server"
            delete_file_dt(fd, comment=comment, ref_doc_exists=file_exists)
        if avail_count % 500 == 0 and avail_count > 0:
            frappe.db.commit()
            print(f"Committing Changes after {avail_count} files made available Time Elapsed "
                  f"{int(time.time() - st_time)} seconds")
    avail_time = int(time.time() - st_time)

    tot_time = int(time.time() - st_time)
    print(f"Total Marked Files Deleted = {len(files_marked_to_delete)}")
    print(f"Total Time Taken for Marked Files Deletion = {mark_time} seconds")
    print(f"Total Auto Files Deleted = {tot_auto_delete}")
    print(f"Total Time Taken for Auto Deletion of Files {del_time - mark_time} seconds")
    print(f"Total No of Files Made Available = {avail_count}")
    print(f"Total No of Files Attached to Unavailable Documents = {non_avail_dt}")
    print(f"Total Time Take for Making Files Available = {avail_time - mark_time} seconds")
    print(f"Total Time Taken {tot_time} seconds")


def delete_by_attachment_rules():
    """Deletes old files as the File Attachment Rules say, and returns the number of files."""
    rules = get_deletion_rules()
    return delete_attached_files(rules) + delete_folder_files(rules)


def delete_attached_files(rules):
    min_days_by_doctype = {}
    for rule in rules:
        if rule.apply_to != "Folder":
            days = min_days_by_doctype.get(rule.document_type, rule.delete_after_days)
            min_days_by_doctype[rule.document_type] = min(days, rule.delete_after_days)
    deleted = 0
    for doctype, min_days in min_days_by_doctype.items():
        files_by_parent = {}
        for file in get_old_files(min_days, {"attached_to_doctype": doctype,
                "attached_to_name": ["is", "set"]}):
            files_by_parent.setdefault(file.attached_to_name, []).append(file)
        for parent_name, files in files_by_parent.items():
            deleted += delete_safely(f"{doctype} {parent_name}",
                delete_files_of_document, doctype, parent_name, files)
    return deleted


def delete_folder_files(rules):
    """Files with no linked document follow the rule of their folder."""
    files = {}
    for rule in rules:
        if rule.apply_to == "Folder":
            # LIKE can also match other folders. get_folder_rule decides for each file.
            for file in get_old_files(rule.delete_after_days, {
                    "attached_to_doctype": ["is", "not set"], "folder": ["like", rule.folder + "%"]}):
                files[file.name] = file
    return sum(delete_safely(f"File {name}", delete_file_of_folder, name) for name in files)


def get_old_files(days, filters):
    filters.update({"is_folder": 0, "important_document_for_archive": 0,
        "creation": ["<=", add_days(now_datetime(), -days)]})
    return frappe.get_all("File", filters=filters, fields=["name", "attached_to_name", "creation"])


def delete_safely(label, method, *args):
    try:
        deleted = method(*args)
        if deleted:
            frappe.db.commit()
        return deleted
    except Exception:
        # Keep the files if the rule cannot be checked, and go on with the next ones
        frappe.db.rollback()
        frappe.log_error(frappe.get_traceback(), f"Rule Deletion of Files Failed: {label}"[:140])
        return 0


def delete_files_of_document(doctype, name, files):
    parent = frappe.get_doc(doctype, name)
    rule = get_matching_rule(parent)
    if not is_due_for_deletion(rule, parent):
        return 0
    old_enough = [file for file in files if date_diff(nowdate(), file.creation) >= rule.delete_after_days]
    for file in old_enough:
        delete_by_rule(frappe.get_doc("File", file.name), rule)
    return len(old_enough)


def delete_file_of_folder(name):
    file_doc = frappe.get_doc("File", name)
    rule = get_folder_rule(file_doc)
    if not is_due_for_deletion(rule, file_doc):
        return 0
    if date_diff(nowdate(), file_doc.creation) < rule.delete_after_days:
        return 0
    delete_by_rule(file_doc, rule)
    return 1


def is_due_for_deletion(rule, subject):
    if not (rule and rule.delete_after_days):
        return False
    return not rule.deletion_condition or evaluate_condition(rule, "deletion_condition", subject)


def delete_by_rule(file_doc, rule):
    comment = (f"Removed {file_doc.name} by File Attachment Rule {get_rule_label(rule)} to Delete "
        f"After {rule.delete_after_days} Days")
    delete_file_dt(file_doc, comment=comment)


def check_correct_folders():
    st_time = time.time()
    rebuild_tree(doctype="File", parent_field="folder", group_field="is_folder")
    frappe.db.commit()
    tr_time = time.time()
    folders = frappe.db.sql("""SELECT name, folder, file_size, lft, rgt, important_document_for_archive
        FROM `tabFile` WHERE is_folder=1 ORDER BY lft DESC, rgt DESC""", as_dict=1)

    # important_document_for_archive is already selected for every folder above, so the parent's
    # flag can be looked up from this same result set instead of a frappe.get_doc() per folder.
    folder_archive_map = {f.name: f.important_document_for_archive for f in folders}

    # Single aggregate query replaces the previous per-folder SQL query. Preserves the original
    # DISTINCT (file_name, file_size, folder) de-duplication semantics before summing.
    folder_size_rows = frappe.db.sql("""SELECT folder, SUM(file_size) AS total_size FROM (
        SELECT DISTINCT file_name, file_size, folder FROM `tabFile` WHERE folder IS NOT NULL
    ) distinct_files GROUP BY folder""", as_dict=1)
    folder_size_map = {row.folder: (row.total_size or 0) for row in folder_size_rows}

    # Collect updates in memory and write them in batched CASE-based UPDATEs
    # below, instead of one frappe.db.set_value() call per folder. Each walk also
    # updates its map, so a change reaches every level in one run, and a run with
    # nothing to change writes nothing (#22).
    archive_updates = {}
    for fd in reversed(folders):  # parents first
        if fd.folder and folder_archive_map.get(fd.folder) == 1 and fd.important_document_for_archive != 1:
            archive_updates[fd.name] = 1
            folder_archive_map[fd.name] = 1
    size_updates = {}
    for fd in folders:  # children first
        fd_size = folder_size_map.get(fd.name, 0)
        if fd_size != fd.file_size:
            size_updates[fd.name] = fd_size
            if fd.folder:
                # The parent's total counted this folder's old size
                folder_size_map[fd.folder] = folder_size_map.get(fd.folder, 0) + fd_size - (fd.file_size or 0)
            print(f"Updating Folder: {fd.name} with Actual File Size = {fd_size} old size {fd.file_size}")
    apply_batched_field_update("File", "important_document_for_archive", archive_updates)
    apply_batched_field_update("File", "file_size", size_updates)
    print(f"Time Taken for Tree Rebuild = {int(tr_time - st_time)} seconds")
    print(f"Total Time Taken For Tree Build and File Size Checking = {int(time.time() - st_time)} seconds")
