// Adds the "Include filters" check of Frappe v15 to the print and PDF dialog of query reports (#44).
// Remove this file on the upgrade to v15.
(function () {
	const get_print_settings = frappe.ui.get_print_settings;

	frappe.ui.get_print_settings = function (...args) {
		if (frappe.get_route()[0] !== "query-report") {
			return get_print_settings.apply(this, args);
		}

		// The dialog fields are local to get_print_settings, so add ours when it opens the prompt
		const prompt = frappe.prompt;
		frappe.prompt = (fields, ...rest) => {
			const include_filters = {
				fieldtype: "Check",
				fieldname: "include_filters",
				label: __("Include filters"),
				default: 1
			};
			return prompt([...fields, include_filters], ...rest);
		};
		try {
			return get_print_settings.apply(this, args);
		} finally {
			frappe.prompt = prompt;
		}
	};

	const report = frappe.views.QueryReport.prototype;
	const get_filters_html = report.get_filters_html_for_print;

	report.get_filters_html_for_print = function () {
		return this.hide_print_filters ? "" : get_filters_html.apply(this);
	};

	["print_report", "pdf_report"].forEach((method) => {
		const original = report[method];
		report[method] = function (print_settings) {
			this.hide_print_filters = print_settings.include_filters === 0;
			return original.call(this, print_settings);
		};
	});
})();
