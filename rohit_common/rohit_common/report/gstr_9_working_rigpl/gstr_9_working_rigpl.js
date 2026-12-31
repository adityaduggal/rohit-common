// Copyright (c) 2026, Rohit Industries Group and contributors
// For license information, please see license.txt

const GSTR9_MAX_BYTES = 5 * 1024 * 1024;

const GSTR9_PORTAL_FIELDS = ["portal_key", "portal_9c_key"];
const GSTR9_UPLOAD =
	"rohit_common.rohit_common.report.gstr_9_working_rigpl.gstr_9_working_rigpl.upload_portal_json";

function gstr9_set_portal(fieldnames, key) {
	fieldnames.forEach((fieldname) => {
		const filter = frappe.query_report.get_filter(fieldname);
		filter.set_input(key);
		filter.value = key;
	});
	frappe.query_report.refresh();
}

// The file goes to the server by POST: a filter value would be in the URL
function gstr9_upload(content) {
	const filters = frappe.query_report.get_filter_values(true);
	frappe.call({
		method: GSTR9_UPLOAD,
		type: "POST",
		args: {
			content: content,
			company_gstin: filters.company_gstin,
			fiscal_year: filters.fiscal_year,
		},
		callback: (r) => r.message && gstr9_set_portal([r.message.field], r.message.key),
	});
}

function gstr9_load_file() {
	const input = $('<input type="file" accept=".json,application/json">');
	input.on("change", () => {
		const file = input[0].files[0];
		if (!file) return;
		if (file.size > GSTR9_MAX_BYTES) {
			frappe.msgprint(__("The file is larger than 5 MB."));
			return;
		}
		const reader = new FileReader();
		reader.onload = () => gstr9_upload(reader.result);
		reader.readAsText(file);
	});
	input.trigger("click");
}

frappe.query_reports["GSTR-9 Working RIGPL"] = {
	tree: true,
	initial_depth: 2,
	filters: [
		{
			fieldname: "company",
			label: __("Company"),
			fieldtype: "Link",
			options: "Company",
			default: frappe.defaults.get_user_default("Company"),
			reqd: 1,
		},
		{ fieldname: "company_gstin", label: __("Company GSTIN"), fieldtype: "Data", reqd: 1 },
		{
			fieldname: "fiscal_year",
			label: __("Fiscal Year"),
			fieldtype: "Link",
			options: "Fiscal Year",
			default: frappe.defaults.get_user_default("fiscal_year"),
			reqd: 1,
		},
		{
			fieldname: "view",
			label: __("View"),
			fieldtype: "Select",
			options: "GSTR-9\nGSTR-9C\nHSN (Table 17)\nVouchers",
			default: "GSTR-9",
		},
		{
			fieldname: "cell",
			label: __("Cell"),
			fieldtype: "Data",
			depends_on: "eval:doc.view=='Vouchers'",
		},
		{ fieldname: "portal_key", label: __("Portal JSON"), fieldtype: "Data", hidden: 1 },
		{ fieldname: "portal_9c_key", label: __("Portal 9C JSON"), fieldtype: "Data", hidden: 1 },
	],
	onload(report) {
		report.page.add_inner_button(__("Load Portal JSON"), gstr9_load_file);
		report.page.add_inner_button(__("Remove Portal JSON"), () =>
			gstr9_set_portal(GSTR9_PORTAL_FIELDS, "")
		);
		frappe.db
			.get_list("Address", {
				filters: { is_your_company_address: 1, gstin: ["not in", ["", "NA"]] },
				fields: ["gstin"],
				limit: 1,
			})
			.then((rows) => {
				const filter = report.get_filter("company_gstin");
				if (rows.length && !filter.get_value()) filter.set_value(rows[0].gstin);
			});
		report.page.wrapper.off("click.gstr9").on("click.gstr9", ".gstr9-drill", function (e) {
			e.preventDefault();
			report.set_filter_value({ view: "Vouchers", cell: $(this).attr("data-cell") });
		});
	},
	formatter(value, row, column, data, default_formatter) {
		// Cell text comes from vouchers and from the portal file
		if (column.fieldtype === "Data" && typeof value === "string") {
			value = frappe.utils.escape_html(value);
		}
		const formatted = default_formatter(value, row, column, data);
		if (column.fieldname === "vouchers" && value && data.cell) {
			return `<a href="#" class="gstr9-drill" data-cell="${frappe.utils.escape_html(
				data.cell
			)}">${formatted}</a>`;
		}
		return formatted;
	},
	// The server puts the findings and the explainer in the message. Move them below the data.
	after_datatable_render() {
		const report = frappe.query_report;
		report.$report.find(".gstr9-explainer").remove();
		const block = $("<div>")
			.html((report.raw_data && report.raw_data.message) || "")
			.find(".gstr9-explainer")
			.removeClass("hidden");
		report.$report.append(block);
	},
};
