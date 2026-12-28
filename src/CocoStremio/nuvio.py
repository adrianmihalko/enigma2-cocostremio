"""Optional Nuvio account: add-ons, home page rows and collections of one profile.

Uses the public API described at https://nuvio.tv/docs/server-api. This file only reads, positions and
watched marks are sent by tracking.py. The password
is never stored. The sign-in token is, readable by root only, until the user signs out.
"""
import gzip
import http.client
import json
import os
import ssl
import threading
import time
from urllib.parse import urlsplit

from . import core
from .lang import _

BASE = "https://api.nuvio.tv"
KEY = "sb_publishable_1Clq8rlTVACkdcZuqr6_AD__xUUC_EN"  # Published by Nuvio for public clients.
SOURCE = "nuvio"
DAY = 24 * 3600


class SignedOut(core.AddonError):
	pass


class Refused(core.AddonError):
	def __init__(self, status):
		core.AddonError.__init__(self, _("Nuvio answered with error %d") % status)
		self.status = status


def connect(base, timeout=20):
	parts = urlsplit(base)
	if parts.scheme != "https":
		return http.client.HTTPConnection(parts.netloc, timeout=timeout)
	# The account is always checked, even if that is turned off for add-ons.
	context = core.tls_context() if core.verify_tls else ssl.create_default_context()
	return http.client.HTTPSConnection(parts.netloc, timeout=timeout, context=context)


class Link:
	"""One connection for all requests of a sync. It never follows redirects."""

	def __init__(self):
		self.connection = connect(BASE)

	def __enter__(self):
		return self

	def __exit__(self, *_):
		self.connection.close()

	def call(self, path, body=None, token=None):
		headers = {"apikey": KEY, "Content-Type": "application/json", "Accept-Encoding": "gzip", "User-Agent": core.USER_AGENT}
		if token:
			headers["Authorization"] = "Bearer " + token
		try:
			self.connection.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
			answer = self.connection.getresponse()
			data = answer.read(8 * 1024 * 1024)
		except http.client.HTTPException as err:
			raise OSError(type(err).__name__)
		if not 200 <= answer.status < 300:
			raise Refused(answer.status)
		if data[:2] == b"\x1f\x8b":
			data = gzip.decompress(data)
		return json.loads(data) if data else None


def _first(rows, field):
	found = core.dicts(rows)
	return found[0].get(field) if found else None


def key(addon_id, kind, catalog_id):
	return "%s|%s|%s" % (core.text(addon_id), core.text(kind).lower(), core.text(catalog_id))


def read_rows(settings):
	"""Split the home page settings into the visible rows, in order, and all rows that are known."""
	rows, known = [], []
	entries = core.dicts(settings.get("items")) if isinstance(settings, dict) else []
	for entry in sorted(entries, key=lambda e: core.number(e.get("order"))):
		collection = core.text(entry.get("collection_id")) if entry.get("is_collection") else ""
		name = "collection|" + collection if collection else key(entry.get("addon_id"), entry.get("type"), entry.get("catalog_id"))
		known.append(name)
		if entry.get("enabled", True):
			rows.append([name, core.text(entry.get("custom_title"))])
	return rows, known


def read_collections(value):
	if isinstance(value, str):
		value = json.loads(value)
	found = []
	for entry in core.dicts(value):
		folders = []
		for folder in core.dicts(entry.get("folders")):
			sources = [[key(s.get("addonId"), s.get("type"), s.get("catalogId")), core.text(s.get("genre"))]
				for s in core.dicts(folder.get("catalogSources") or folder.get("sources")) if s.get("addonId") and s.get("catalogId")]
			if sources:
				folders.append({"title": core.text(folder.get("title")), "cover": core.text(folder.get("coverImageUrl")), "sources": sources})
		if folders:
			found.append({"id": core.text(entry.get("id")), "title": core.text(entry.get("title")), "pinned": bool(entry.get("pinToTop")), "folders": folders})
	return found


