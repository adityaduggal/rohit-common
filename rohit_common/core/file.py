# Copyright (c) 2022 Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
# -*- coding: utf-8 -*-

from __future__ import unicode_literals
import os
import frappe
from frappe import _
from shutil import copyfile, move
from frappe.share import get_share_name
from frappe.utils import get_site_base_path, cstr
from frappe.core.doctype.file.file import File, get_content_hash
from rohit_common.utils.rohit_common_utils import check_system_manager
from rohit_common.utils.file_checks import check_upload
from rohit_common.utils.file_rules import get_attached_rule, get_file_rule, get_folder_rule, get_rule_label, get_rule_link
from rohit_common.utils.guide_utils import guide_link
from pathlib import Path


def custom_file_permissions(doc, ptype=None, user=None):
    """
    This would resolve the problem when a private file is not attached to any doctype
    then its allowed if shared or if the person is owner or system manager AND
    Administrator has full access
    """
    has_access = False
    user = user or frappe.session.user
    # Cheap checks first: roles are cached, so most calls need no query.
    if ptype != "create" and (not doc.is_private or doc.owner in [user, "Guest"]
        or user == "Administrator" or check_system_manager(user) == 1):
        return True
    shd_name = get_share_name(doctype=doc.doctype, name=doc.name, user=user, everyone=0)
    if shd_name:
        shd = frappe.db.get_value("DocShare", shd_name, ["write", "share", "submit"], as_dict=1)
        if shd.write or shd.share or shd.submit:
            has_access = "write"
        else:
            has_access = "read"
    elif ptype == "create":
        has_access = frappe.has_permission("File", "create", user=user)
    elif doc.attached_to_doctype and doc.attached_to_name:
        attached_to_doctype = doc.attached_to_doctype
        attached_to_name = doc.attached_to_name
        try:
            ref_doc = frappe.get_doc(attached_to_doctype, attached_to_name)

            if ptype in ["write", "create", "delete"]:
                has_access = frappe.has_permission(attached_to_doctype, "write", doc=ref_doc, user=user)

                if ptype == "delete" and not has_access:
                    frappe.throw(
                        _("Cannot delete file as it belongs to {0} for which you do not have permissions").format(
                            frappe.get_desk_link(doc.attached_to_doctype, doc.attached_to_name)),
                        frappe.PermissionError,
                    )
            else:
                has_access = frappe.has_permission(attached_to_doctype, "read", doc=ref_doc, user=user)
        except frappe.DoesNotExistError:
            # if parent doc is not created before file is created
            # we cannot check its permission so we will use file's permission
            pass

    return has_access


@frappe.whitelist()
def get_files_by_search_text(text):
    """
    This function seems similar to the one by frappe but here is a big difference
    Here if you do add a field in customized form view to the search then you can
    search the files by that fields as well so here the docname of the attached field
    when entered in the customize form view in search fields wee can easily
    search the files.
    """
    file_meta = frappe.get_meta(doctype="File")
    search_flds = file_meta.get_search_fields()
    std_flds = ["name", "file_name", "file_url", "modified"]
    if not text:
        return []
    text = "%" + cstr(text).lower() + "%"
    for fld in search_flds:
        if fld not in std_flds:
            std_flds.append(fld)
    or_filters = []
    for fld in search_flds:
        or_filters.append([f"{fld}", "LIKE", f"{text}"])
    fl_lst = frappe.db.get_list(doctype="File", fields=search_flds,
                                filters={"is_folder": 0},
                                or_filters=or_filters, order_by="modified")
    return fl_lst

def on_trash(doc, method):
    if doc.important_document_for_archive == 1:
        frappe.throw(f"{doc.name} is Checked for Archive hence Cannot be Deleted")


def before_insert(doc, method):
    validate_folder(doc)
    try:
        # The rule check comes first: check_public_allowed moves files, and a later error
        # would leave the moved file with the old URL
        rule = check_attachment_rule(doc)
        check_public_allowed(doc, rule)
    except Exception:
        keep_shared_content(doc)
        raise


def keep_shared_content(doc):
    """
    The rollback of a rejected File deletes its file from disk. Frappe does not see other
    Files with the same content here, because the new File has no name yet.
    """
    observers = getattr(frappe.local, "rollback_observers", [])
    if doc.file_url and doc in observers and frappe.db.exists("File", {"file_url": doc.file_url}):
        observers.remove(doc)


