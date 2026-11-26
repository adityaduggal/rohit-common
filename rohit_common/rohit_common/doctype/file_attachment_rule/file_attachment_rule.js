// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

frappe.ui.form.on('File Attachment Rule', {
	setup: function (frm) {
		frm.set_query('document_type', function () {
			return { filters: { istable: 0, name: ['!=', 'File'] } };
		});
		frm.set_query('referenced_doctypes', function () {
			return { filters: { istable: 0, name: ['!=', 'File'] } };
		});
		frm.set_query('folder', function () {
			return { filters: { is_folder: 1 } };
		});
	},
	refresh: function (frm) {
		frm.add_custom_button(__('Help'), () => rohit_common.show_file_attachment_guide());
		show_site_size_limit(frm);
	}
});

function show_site_size_limit(frm) {
	let limit = frappe.boot.max_file_size;
	let text = __('In bytes. 0 means no own limit. Site limit: {0} bytes ({1} MB).',
		[limit, flt(limit / 1048576, 2)]);
	frm.set_df_property('max_file_size', 'description', text);
	frm.fields_dict.specs.grid.update_docfield_property('max_file_size', 'description',
		text + ' ' + __('0 uses the limit of the rule.'));
}
