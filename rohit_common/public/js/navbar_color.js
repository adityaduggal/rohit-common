// Copyright (c) 2026, Rohit Industries Group Private Limited and Contributors.
// For license information, please see license.txt

// Colors of Rohit Settings, for the light and the dark theme.
(function () {
	const colors = (frappe.boot && frappe.boot.navbar_colors) || {};
	// Beats the [data-theme="dark"] variables of Frappe
	const root = "html:root";
	const rules = [];
	if (colors.navbar_color) {
		rules.push(`${root} { --navbar-bg: ${colors.navbar_color}; }`);
	}
	if (colors.navbar_text_color) {
		// Only the top-level links, so that the dropdown menus stay readable.
		// !important beats the .text-muted class of the notification icons.
		const color = colors.navbar_text_color;
		rules.push(`${root} .navbar .navbar-nav > li > .nav-link,
			${root} #navbar-breadcrumbs > li > a {
				color: ${color} !important;
				--icon-stroke: ${color};
			}`);
	}
	if (rules.length) {
		$("<style>").text(rules.join("\n")).appendTo("head");
	}
})();
