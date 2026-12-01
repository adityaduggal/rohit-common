// Same filters as ERPNext General Ledger (#44)
(function () {
	// The ERPNext script sets the settings of "General Ledger". Run it on copies of
	// frappe and erpnext, so that report keeps its own settings and print format.
	const general_ledger = (function (frappe, erpnext) {
		{% include "erpnext/accounts/report/general_ledger/general_ledger.js" %}
		return frappe.query_reports["General Ledger"];
	})(
		Object.assign(Object.create(window.frappe), { query_reports: {} }),
		Object.assign(Object.create(window.erpnext), {
			utils: Object.assign(Object.create(window.erpnext.utils), { add_dimensions() {} })
		})
	);

	frappe.query_reports["General Ledger RIGPL"] = {
		filters: general_ledger.filters
	};
	erpnext.utils.add_dimensions("General Ledger RIGPL", 15);

	// v13 prints picked columns with its generic table, which does not fit a portrait page.
	// For this report, hand the picked columns to our print format instead.
	const report = window.frappe.views.QueryReport.prototype;
	["print_report", "pdf_report"].forEach((method) => {
		const original = report[method];
		report[method] = function (print_settings) {
			if (this.report_name !== "General Ledger RIGPL") {
				return original.call(this, print_settings);
			}
			const columns = print_settings.pick_columns && print_settings.columns;
			this.picked_print_columns = columns && columns.length ? columns : null;
			return original.call(this, Object.assign({}, print_settings, { columns: null }));
		};
	});
})();