def check_attachment_rule(doc):
    """Checks a new File against its File Attachment Rule, and returns the rule."""
    if doc.is_folder:
        return None
    rule, subject = get_file_rule(doc)
    if rule:
        is_private = is_private_file(doc) or wants_private_conversion(doc)
        check_upload(doc, get_file_name(doc), rule, subject, is_private)
    return rule


def check_moved_file(doc):
    """A File with no linked document must meet the rule of the folder that it moves to."""
    if doc.is_new() or doc.is_folder or doc.attached_to_doctype or not doc.has_value_changed("folder"):
        return
    rule = get_folder_rule(doc)
    if not rule:
        return
    if not (doc.is_private or rule.allow_public):
        frappe.throw(
            _("{0}: {1} does not allow public files.").format(doc.file_name, get_rule_link(rule))
            + guide_link("public-files"), title=_("Public File Not Allowed"))
    check_upload(doc, doc.file_name, rule, get_file_rule(doc)[1], doc.is_private)


def validate(doc, method):
    if doc.mark_for_deletion == 1 and doc.important_document_for_archive == 1:
        frappe.throw(f"{doc.name} Cannot be Marked for Deletion as its an Important Document")
    check_moved_file(doc)
    check_and_move_file(doc)
    get_size(doc)
    folder_related_jobs(doc)


def folder_related_jobs(doc):
    fd_doc = frappe.get_doc('File', doc.folder)
    if fd_doc.important_document_for_archive == 1:
        doc.important_document_for_archive = 1
    if fd_doc.mark_for_deletion == 1:
        doc.mark_for_deletion = 1



def validate_folder(doc):
    # If the folder is empty then it would send to attachments folder
    home_folder = frappe.db.get_value("File", {"is_home_folder": 1})
    att_folder = frappe.db.get_value("File", {"is_attachments_folder": 1})
    if not doc.is_home_folder and (doc.folder == home_folder or not doc.folder) and not doc.flags.ignore_folder_validate:
        doc.folder = att_folder


