#!/usr/bin/env python3
"""Show what a Nuvio account holds that CocoStremio could use. Reads only, changes nothing.

Uses the public API described at https://nuvio.tv/docs/server-api.
Run it in a terminal: the password is typed there, sent only to Nuvio, and never stored.
The sign-in is forgotten when the script ends. Addon addresses are shortened to the host
name because they often hold personal keys, and of the settings only the names are shown.
"""
import getpass
import json
import os
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

BASE = os.environ.get("NUVIO_TEST_SERVER", "https://api.nuvio.tv")
KEY = "sb_publishable_1Clq8rlTVACkdcZuqr6_AD__xUUC_EN"  # Published by Nuvio for public clients.
PLATFORMS = ("tv", "mobile", "shared", "home_catalog_shared")


class NoRedirect(urllib.request.HTTPRedirectHandler):
	"""The password and the sign-in must never follow a redirect to another server."""

	def redirect_request(self, *args):
		return None


opener = urllib.request.build_opener(NoRedirect)


def call(path, body=None, token=None):
	headers = {"apikey": KEY, "Content-Type": "application/json", "User-Agent": "CocoStremio"}
	if token:
		headers["Authorization"] = "Bearer " + token
	data = None if body is None else json.dumps(body).encode()
	with opener.open(urllib.request.Request(BASE + path, data, headers), timeout=20) as answer:
		return json.loads(answer.read() or b"null")


def host(url):
	try:
		return urlsplit(str(url)).hostname or "(no address)"
	except ValueError:
		return "(unreadable address)"


def clean(value):
	"""Shorten addresses and long codes inside any text."""
	value = re.sub(r"[a-z]+://[^\s\"']+", lambda m: "<%s>" % host(m.group()), str(value))
	return re.sub(r"[A-Za-z0-9_\-=%.]{40,}", "<long code>", value)[:120]


def shape(value, depth=0):
	"""Names and kinds of the contents, without the values."""
	if isinstance(value, dict):
		if depth > 2:
			return "{%d}" % len(value)
		return "{" + ", ".join("%s: %s" % (clean(k), shape(v, depth + 1)) for k, v in list(value.items())[:60]) + "}"
	if isinstance(value, list):
		return "[%d x %s]" % (len(value), shape(value[0], depth + 1) if value else "nothing")
	return type(value).__name__


def attempt(name, work, say):
	try:
		return work()
	except urllib.error.HTTPError as err:
		say("  %s: not available (HTTP %d)" % (name, err.code))
	except (OSError, ValueError) as err:
		say("  %s: failed (%s)" % (name, type(err).__name__))
	return None


def report(token, say):
	profiles = call("/rest/v1/rpc/sync_pull_profiles", {}, token) or []
	say("Profiles: %d" % len(profiles))
	for profile in profiles:
		index = int(profile["profile_index"])
		say("\nProfile %d" % index)
		if profile.get("pin_enabled"):
			say("  locked with a PIN, skipped")
			continue
		source = 1 if profile.get("uses_primary_addons") else index
		addons = attempt("addons", lambda: call("/rest/v1/addons?select=url,name,enabled,sort_order&profile_id=eq.%d&order=sort_order" % source, None, token), say)
		say("  Addons: %d%s" % (len(addons or []), " (shared with profile 1)" if source != index else ""))
		for addon in addons or []:
			say("    %s %s <%s>" % ("on " if addon.get("enabled") else "off", clean(addon.get("name") or "-"), host(addon.get("url"))))
		for platform in PLATFORMS:
			rows = attempt("home settings", lambda: call("/rest/v1/rpc/sync_pull_home_catalog_settings", {"p_profile_id": index, "p_platform": platform}, token), say)
			for row in rows or []:
				found = row.get("settings_json") or {}
				say("  Home page settings (%s): %s" % (platform, shape(found)))
				for item in (found.get("items") or found.get("rows") or [])[:80]:
					if isinstance(item, dict):
						say("    " + ", ".join("%s=%s" % (clean(k), clean(v)) for k, v in item.items() if isinstance(v, (str, int, bool))))
		rows = attempt("collections", lambda: call("/rest/v1/rpc/sync_pull_collections", {"p_profile_id": index}, token), say)
		for row in rows or []:
			for item in row.get("collections_json") or []:
				folders = item.get("folders") or []
				say("  Collection: %s, %d folders, %d catalogs" % (clean(item.get("title")), len(folders), sum(len(f.get("catalogSources") or []) for f in folders)))
		for platform in ("tv", "mobile"):
			rows = attempt("app settings", lambda: call("/rest/v1/rpc/sync_pull_profile_settings_blob", {"p_profile_id": index, "p_platform": platform}, token), say)
			for row in rows or []:
				say("  App settings (%s), names only: %s" % (platform, shape(row.get("settings_json"))))


def main():
	if len(sys.argv) != 2:
		return "Give the name of the file for the report"
	if not sys.stdin.isatty():
		return "Run this in a normal terminal, so that the password stays hidden"
	email = input("Nuvio email: ").strip()
	try:
		session = call("/auth/v1/token?grant_type=password", {"email": email, "password": getpass.getpass("Nuvio password (hidden): ")})
	except urllib.error.HTTPError as err:
		return "Nuvio refused the sign-in (HTTP %d). Check the email and password." % err.code
	except OSError as err:
		return "Nuvio cannot be reached: %s" % err
	lines = []

	def say(line):
		print(line)
		lines.append(line)
	try:
		report(session["access_token"], say)
	except (OSError, ValueError, KeyError) as err:
		say("Stopped: %s" % type(err).__name__)
	with open(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
		out.write("\n".join(lines) + "\n")
	print("\nSaved to %s" % sys.argv[1])


if __name__ == "__main__":
	sys.exit(main())