class Account:
	def __init__(self, store):
		self.store = store
		self.lock = threading.Lock()
		self.renewing = threading.Lock()  # Each refresh token works once, so two threads must not use the same.
		saved = store._read("nuvio.json", {})
		self.data = saved if isinstance(saved, dict) else {}
		self.access, self.until = None, 0
		self.synced = 0  # Monotonic time of the last sync, 0 for never.

	@property
	def ready(self):
		return self.signed_in and "profile" in self.data

	@property
	def signed_in(self):
		return bool(self.data.get("refresh"))

	def _save(self):
		self.store._write("nuvio.json", self.data)

	def _accept(self, session, previous):
		"""Keep a new sign-in, unless the user signed out in the meantime. Each refresh token works once."""
		with self.lock:
			if self.data.get("refresh") != previous:
				raise SignedOut(_("You signed out of Nuvio"))
			self.data["refresh"] = session["refresh_token"]
			self.access = session["access_token"]
			self.until = time.monotonic() + core.number(session.get("expires_in"), 3600) - 120
			self._save()

	def _token(self, link):
		with self.renewing:
			return self._valid_token(link)

	def _valid_token(self, link):
		if self.access and time.monotonic() < self.until:
			return self.access
		old = self.data.get("refresh")
		if not old:
			raise SignedOut(_("Sign in to Nuvio first"))
		try:
			self._accept(link.call("/auth/v1/token?grant_type=refresh_token", {"refresh_token": old}), old)
		except Refused as err:
			if err.status not in (400, 401, 403):
				raise
			with self.lock:
				if self.data.get("refresh") == old:
					self.data.pop("refresh")
					self._save()
			raise SignedOut(_("The Nuvio sign-in has expired. Sign in again in the settings"))
		return self.access

	def _get(self, link, path, body=None):
		token = self._token(link)
		try:
			return link.call(path, body, token)
		except Refused as err:
			if err.status != 401:
				raise
			if self.access == token:
				self.access = None
			return link.call(path, body, self._token(link))

	# The methods below wait for the network, so they run in a background thread.

	def sign_in(self, email, password):
		with Link() as link:
			try:
				session = link.call("/auth/v1/token?grant_type=password", {"email": email.strip(), "password": password})
			except Refused as err:
				if err.status in (400, 401, 403, 422):
					raise core.AddonError(_("Nuvio did not accept this email and password"))
				raise
			self._accept(session, self.data.get("refresh"))
		return self.profiles()

	def adopt(self, refresh):
		"""Take over a sign-in from the phone. It is renewed at once, so the token that crossed the network is used up."""
		with Link() as link:
			try:
				session = link.call("/auth/v1/token?grant_type=refresh_token", {"refresh_token": refresh})
			except Refused as err:
				if err.status in (400, 401, 403, 422):
					raise core.AddonError(_("Nuvio did not accept this sign-in"))
				raise
			self._accept(session, self.data.get("refresh"))
		return self.profiles()

	def profiles(self):
		"""Profiles that can be used, and the number of those locked with a PIN."""
		with Link() as link:
			found = core.dicts(self._get(link, "/rest/v1/rpc/sync_pull_profiles", {}))
		free = [{"index": core.number(p.get("profile_index"), 1), "name": core.text(p.get("name")) or _("Profile"),
			"shared": bool(p.get("uses_primary_addons"))} for p in found if not p.get("pin_enabled")]
		return free or ([] if found else [{"index": 1, "name": _("Main"), "shared": False}]), len(found) - len(free)

	def sync(self, full=False):
		"""Read everything. Returns what apply() needs and does not change what is on the screen."""
		index = core.number(self.data.get("profile"), 1)
		with Link() as link:
			entries = core.dicts(self._get(link, "/rest/v1/addons?select=url,name,enabled&profile_id=eq.%d&order=sort_order" % (
				1 if self.data.get("shared") else index)))
			settings = None
			for platform in ("home_catalog_shared", "tv"):
				settings = _first(self._get(link, "/rest/v1/rpc/sync_pull_home_catalog_settings", {"p_profile_id": index, "p_platform": platform}), "settings_json")
				if settings:
					break
			collections = _first(self._get(link, "/rest/v1/rpc/sync_pull_collections", {"p_profile_id": index}), "collections_json")
		full = full or not 0 <= time.time() - core.number(self.data.get("checked")) < DAY
		installed = {a.url: a for a in self.store.addons if not a.builtin}
		addons, failed = [], []
		for entry in entries:
			if not entry.get("enabled", True):
				continue
			addon = None
			try:
				url = core.normalise_manifest_url(core.text(entry.get("url")))
				addon = installed.get(url)
				if full or not addon:
					addon = core.Addon.install(url)
			except Exception:
				if not addon:
					failed.append(core.text(entry.get("name")) or _("An add-on"))
			if addon:
				addons.append(addon)
		rows, known = read_rows(settings)
		return {"profile": index, "addons": addons, "failed": failed, "full": full,
			"rows": rows, "known": known, "collections": read_collections(collections)}

	def forget_session(self, access):
		"""Ends only the sign-in of this receiver, other devices stay signed in."""
		with Link() as link:
			link.call("/auth/v1/logout?scope=local", {}, access)

	# The methods below run on the GUI thread.

	def choose(self, profile):
		self.data.update(profile=profile["index"], shared=profile["shared"])
		self._save()

	def apply(self, result):
		"""Take over the result of a sync. Returns True if the home page changes."""
		if not self.signed_in or result["profile"] != core.number(self.data.get("profile"), 1):
			return False
		self.synced = time.monotonic()
		changed = self.store.use_account(SOURCE, result["addons"])
		fresh = {name: result[name] for name in ("rows", "known", "collections")}
		if any(self.data.get(name) != value for name, value in fresh.items()):
			changed = True
		if changed or result["full"]:
			with self.lock:
				self.data.update(fresh)
				if result["full"]:
					self.data["checked"] = int(time.time())
				self._save()
		return changed

	def sign_out(self):
		"""Remove everything that came from the account. Returns the token to end the session with."""
		with self.lock:
			access, self.access, self.until, self.synced = self.access, None, 0, 0
			self.data = {}
			self._save()
		self.store.leave_account()
		return access

	# --- home page ---

	def layout(self):
		"""Yield (title, catalog, genre, folders) for each row. Collections have folders, others a catalog."""
		catalogs = {}
		for addon in self.store.addons:
			for catalog in addon.catalogs:
				catalogs.setdefault(key(addon.manifest["id"], catalog.type, catalog.id), catalog)
		known = set(self.data.get("known") or ())
		collections = {"collection|" + c["id"]: c for c in self.data.get("collections") or ()}
		rows = [(name, title) for name, title in self.data.get("rows") or ()]
		rows += [(name, "") for name in collections if name not in known]
		rows.sort(key=lambda row: not collections.get(row[0], {}).get("pinned"))
		found, last = [], []
		for name, title in rows:
			if name in collections:
				folders = []
				for folder in collections[name]["folders"]:
					sources = [(catalogs[s], g) for s, g in folder["sources"] if s in catalogs and usable(catalogs[s])]
					if sources:
						folders.append({"id": folder["title"], "type": "folder", "name": folder["title"], "poster": folder["cover"], "folder": sources, "collection": name})
				if folders:
					found.append((collections[name]["title"], None, None, folders))
			elif name in catalogs and usable(catalogs[name]):
				found.append((title or catalogs[name].title, catalogs[name], None, None))
		for name, catalog in catalogs.items():
			if name not in known and catalog.browsable:
				(last if catalog.addon.builtin else found).append((catalog.title, catalog, None, None))
		return found + last


def usable(catalog):
	return catalog.required <= {"genre"} and (not catalog.required or bool(catalog.extras.get("genre")))