def check_and_move_file(doc):
    # Check if public file then if its in private folder then move from Private folder if the Public File is allowed
    # If its a private file but available in Public Folder then copy the file to Private Folder
    in_private = 0
    in_public = 0
    file_available = check_file_availability(doc)
    if doc.is_private != 1 and file_available == 2:
        file_url = "/private/files/" + doc.file_name
        old_full_path = get_site_base_path() + "/public" + doc.file_url
        full_file_path = get_site_base_path() + file_url
        if doc.attached_to_doctype:
            # Check if the Doctype is Allowed for Public Attachments if allowed then move the file to Public
            # Also make sure that file is not attached to another file if so all are public then move otherwise copy
            if is_public_doctype(doc):
                other_files = get_other_files_by_name(doc)
                # frappe.msgprint(f"Same File Name attached to {str(len(other_files))} more files")
                for file in other_files:
                    if file.is_private == 1:
                        # File exists in both Private and Public
                        in_private = 1
                        break
                if in_private == 1:
                    # Copy the file from Private to Public
                    copyfile(old_full_path, full_file_path)
                    frappe.msgprint(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
                    print(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
                else:
                    # Move the file from Private to Public since all files are Public
                    move(full_file_path, old_full_path)
                    frappe.msgprint(f"Would Move the File From {full_file_path} to {old_full_path}")
                    print(f"Would Move the File From {full_file_path} to {old_full_path}")
            else:
                # Doctype is not allowed to have public files so make it Private
                frappe.msgprint(f"Convert {doc.name} from Public to Private via DB Call")
                print(f"Convert {doc.name} from Public to Private via DB Call")
                change_file_path(doc)
        else:
            # File attahcment not attached to any doctype so if its not there in any private file move else copy
            other_files = get_other_files_by_name(doc)
            for file in other_files:
                if file.is_private == 1:
                    # File exists in both private and public
                    in_private = 1
                    break
            if in_private == 1:
                # Copy the file from Private to Public
                copyfile(full_file_path, old_full_path)
                frappe.msgprint(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
                print(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
            else:
                # Move the file from Private to Public since all files are Public
                move(full_file_path, old_full_path)
                frappe.msgprint(f"Would Move the File From {full_file_path} to {old_full_path}")
                print(f"Would Move the File From {full_file_path} to {old_full_path}")
    elif doc.is_private == 1 and file_available == 2:
        file_url = "/public/files/" + doc.file_name
        old_full_path = get_site_base_path() + doc.file_url
        full_file_path = get_site_base_path() + file_url
        other_files = get_other_files_by_name(doc)
        for file in other_files:
            if file.is_private == 0:
                in_public = 1
                break
        if in_public == 1:
            copyfile(old_full_path, full_file_path)
            frappe.msgprint(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
            print(f"Copying file {doc.file_name} from {old_full_path} to {full_file_path}")
        else:
            move(full_file_path, old_full_path)
            frappe.msgprint(f"Would Move the File From {full_file_path} to {old_full_path}")
            print(f"Would Move the File From {full_file_path} to {old_full_path}")


def get_other_files_by_name(doc):
    return frappe.db.sql("""SELECT name, is_private FROM `tabFile`
        WHERE file_name = %(file_name)s AND name != %(name)s""",
        {"file_name": doc.file_name, "name": doc.name}, as_dict=1)


def get_file_name(doc):
    """Frappe sets file_name from file_url only in validate, after before_insert runs."""
    if doc.file_name:
        return doc.file_name
    if doc.file_url:
        return doc.file_url.split("/")[-1]
    return None


def check_public_allowed(doc, rule=None):
    # Public files need a File Attachment Rule that allows them, and a role of that rule.
    # Anything else must be private. A folder has no content, so any user can create one.
    if doc.is_folder:
        return
    doc_allowed, role_allowed = get_public_allowed(doc, rule)
    if doc_allowed == 1 and role_allowed == 1:
        return
    if not rule:
        reason = "no File Attachment Rule allows public files here"
    elif doc_allowed != 1:
        reason = f"{get_rule_label(rule)} does not allow public files"
    else:
        reason = f"{frappe.session.user} has no role for public files in {get_rule_label(rule)}"
    convert_to_private(doc, reason)


def convert_to_private(doc, reason):
    """
    A public file is never made private silently: the caller must confirm with
    convert_to_private=1 (form data or doc.flags). The URL changes only when the file is
    moved with it, else the link would point to a file that does not exist.
    """
    file_name = get_file_name(doc)
    if not file_name:
        return
    if not wants_private_conversion(doc):
        frappe.throw(
            _("{0}: {1}. Attach it again as a private file or confirm to convert it to private.").format(
                file_name, reason) + guide_link("public-files"), title=_("Public File Not Allowed"))
    doc.is_private = 1
    if not doc.file_url or doc.file_url.startswith("/private/"):
        return
    move_stored_file_to_private(doc, file_name)


def move_stored_file_to_private(doc, file_name):
    public_path = get_site_base_path() + "/public" + doc.file_url
    private_url = "/private/files/" + file_name
    if not doc.file_url.startswith("/files/") or not os.path.exists(public_path):
        frappe.throw(_("File {0} is not in the public files folder, so it cannot become private").format(
            file_name))
    if check_other_files_with_same_file(doc):
        frappe.throw(_("File {0} is used by another File, so it cannot be moved to private").format(
            file_name))
    move(public_path, get_site_base_path() + private_url)
    doc.file_url = private_url


def wants_private_conversion(doc):
    return bool(doc.flags.convert_to_private or frappe.form_dict.get("convert_to_private"))


def is_private_file(doc):
    # is_private is derived from file_url only later, in Frappe's validate
    return doc.is_private == 1 or (doc.file_url or "").startswith("/private/")


def is_public_doctype(doc):
    """True if the document of an attached File may have public files."""
    rule = get_attached_rule(doc.attached_to_doctype, doc.attached_to_name)[0]
    return bool(rule and rule.allow_public)


def get_public_allowed(doc, rule=None):
    """Returns (doc_allowed, role_allowed) as 0 or 1."""
    if is_private_file(doc):
        return 1, 1
    if not rule:
        return 0, 0
    user_roles = frappe.get_roles(frappe.session.user)
    role_allowed = int(any(row.role in user_roles for row in rule.roles))
    return int(bool(rule.allow_public)), role_allowed


def get_size(doc):
    file_path = get_file_path_from_doc(doc)
    if doc.file_available_on_server == 1:
        if Path(file_path).stat().st_size != doc.file_size:
            doc.file_size = Path(file_path).stat().st_size
    '''
    doc.flags.ignore_permissions = True
    if doc.is_folder == 1:
        files = frappe.db.sql("""SELECT name, size FROM `tabFile` WHERE lft > %s
        AND rgt < %s""" % (doc.lft, doc.rgt), as_dict=1)
        print(files)
    '''


def check_file_name(file_doc):
    disallowed_chars = ["'", '"']
    for d in disallowed_chars:
        if d in file_doc.file_name:
            frappe.throw(f"Illegal Character in File Name {file_doc.file_name}. "
                         "Please change and remove the illegal character from the file name to Proceed.")


def check_file_availability(file_doc, backend=0):
    # Validate File available on Server
    full_path = get_file_path_from_doc(file_doc)
    if file_doc.is_folder != 1:
        if os.path.exists(full_path):
            file_doc.file_available_on_server = 1
            if backend == 1:
                print(f"{file_doc.name} is Available on Server and Status Updated")
            return 1
        else:
            # File is not existing check if its in Private Folder with same name and content hash then change the
            # link for the link and update
            if file_doc.is_private != 1:
                if file_doc.file_name:
                    new_file_url = "/private/files/" + file_doc.file_name
                    full_path = get_site_base_path() + new_file_url
                    if os.path.exists(full_path):
                        # Check the content hash
                        with open(full_path, "rb") as f:
                            new_hash = get_content_hash(f.read())
                            if new_hash == file_doc.content_hash:
                                print(f"File {file_doc.name} Found in Private Files hence Changing")
                                return 2
                            else:
                                file_doc.file_available_on_server = 0
                                if backend == 0:
                                    frappe.msgprint(f"{file_doc.file_name} is Not Available as Hash Not Matched")
                                else:
                                    print(f"{file_doc.file_name} is Not Available as Hash Not Matched")
                                    return 0
                    else:
                        file_doc.file_available_on_server = 0
                        return 0
            else:
                if file_doc.file_name:
                    new_file_url = "/public/files/" + file_doc.file_name
                    full_path = get_site_base_path() + new_file_url
                    if os.path.exists(full_path):
                        # Check the content hash
                        with open(full_path, "rb") as f:
                            new_hash = get_content_hash(f.read())
                            if new_hash == file_doc.content_hash:
                                print(f"File {file_doc.name} Found in Public Files hence Changing")
                                return 2
                            else:
                                file_doc.file_available_on_server = 0
                                if backend == 0:
                                    frappe.msgprint(f"{file_doc.file_name} is Not Available as Has Not Matched")
                                else:
                                    print(f"{file_doc.file_name} is Not Available as Has Not Matched")
                                    return 0
                    else:
                        file_doc.file_available_on_server = 0
                        return 0


def get_file_path_from_doc(file_doc):
    file_in_private = 0
    if file_doc.file_url:
        if "http" in file_doc.file_url:
            file_name = (file_doc.file_url).rsplit("/", 1)[-1]
            # Check file_name in Both Public and Private files and if found change the URL and File Name
            file_in_private = file_name_exists(file_name, is_private=1)
            if file_in_private == 1:
                file_url = "/private/files/" + file_name
            else:
                file_in_public = file_name_exists(file_name)
                if file_in_public == 1:
                    file_in_private = 0
                    file_url = "/files/" + file_name
                else:
                    # Keep the file URL same as that earlier
                    file_url = file_doc.file_url
            file_doc.is_private = file_in_private
            file_doc.file_name = file_name
            file_doc.file_url = file_url
        elif file_doc.file_url[0] != "/":
            file_url = "/" + file_doc.file_url
            file_doc.file_url = file_url
        if file_doc.is_private == 1:
            full_path = get_site_base_path() + file_doc.file_url
        else:
            full_path = get_site_base_path() + "/public" + file_doc.file_url
    else:
        # Assumes if there is no file URL then it would be the file URL in File Name
        full_path = get_site_base_path() + file_doc.file_name
    return full_path


def check_other_files_with_same_file(fd):
    if fd.file_url:
        other_file = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_url = %(url)s AND name != %(name)s""",
                                   {"url": fd.file_url, "name": fd.name})
        if other_file:
            return 1
        else:
            if fd.file_name:
                url_like = "%" + fd.file_name + "%"
                other_file = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_url LIKE %(url)s AND name != %(name)s""",
                                           {"url": url_like, "name": fd.name})
                if other_file:
                    return 1
                else:
                    return 0
            else:
                return 0


def file_name_exists(file_name, is_private=0):
    if is_private == 1:
        full_path = get_site_base_path() + "/private/files/" + file_name
    else:
        full_path = get_site_base_path() + "/public/files/" + file_name

    if os.path.exists(full_path):
        return 1
    else:
        return 0


def delete_file_dt(fd, comment=None, ref_doc_exists=1):
    # fd = File doctype
    if fd.important_document_for_archive == 1:
        # Don't delete Files which are marked for archives
        pass
    else:
        # Check if File Available on server basically search for file name in Private and Public Files
        # if Found then change the link also check if file is there in another file data
        if fd.file_available_on_server == 1:
            # File available on Server and now check if the file is not present in another file databases
            other_files = check_other_files_with_same_file(fd)
            if other_files == 1:
                # Delete only the File Doc and not the actual file
                print(f"Only Deleting the File Doc {fd.name} and not the Actual File")
                delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists)
            else:
                # Delete the file doc and also the actual file on the server
                print(f"Deleting the File Doc {fd.name} and Also the File")
                delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists)
                full_path = get_file_path_from_doc(fd)
                try:
                    os.remove(path=full_path)
                except:
                    print(f"Unable to Remove the Actual File at {full_path}")
        else:
            file_available = check_file_availability(fd)
            if file_available == 1:
                fd.file_available_on_server = 1
                other_files = check_other_files_with_same_file(fd)
                if other_files:
                    print(f"Only Deleting the File Doc {fd.name} and not the Actual File Found in 2nd Attempt")
                    delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists)
                else:
                    print(f"Deleting the File Doc {fd.name} and Also the File")
                    delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists)
                    full_path = get_file_path_from_doc(fd)
                    os.remove(path=full_path)
            elif file_available == 2:
                check_and_move_file(fd)
            else:
                delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists)


