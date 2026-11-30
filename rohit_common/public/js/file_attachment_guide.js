// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

// The user guides of docs/user/ (utils/guide_utils.py)
frappe.provide("rohit_common");

rohit_common.show_guide = function (guide, section) {
	frappe.call({
		method: "rohit_common.utils.guide_utils.get_guide",
		args: { guide: guide },
		callback: function (r) {
			// One guide at a time, so that a link does not stack dialogs
			if (rohit_common.guide_dialog) rohit_common.guide_dialog.hide();
			let title = frappe.model.unscrub(guide).replace(/-/g, " ");
			let dialog = new frappe.ui.Dialog({ title: __("{0} Guide", [title]) });
			rohit_common.guide_dialog = dialog;
			dialog.$wrapper.find(".modal-dialog").addClass("modal-lg");
			dialog.$body.html(r.message);
			dialog.$body.find("table").addClass("table table-bordered");
			dialog.$body.find("summary").css({ cursor: "pointer", padding: "6px 0" });
			dialog.show();
			if (typeof section !== "string" || !section) return;
			dialog.$wrapper.one("shown.bs.modal", () => rohit_common.open_guide_section(section));
			rohit_common.open_guide_section(section);
		},
	});
};

rohit_common.open_guide_section = function (section) {
	let $section = rohit_common.guide_dialog.$body.find(`details[data-guide-section="${section}"]`);
	$section.prop("open", true);
	if ($section[0]) $section[0].scrollIntoView();
};

rohit_common.show_file_attachment_guide = function (section) {
	rohit_common.show_guide("file-attachments", section);
};

// Adds a Help button to a settings form. Only a System Manager can read the guides.
rohit_common.add_guide_button = function (frm, guide) {
	if (!frappe.user.has_role("System Manager")) return;
	frm.add_custom_button(__("Help"), () => rohit_common.show_guide(guide));
};

// Links between the guides
$(document).on("click", "a[data-guide]", function (event) {
	event.preventDefault();
	rohit_common.show_guide($(this).attr("data-guide"), $(this).attr("data-section"));
});

// Error messages link to a section of the File Attachment Guide
$(document).on("click", "a[data-attachment-guide]", function (event) {
	event.preventDefault();
	let section = $(this).attr("data-attachment-guide");
	if (frappe.msg_dialog) frappe.msg_dialog.hide();
	rohit_common.show_file_attachment_guide(section);
});
