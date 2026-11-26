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
		show_deletion_buttons(frm);
		show_preview(frm);
	}
});

const DELETION = 'rohit_common.utils.rule_deletion.';

function show_deletion_buttons(frm) {
	if (frm.is_new() || !frm.doc.enabled || !frm.doc.delete_after_days) return;
	frm.add_custom_button(__('Dry Run Deletion'), () => {
		if (frm.is_dirty()) {
			frappe.msgprint(__('Save the rule first.'));
			return;
		}
		frappe.call({ method: DELETION + 'start_dry_run', args: { rule: frm.doc.name } }).then(() => {
			frappe.show_alert(__('Dry run started. Reload the rule to see the result.'));
			frm.reload_doc();
		});
	});
	if (frm.doc.dry_run_status === 'Ready') {
		frm.add_custom_button(__('Approve Deletion'), () => approve_deletion(frm)).addClass('btn-primary');
	}
}

function approve_deletion(frm) {
	if (frm.is_dirty()) {
		frappe.msgprint(__('Save the rule first.'));
		return;
	}
	frappe.call({ method: DELETION + 'get_approval_summary', args: { rule: frm.doc.name } }).then(r => {
		let message = __('Delete {0} files and recover {1}? Deleted files cannot be restored. '
			+ 'To keep some files, click No, remove their rows from the CSV and attach it in Edited List.',
			[r.message.files, r.message.size]);
		frappe.confirm(message, () => {
			frappe.call({
				method: DELETION + 'approve_deletion',
				args: { rule: frm.doc.name, list_hash: r.message.hash }
			}).then(() => frm.reload_doc());
		});
	});
}

function show_preview(frm) {
	let rows = JSON.parse(frm.doc.dry_run_preview || '[]');
	let cells = (row, tag) => row.map(
		value => `<${tag}>${frappe.utils.escape_html(String(value == null ? '' : value))}</${tag}>`).join('');
	let html = rows.length < 2 ? `<p>${__('No files.')}</p>` : `<div style="overflow-x: auto">
		<table class="table table-bordered small"><tr>${cells(rows[0], 'th')}</tr>
		${rows.slice(1).map(row => `<tr>${cells(row, 'td')}</tr>`).join('')}</table></div>`;
	frm.fields_dict.preview_html.$wrapper.html(html);
}

function show_site_size_limit(frm) {
	let limit = frappe.boot.max_file_size;
	let text = __('In bytes. 0 means no own limit. Site limit: {0} bytes ({1} MB).',
		[limit, flt(limit / 1048576, 2)]);
	frm.set_df_property('max_file_size', 'description', text);
	frm.fields_dict.specs.grid.update_docfield_property('max_file_size', 'description',
		text + ' ' + __('0 uses the limit of the rule.'));
}