def correct_file_name_url(fd):
    is_private = 0
    if fd.file_name and not fd.file_url:
        # Correct the File URL based on availability and also change the private etc
        # Assume that the file name is the URL of the file on the server
        full_path = get_site_base_path() + fd.file_name
        if "/private/files/" in fd.file_name:
            is_private = 1
        if os.path.exists(full_path) == 1:
            frappe.db.set_value("File", fd.name, "is_private", is_private)
            frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
            frappe.db.set_value("File", fd.name, "file_url", fd.file_name)
            frappe.db.set_value("File", fd.name, "file_name", fd.file_name.split("/")[-1])
        else:
            frappe.delete_doc("File", fd.name)
            print(f"{fd.name} is Not Available and does not have a File URL. Basing on the File Name Which "
                  f"does not Exists")
    elif fd.file_url and not fd.file_name:
        # Correct the File Name based on availability and also change the private etc
        file_available = check_file_availability(fd)
        if "/private/files/" in fd.file_url:
            is_private = 1
        if file_available == 1:
            frappe.db.set_value("File", fd.name, "is_private", is_private)
            frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
            frappe.db.set_value("File", fd.name, "file_name", fd.file_url.split("/")[-1])
    elif fd.file_name:
        file_available = check_file_availability(fd)
        if file_available == 1:
            if fd.is_private == 1:
                file_url = "/private/files/" + fd.file_name
                frappe.db.set_value("File", fd.name, "file_url", file_url)
                frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
            else:
                file_url = "/files/" + fd.file_name
                frappe.db.set_value("File", fd.name, "file_url", file_url)
                frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
        else:
            print(f"File name there Checking File Availability = {file_available} for {fd.name}")
            frappe.delete_doc("File", fd.name, delete_permanently=1)
    elif fd.file_url:
        file_available = check_file_availability(fd)
        print(f"File URL there Checking File Availability = {file_available}")
        frappe.delete_doc("File", fd.name, delete_permanently=1)
    else:
        frappe.delete_doc("File", fd.name, delete_permanently=1)
        print(f"{fd.name} is Not in Condition and hence deleted")


def change_file_path(fd):
    print(f"Changing File Path for {fd.name}")
    if fd.file_name:
        # This is a condition when file is available on another folder like Private File actually in Public Folder
        # or vice-versa
        if fd.is_private == 1:
            file_path = "/files/" + fd.file_name
            frappe.db.set_value("File", fd.name, "file_url", file_path)
            frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
            frappe.db.set_value("File", fd.name, "is_private", 0)
        else:
            file_path = "/private/files/" + fd.file_name
            frappe.db.set_value("File", fd.name, "file_url", file_path)
            frappe.db.set_value("File", fd.name, "file_available_on_server", 1)
            frappe.db.set_value("File", fd.name, "is_private", 1)
    else:
        frappe.throw(_("File {0} has no file name, so its path cannot change").format(fd.name))


def delete_only_file_doc(fd, comment=None, ref_doc_exists=1):
    if fd.attached_to_doctype and fd.attached_to_name and comment is not None and ref_doc_exists==1:
        dt = frappe.get_doc(fd.attached_to_doctype, fd.attached_to_name)
        dt.add_comment("Attachment Removed", comment)
    frappe.delete_doc("File", fd.name, for_reload=1, ignore_permissions=1)
