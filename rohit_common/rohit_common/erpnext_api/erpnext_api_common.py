#  Copyright (c) 2021. Rohit Industries Group Private Limited and Contributors.
#  For license information, please see license.txt
import json

import frappe
import requests

timeout = 5


def get_login_details():
	"""
	Returns (base_link, auth_header). Both are blank when the ERP API is not set.
	Only auth_header is blank when the API secret is empty.
	"""
	base_link = ""
	auth_header = ""
	rset = frappe.get_cached_doc("Rohit Settings")
	if rset.api_key:
		secret = rset.get_password("api_secret", raise_exception=False)
		if secret:
			auth_header = {"Authorization": "token " + rset.api_key + ":" + secret}
		base_link = rset.erpnext_app_base_link
	else:
		print("No Settings for ERP API Exiting")
	return base_link, auth_header


def get_dt(dt, dt_name=None, fields_list=None, filters=None):
	"""
	Returns the JSON from the ERP's /api/resource for `dt`, or None when the ERP API is not set.
	Raises requests.HTTPError on an error status and ValueError when the body is not JSON.
	`filters` is a list of lists.
	"""
	base_url, auth_header = get_login_details()
	if not base_url or not auth_header:
		return None
	link = base_url + "/api/resource/" + dt
	if dt_name:
		link += "/" + dt_name
	params = {}
	if fields_list:
		params["fields"] = json.dumps(fields_list)
	if filters:
		params["filters"] = json.dumps(filters)
	r = requests.get(url=link, headers=auth_header, params=params, timeout=timeout)
	r.raise_for_status()
	return r.json()


def get_login_failure(status_code, dt):
	"""
	Returns the cause and the fix for a 401 or 403 from the ERP. On Frappe v13 a wrong secret
	continues as Guest and gives 403, the same as a missing role, so a 403 needs one more call.
	No message holds the URL, key or secret (#23).
	"""
	if status_code == 401:
		return (
			"The remote ERP rejected the API key or secret. Generate new keys for the API user "
			"and enter them in Rohit Settings."
		)
	base_url, auth_header = get_login_details()
	try:
		r = requests.get(
			url=base_url + "/api/method/frappe.auth.get_logged_user", headers=auth_header, timeout=timeout
		)
		r.raise_for_status()
		user = r.json().get("message")
	except (requests.RequestException, ValueError) as e:
		status = getattr(getattr(e, "response", None), "status_code", None)
		if status in (401, 403):
			return (
				"The remote ERP rejected the API secret (or did not get the Authorization "
				"header). Enter a current secret in Rohit Settings."
			)
		return (
			f"The remote ERP returned {status_code} and the login check failed: "
			f"{type(e).__name__} {status or ''}"
		).strip()
	return f"The API user {user} cannot read {dt} on the remote ERP. Add the role."
