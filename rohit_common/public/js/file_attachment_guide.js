// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

frappe.provide("rohit_common");

rohit_common.show_file_attachment_guide = function (section) {
	frappe.call({
		method: "rohit_common.utils.guide_utils.get_file_attachment_guide",
		callback: function (r) {
			let dialog = new frappe.ui.Dialog({ title: __("File Attachment Guide") });
			dialog.$wrapper.find(".modal-dialog").addClass("modal-lg");
			dialog.$body.html(r.message);
			dialog.$body.find("table").addClass("table table-bordered");
			dialog.$body.find("summary").css({ cursor: "pointer", padding: "6px 0" });
			dialog.show();
			if (typeof section !== "string") return;
			let $section = dialog.$body.find(`details[data-guide-section="${section}"]`);
			$section.prop("open", true);
			dialog.$wrapper.one("shown.bs.modal", () => $section[0] && $section[0].scrollIntoView());
		},
	});
};

// Error messages link to a guide section
$(document).on("click", "a[data-attachment-guide]", function (event) {
	event.preventDefault();
	let section = $(this).attr("data-attachment-guide");
	if (frappe.msg_dialog) frappe.msg_dialog.hide();
	rohit_common.show_file_attachment_guide(section);
});
