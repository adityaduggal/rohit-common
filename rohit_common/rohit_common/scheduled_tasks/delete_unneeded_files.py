# -*- coding: utf-8 -*-
# Copyright (c) 2020, Rohit Industries Group Pvt Ltd. and contributors
# For license information, please see license.txt

# This Scheduled Tasks Would check all files marked for Deletion and Delete them.
# It would also check the files which are attached to some doctypes which need to be deleted as per deletion policy

from __future__ import unicode_literals
import time
import frappe
from ...utils.rohit_common_utils import rebuild_tree, apply_batched_field_update
from rohit_common.core.file import check_file_availability, delete_file_dt, check_and_move_file, correct_file_name_url
from rohit_common.core.file import is_public_doctype

COMMIT_EVERY = 500


def execute():
    """Weekly: repairs File records, applies the archive and deletion marks, checks the disk."""
    start = time.time()
    for step in (repair_incomplete_files, archive_files_in_archive_folders, delete_marked_files,
            check_unavailable_files):
        step()
        frappe.db.commit()
        print(f"{step.__name__} done after {int(time.time() - start)} seconds")


def repair_incomplete_files():
    """Deletes Files with no name and no URL, and repairs a missing name or URL, or an http URL."""
    for name in get_file_names("file_name IS NULL AND file_url IS NULL"):
        delete_file_dt(frappe.get_doc("File", name))
    for condition in ("file_name IS NULL", "file_url IS NULL", "file_url LIKE 'http%'"):
        names = get_file_names(f"{condition} AND is_folder = 0")
        for name in names:
            correct_file_name_url(frappe.get_doc("File", name))
        print(f"Corrected {len(names)} Files with {condition}")


def get_file_names(condition):
    """`condition` is a fixed SQL text of this module."""
    return [row[0] for row in frappe.db.sql(f"SELECT name FROM `tabFile` WHERE {condition}")]


def archive_files_in_archive_folders():
    """Marks all Files below an archive folder. A File that is marked for deletion is skipped."""
    folders = frappe.db.sql("""SELECT lft, rgt FROM `tabFile` WHERE is_folder=1
        AND important_document_for_archive=1 AND is_home_folder=0 AND is_attachments_folder=0""",
        as_dict=1)
    if not folders:
        return
    ranges, values = [], {}
    for i, folder in enumerate(folders):
        ranges.append(f"(rgt <= %(rgt_{i})s AND lft >= %(lft_{i})s)")
        values.update({f"rgt_{i}": folder.rgt, f"lft_{i}": folder.lft})
    names = frappe.db.sql("""SELECT name FROM `tabFile` WHERE important_document_for_archive = 0
        AND IFNULL(mark_for_deletion, 0) = 0 AND ({})""".format(" OR ".join(ranges)), values)
    apply_batched_field_update("File", "important_document_for_archive", {row[0]: 1 for row in names})
    print(f"Made {len(names)} Files archive files")


def delete_marked_files():
    names = get_file_names("mark_for_deletion = 1")
    for count, name in enumerate(names, 1):
        delete_file_dt(frappe.get_doc("File", name),
            comment=f"Removed {name} as it was Marked for Deletion")
        commit_batch(count)
    print(f"Checked {len(names)} Files marked for deletion")


def check_unavailable_files():
    """
    Checks the Files that are not marked as available on the server. It marks the files that
    are on disk, repairs the files in the wrong folder and deletes the others.
    """
    files = frappe.db.sql("""SELECT name, attached_to_doctype, attached_to_name FROM `tabFile`
        WHERE file_available_on_server = 0 AND is_folder=0""", as_dict=1)
    print(f"Total Non Available Files = {len(files)}")
    existing = get_existing_documents(files)
    for count, file in enumerate(files, 1):
        fd = frappe.get_doc("File", file.name)
        has_document = (fd.attached_to_doctype, fd.attached_to_name) in existing
        available = check_file_availability(fd)
        if available == 1:
            mark_available(fd, has_document)
        elif available == 2:
            check_and_move_file(fd)
        else:
            delete_file_dt(fd, comment="File Removed Since Not Available on Server",
                ref_doc_exists=int(has_document))
        commit_batch(count)


def get_existing_documents(files):
    """{(doctype, name)} of the attached documents that exist, with one query for each DocType."""
    names_by_doctype = {}
    for file in files:
        if file.attached_to_doctype and file.attached_to_name:
            names_by_doctype.setdefault(file.attached_to_doctype, set()).add(file.attached_to_name)
    return {(doctype, name) for doctype, names in names_by_doctype.items()
        for name in frappe.get_all(doctype, filters=[["name", "in", list(names)]], pluck="name")}


def mark_available(fd, has_document):
    """
    A File of a document that does not exist is deleted. A public File of a document that
    cannot have public files becomes private.
    """
    if fd.attached_to_name and not has_document:
        delete_file_dt(fd, ref_doc_exists=0)
        print(f"Deleting {fd.name} since Attached to Non-Existent Document")
        return
    if fd.is_private != 1 and fd.attached_to_doctype:
        try:
            public_allowed = is_public_doctype(fd)
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"Public File Check Failed: {fd.name}")
            return
        if not public_allowed:
            fd.is_private = 1
    fd.save()


def commit_batch(count):
    if count % COMMIT_EVERY == 0:
        frappe.db.commit()
        print(f"Committed after {count} Files")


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
