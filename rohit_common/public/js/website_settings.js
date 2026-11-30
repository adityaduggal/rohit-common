// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

frappe.ui.form.on("Website Settings", {
	refresh(frm) {
		rohit_common.add_guide_button(frm, "website-settings");
	},
});
