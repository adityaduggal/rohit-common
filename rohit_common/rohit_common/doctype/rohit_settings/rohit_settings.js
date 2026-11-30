// Copyright (c) 2020, Rohit Industries Ltd. and contributors
// For license information, please see license.txt

// The WhiteBooks tokens are cached per environment and GSTIN on the server
// (whitebooks_provider), so a Sandbox Mode change needs nothing here.
frappe.ui.form.on('Rohit Settings', {
	refresh(frm) {
		rohit_common.add_guide_button(frm, "rohit-settings");
	},
});
