# Copyright (c) 2022 Rohit Industries Group Private Limited and Contributors.
# For license information, please see license.txt
# -*- coding: utf-8 -*-

from __future__ import unicode_literals
import os
import frappe
from frappe import _
from shutil import copyfile, move
from frappe.share import get_share_name
from frappe.utils import get_site_base_path, cint, cstr
from frappe.core.doctype.file.file import File, get_content_hash
from rohit_common.utils.rohit_common_utils import check_system_manager
from rohit_common.utils.file_checks import check_upload
from rohit_common.utils.file_privacy import check_privacy, explain_winner, get_scope, get_winner, PRIVATE_ONLY, PUBLIC_ONLY, RIGHTS_SECTION
from rohit_common.utils.file_rules import get_attached_rule, get_file_rule, get_folder_rule, get_rule_label, get_rule_link
from rohit_common.utils.guide_utils import guide_link

SEARCH_LIMIT = 20
# {index name: column}. file_url is a long text, so its index is a prefix
FILE_INDEXES = {"file_url_index": "file_url(255)", "content_hash_index": "content_hash",
    "folder_index": "folder"}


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
    Replaces the Frappe File search: it searches the "Search Fields" of File (Customize Form),
    so that for example the name of the attached document also finds a file.
    """
    if not text:
        return []
    search_fields = frappe.get_meta("File").get_search_fields()
    fields = ["name", "file_name", "file_url", "is_folder", "modified"]
    fields += [field for field in search_fields if field not in fields]
    like = "%{}%".format(cstr(text).lower())
    return frappe.get_list("File", fields=fields, filters={"is_folder": 0},
        or_filters=[[field, "like", like] for field in search_fields], order_by="modified desc",
        limit_page_length=SEARCH_LIMIT)


def add_file_indexes():
    """after_migrate. The search for other users of a disk file and Frappe need these."""
    for index_name, column in FILE_INDEXES.items():
        frappe.db.add_index("File", [column], index_name)


def on_trash(doc, method):
    if doc.important_document_for_archive == 1:
        frappe.throw(f"{doc.name} is Checked for Archive hence Cannot be Deleted")


def before_insert(doc, method):
    validate_folder(doc)
    try:
        # The rule check comes first: check_public_allowed moves files, and a later error
        # would leave the moved file with the old URL
        rule = check_attachment_rule(doc)
        check_new_file_privacy(doc)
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


def check_new_file_privacy(doc):
    # Frappe copies the attachments when a user amends a document. Submit checks them.
    if not (doc.is_folder or is_amendment_copy(doc)):
        # A confirmed conversion obeys a Private Only winner
        converts = wants_private_conversion(doc) and has_winner(doc, PRIVATE_ONLY)
        check_privacy(doc, get_file_name(doc), is_private_file(doc) or converts)


def is_amendment_copy(doc):
    if not (doc.attached_to_doctype and doc.attached_to_name and doc.file_url):
        return False
    if not frappe.get_meta(doc.attached_to_doctype).has_field("amended_from"):
        return False
    amended_from = frappe.db.get_value(doc.attached_to_doctype, doc.attached_to_name, "amended_from")
    return bool(amended_from and frappe.db.exists("File", {
        "attached_to_doctype": doc.attached_to_doctype,
        "attached_to_name": amended_from,
        "file_url": doc.file_url,
    }))


def before_validate(doc, method):
    # Frappe moves the disk file in File.validate, so a refused change must stop before that
    if doc.is_new() or doc.is_folder:
        return
    before = doc.get_doc_before_save()
    if before and cint(before.is_private) != cint(doc.is_private):
        check_privacy(doc, get_file_name(doc), cint(doc.is_private))
        if not cint(doc.is_private):
            check_change_to_public(doc)


def check_change_to_public(doc):
    rule = get_file_rule(doc)[0]
    if all(get_rule_public_rights(rule)):
        return
    frappe.throw(
        _("{0}: you cannot make this file public. The rule that matches it must allow public "
            "files for one of your roles.").format(get_file_name(doc)) + guide_link("public-files"),
        title=_("Public File Not Allowed"))


def check_moved_file(doc):
    """A File with no linked document must meet the rule of the folder that it moves to."""
    if doc.is_new() or doc.is_folder or doc.attached_to_doctype or not doc.has_value_changed("folder"):
        return
    check_privacy(doc, get_file_name(doc), doc.is_private)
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
    """A File gets the archive and deletion marks of its folder."""
    marks = ["important_document_for_archive", "mark_for_deletion"]
    folder = doc.folder and frappe.db.get_value("File", doc.folder, marks, as_dict=True)
    for mark in marks:
        if folder and folder[mark] == 1:
            doc.set(mark, 1)


def validate_folder(doc):
    # If the folder is empty then it would send to attachments folder
    home_folder = frappe.db.get_value("File", {"is_home_folder": 1})
    att_folder = frappe.db.get_value("File", {"is_attachments_folder": 1})
    if not doc.is_home_folder and (doc.folder == home_folder or not doc.folder) and not doc.flags.ignore_folder_validate:
        doc.folder = att_folder


def check_and_move_file(doc):
    """
    Repairs a File whose content is only in the other folder (public or private). A public File
    of a document that cannot have public files gets the private URL. Else the content comes
    back to the folder of the File.
    """
    if check_file_availability(doc) != 2:
        return
    if doc.is_private != 1 and doc.attached_to_doctype and not is_public_doctype(doc):
        set_private_url(doc)
    else:
        restore_file(doc)


def restore_file(doc):
    """Copies the content if another File uses it in the other folder, else moves it."""
    source = get_other_folder_path(doc)
    target = get_file_path_from_doc(doc)
    is_shared = frappe.db.exists("File", {"file_name": doc.file_name, "name": ["!=", doc.name],
        "is_private": 0 if doc.is_private == 1 else 1})
    action, verb = (copyfile, "Copied") if is_shared else (move, "Moved")
    action(source, target)
    report(f"{verb} file {doc.file_name} from {source} to {target}")


def set_private_url(doc):
    frappe.db.set_value("File", doc.name, {"file_url": "/private/files/" + doc.file_name,
        "file_available_on_server": 1, "is_private": 1})
    report(f"Changed File {doc.name} from public to private")


def report(message):
    """For the desk and for the log of a job."""
    frappe.msgprint(message)
    print(message)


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
    if not is_private_file(doc) and has_winner(doc, PRIVATE_ONLY):
        # check_privacy passed, so the caller confirmed the conversion
        convert_to_private(doc, "a Private Only row requires a private file")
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
    if has_winner(doc, PUBLIC_ONLY):
        winner = get_winner(get_scope(doc), get_file_name(doc))
        # A private file is rejected too, so a conversion cannot help
        frappe.throw(
            _("{0}: you cannot attach this file. {1}, and private files of this type are rejected.").format(
                get_file_name(doc), reason) + explain_winner(winner) + guide_link(RIGHTS_SECTION),
            title=_("Public File Not Allowed"))
    convert_to_private(doc, reason)


def has_winner(doc, privacy):
    winner = get_winner(get_scope(doc), get_file_name(doc))
    return bool(winner and winner.privacy == privacy)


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
    return get_rule_public_rights(rule)


def get_rule_public_rights(rule):
    """Returns (rule allows public files, user has a role for them) as 0 or 1."""
    if not rule:
        return 0, 0
    user_roles = frappe.get_roles(frappe.session.user)
    role_allowed = int(any(row.role in user_roles for row in rule.roles))
    return int(bool(rule.allow_public)), role_allowed


def get_size(doc):
    if doc.file_available_on_server != 1:
        return
    path = get_file_path_from_doc(doc)
    if path and os.path.isfile(path):
        doc.file_size = os.path.getsize(path)


def check_file_availability(file_doc):
    """
    Returns 1 if the file is on disk at its URL, 2 if the same content is only in the other
    folder (public or private), else 0.
    """
    if file_doc.is_folder == 1:
        return 0
    path = get_file_path_from_doc(file_doc)
    if path and os.path.exists(path):
        file_doc.file_available_on_server = 1
        return 1
    other_path = get_other_folder_path(file_doc)
    if other_path and os.path.exists(other_path):
        with open(other_path, "rb") as content:
            if get_content_hash(content.read()) == file_doc.content_hash:
                return 2
        frappe.msgprint(f"{file_doc.file_name} is Not Available as Hash Not Matched")
    file_doc.file_available_on_server = 0
    return 0


def get_other_folder_path(file_doc):
    """The path of the same file name in the other folder (public or private)."""
    if not file_doc.file_name:
        return None
    folder = "/public/files/" if file_doc.is_private == 1 else "/private/files/"
    return get_site_base_path() + folder + file_doc.file_name


def get_file_path_from_doc(file_doc):
    """
    The disk path of a File, or None. It also repairs an http URL, or a URL without the first
    slash, on the document.
    """
    if not file_doc.file_url:
        # Old records keep the path in File Name
        return get_site_base_path() + file_doc.file_name if file_doc.file_name else None
    if "http" in file_doc.file_url:
        localize_http_url(file_doc)
    elif not file_doc.file_url.startswith("/"):
        file_doc.file_url = "/" + file_doc.file_url
    root = "" if file_doc.is_private == 1 else "/public"
    return get_site_base_path() + root + file_doc.file_url


def localize_http_url(file_doc):
    """Points an http URL to the local file with the same name, private first."""
    file_name = file_doc.file_url.rsplit("/", 1)[-1]
    file_doc.file_name = file_name
    file_doc.is_private = file_name_exists(file_name, is_private=1)
    if file_doc.is_private:
        file_doc.file_url = "/private/files/" + file_name
    elif file_name_exists(file_name):
        file_doc.file_url = "/files/" + file_name


def check_other_files_with_same_file(fd):
    """
    Returns 1 if another File uses the same file on disk, else 0. It searches the exact URL,
    with and without the first slash, and http URLs that end with the same name. All use the
    file_url index.
    """
    if not fd.file_url:
        return 0
    path = fd.file_url.lstrip("/")
    name = path.rsplit("/", 1)[-1]
    for char in ("\\", "%", "_"):
        name = name.replace(char, "\\" + char)
    # 2 rows are enough: one can be this File. A name filter in SQL can stop the index use
    rows = frappe.db.sql("""SELECT name FROM `tabFile` WHERE file_url IN %(urls)s
        OR (file_url LIKE 'http%%' AND file_url LIKE %(tail)s) LIMIT 2""",
        {"urls": (path, "/" + path), "tail": "%/" + name})
    return 1 if any(row[0] != fd.name for row in rows) else 0


def file_name_exists(file_name, is_private=0):
    folder = "/private/files/" if is_private == 1 else "/public/files/"
    return 1 if os.path.exists(get_site_base_path() + folder + file_name) else 0


def delete_file_dt(fd, comment=None, ref_doc_exists=1, ref_doc=None):
    """
    Deletes a File, and its file on disk if no other File uses it. Archive files are kept.
    A File whose content is in the other folder is repaired, not deleted. Returns True if the
    File was deleted. `ref_doc` saves a second load of the attached document.
    """
    if fd.important_document_for_archive == 1:
        return False
    if fd.file_available_on_server != 1 and check_file_availability(fd) == 2:
        check_and_move_file(fd)
        return False
    path = get_file_path_from_doc(fd)
    on_disk = bool(path and os.path.isfile(path))
    remove_from_disk = on_disk and not check_other_files_with_same_file(fd)
    delete_only_file_doc(fd, comment=comment, ref_doc_exists=ref_doc_exists, ref_doc=ref_doc)
    if remove_from_disk:
        remove_disk_file(fd, path)
    else:
        reason = "another File uses the file" if on_disk else "the file is not on disk"
        print(f"Deleted only the File {fd.name}: {reason}")
    return True


def remove_disk_file(fd, path):
    try:
        os.remove(path)
        print(f"Deleted the File {fd.name} and the file {path}")
    except OSError as error:
        print(f"Deleted the File {fd.name}, but not the file {path}: {error}")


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


def delete_only_file_doc(fd, comment=None, ref_doc_exists=1, ref_doc=None):
    if fd.attached_to_doctype and fd.attached_to_name and comment is not None and ref_doc_exists == 1:
        doc = ref_doc or frappe.get_doc(fd.attached_to_doctype, fd.attached_to_name)
        doc.add_comment("Attachment Removed", comment)
    frappe.delete_doc("File", fd.name, for_reload=1, ignore_permissions=1)
