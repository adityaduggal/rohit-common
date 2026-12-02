// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

// Adds the read only columns of Rohit Settings, section Dialog Customization, to the
// table of a desk dialog such as Update Items. The rules arrive in frappe.boot.dialog_customizations
// as {dialog title: {parent doctype: [column, ...]}}.
frappe.provide("rohit_common");

rohit_common.dialog_rules = function (title) {
	let rules = frappe.boot.dialog_customizations || {};
	let frm = window.cur_frm;
	if (!frm || !frm.doc) return [];
	let key = Object.keys(rules).find((name) => name === title || __(name) === title);
	return key ? rules[key][frm.doc.doctype] || [] : [];
};

rohit_common.customize_dialog = function (opts) {
	if (!opts || !opts.title || !Array.isArray(opts.fields)) return;
	let columns = rohit_common.dialog_rules(opts.title);
	if (!columns.length) return;
	let table = opts.fields.find((df) => df.fieldtype === "Table" && Array.isArray(df.fields));
	if (!table) return;
	columns.forEach((column) => rohit_common.add_dialog_column(table, column));
	rohit_common.fill_dialog_columns(table, columns);
};

rohit_common.add_dialog_column = function (table, column) {
	let existing = table.fields.find((df) => df.fieldname === column.fieldname);
	if (existing) {
		// The standard dialog already has the field, as the description of ERPNext v16.
		// The grid has 10 width units, so a rule can also narrow a standard column.
		if (column.override_read_only) existing.read_only = 1;
		if (column.columns) existing.columns = column.columns;
		// Out of the grid, but still in the detail form of the row (Edit button)
		if (column.hide) existing.in_list_view = 0;
		return;
	}
	let df = {
		fieldname: column.fieldname,
		fieldtype: column.fieldtype,
		label: __(column.label),
		read_only: 1,
		in_list_view: 1,
	};
	if (column.columns) df.columns = column.columns;
	table.fields.splice(rohit_common.dialog_column_index(table, column), 0, df);
};

rohit_common.dialog_column_index = function (table, column) {
	let before = table.fields.findIndex((df) => df.fieldname === column.before);
	if (column.before && before >= 0) return before;
	let after = table.fields.findIndex((df) => df.fieldname === column.after);
	return after < 0 ? table.fields.length : after + 1;
};

// The standard dialog does not send these values. Take them from the rows of the form.
rohit_common.fill_dialog_columns = function (table, columns) {
	let rows = {};
	(window.cur_frm.doc.items || []).forEach((row) => (rows[row.name] = row));
	(table.data || []).forEach((line) => {
		let row = rows[line.docname || line.name];
		if (!row) return;
		columns.forEach((column) => {
			if (line[column.fieldname] === undefined) line[column.fieldname] = row[column.fieldname];
		});
	});
};

(function () {
	let Dialog = frappe.ui.Dialog;
	if (Dialog.rohit_customized) return;
	frappe.ui.Dialog = class extends Dialog {
		constructor(opts) {
			try {
				rohit_common.customize_dialog(opts);
			} catch (error) {
				// A wrong rule must never stop a dialog from opening
				console.error("Dialog Customization", error);
			}
			super(opts);
		}
	};
	frappe.ui.Dialog.rohit_customized = true;
})();
