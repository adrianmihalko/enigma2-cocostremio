"""Stremio add-on protocol, subtitles and local storage. No Enigma2 imports here."""
import calendar
import gzip
import http.client
import itertools
import json
import os
import re
import ssl
import threading
import time
import unicodedata
from collections import OrderedDict
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from . import VERSION
from .lang import _

USER_AGENT = "CocoStremio/" + VERSION
# Catalog answers carry far more than the lists need, the rest is not kept in memory.
PREVIEW_FIELDS = ("name", "poster", "background", "description", "releaseInfo", "year", "imdbRating",
	"runtime", "genres", "genre", "behaviorHints", "videos")
LIVE_TYPES = ("tv", "events")
verify_tls = True
finished_at = 0.9  # The part of a video after which it counts as watched, a setting.
AUTOMATIC = 0.9  # Nuvio marks a video as watched here by itself.


class AddonError(Exception):
	pass


_contexts = {}


def tls_context():
	"""One shared context: each would hold its own copy of all root certificates."""
	if verify_tls not in _contexts:
		_contexts[verify_tls] = ssl.create_default_context() if verify_tls else ssl._create_unverified_context()
	return _contexts[verify_tls]


def fetch(url, timeout=15, limit=8 * 1024 * 1024):
	if urlsplit(url).scheme not in ("http", "https"):
		raise AddonError(_("Only http and https addresses work"))
	context = tls_context() if url.startswith("https") else None
	request = Request(url, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
	with urlopen(request, timeout=timeout, context=context) as response:
		data = response.read(limit + 1)
	if len(data) > limit:
		raise AddonError(_("Response is too large"))
	if data[:2] == b"\x1f\x8b":
		data = gzip.decompress(data)
	return data


_kept = threading.local()


def fetch_kept(url, timeout=15, limit=1024 * 1024):
	"""Like fetch(), but keeps the connection of this thread open for the next request.

	A new secure connection takes far longer than a poster or a list itself.
	"""
	parts = urlsplit(url)
	if parts.scheme not in ("http", "https"):
		raise AddonError(_("Only http and https addresses work"))
	connections = _kept.__dict__.setdefault("connections", {})
	key = (parts.scheme, parts.netloc, verify_tls)
	connection = connections.pop(key, None)
	while True:
		reused = connection is not None
		if not reused:
			if parts.scheme == "https":
				connection = http.client.HTTPSConnection(parts.netloc, timeout=timeout, context=tls_context())
			else:
				connection = http.client.HTTPConnection(parts.netloc, timeout=timeout)
		elif connection.sock:
			connection.sock.settimeout(timeout)
		try:
			connection.request("GET", (parts.path or "/") + ("?" + parts.query if parts.query else ""),
				headers={"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"})
			response = connection.getresponse()
			data = response.read(limit + 1)
			break
		except (OSError, http.client.HTTPException) as err:
			connection.close()
			connection = None
			# The server may have closed a kept connection. A fresh one that fails is a real error.
			if not reused or isinstance(err, TimeoutError):
				raise err if isinstance(err, OSError) else OSError(str(err))
	if len(data) > limit:
		connection.close()
		raise AddonError(_("Response is too large"))
	if response.isclosed() and connection.sock:
		while len(connections) >= 2:
			connections.pop(next(iter(connections))).close()
		connections[key] = connection
	else:
		connection.close()
	if response.status in (301, 302, 303, 307, 308):
		return fetch(url, timeout, limit)
	if response.status != 200:
		raise HTTPError(url, response.status, response.reason, response.headers, None)
	return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


def fetch_json(url, timeout=15):
	data = json.loads(fetch_kept(url, timeout, 8 * 1024 * 1024).decode("utf-8", "replace"))
	if not isinstance(data, dict):
		raise AddonError(_("Unexpected answer from add-on"))
	return data


def text(value):
	"""Add-ons are third party: accept anything and give back a clean string."""
	if value is None:
		return ""
	if isinstance(value, (list, tuple)):
		return ", ".join(text(v) for v in value)
	return str(value).replace("\x00", "").strip()


def number(value, default=0):
	try:
		return int(float(value))
	except (TypeError, ValueError, OverflowError):
		return default


def items(value):
	return value if isinstance(value, list) else []


def when_released(video):
	"""Seconds since 1970, 0 if the date is unknown."""
	released = text(video.get("released"))
	for size, form in ((19, "%Y-%m-%dT%H:%M:%S"), (10, "%Y-%m-%d")):
		try:
			return calendar.timegm(time.strptime(released[:size], form))
		except ValueError:
			continue
	return 0


def is_live(meta):
	return meta.get("type") in LIVE_TYPES


def default_addons():
	"""Addresses for the first start. Provider choices live in this file, not in code."""
	try:
		with open(os.path.join(os.path.dirname(__file__), "defaults.json"), encoding="utf-8") as handle:
			return [u for u in items(json.load(handle)) if isinstance(u, str)]
	except (OSError, ValueError):
		return []


def external_ids(meta):
	"""The ids of a title that other services know."""
	found, ident = {}, text(meta.get("id"))
	prefix, _colon, rest = ident.partition(":")
	imdb = ident if re.match(r"tt\d+$", ident) else text(meta.get("imdb_id"))
	if re.match(r"tt\d+$", imdb):
		found["imdb"] = imdb
	tmdb = number(rest) if prefix == "tmdb" and rest.isdigit() else number(meta.get("moviedb_id"))
	if tmdb > 0:
		found["tmdb"] = tmdb
	if prefix in ("kitsu", "mal", "anilist", "anidb") and rest.isdigit():
		found[prefix] = int(rest)
	return found


def idents(ident, ids):
	"""The names under which add-ons may know a title, the given one first."""
	found = [ident] + [ids[k] if k == "imdb" else "tmdb:%d" % ids[k] for k in ("imdb", "tmdb") if ids.get(k)]
	return list(dict.fromkeys(found))


def keys_of(kind, ident, ids):
	return ["%s|%s" % (kind or "movie", i) for i in idents(ident, ids)]


def place(meta, video_id):
	"""[season, episode] of a video, None for a film or if it is unknown."""
	ident, video_id = text(meta.get("id")), text(video_id)
	if meta.get("type") != "series":
		return None
	if video_id.startswith(ident + ":"):
		parts = video_id[len(ident) + 1:].split(":")
		if len(parts) <= 2 and all(p.isdigit() for p in parts):
			return [int(p) for p in (["1"] + parts)[-2:]]
	for video in dicts(meta.get("videos")):
		if str(video.get("id")) == video_id:
			episode = number(video.get("episode") or video.get("number"))
			return [number(video.get("season")), episode] if episode else None
	return None


def dicts(value):
	return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _component(value):
	return quote(str(value), safe="!'()*~")


def normalise_manifest_url(url):
	url = url.strip()
	if url.startswith("stremio://"):
		url = "https://" + url[len("stremio://"):]
	if "://" not in url:
		url = "https://" + url
	parts = urlsplit(url)
	if parts.scheme not in ("http", "https") or not parts.netloc:
		raise AddonError(_("That is not a valid add-on address"))
	url = url.split("#")[0]
	if "/manifest.json" not in url:
		url = url.rstrip("/") + "/manifest.json"
	return url


_pages = OrderedDict()  # First titles of recent catalogs, so that reopening CocoStremio is immediate.
PAGE_AGE, PAGE_COUNT = 1800, 80
PAGE_KEPT = 24 * 3600  # An older page is still shown at once, while a new one is on its way.


class Catalog:
	def __init__(self, addon, data):
		self.addon = addon
		self.type = text(data.get("type"))
		self.id = text(data.get("id"))
		self.name = text(data.get("name")) or self.id
		self.extras = {}
		self.required = set(text(n) for n in items(data.get("extraRequired")))
		for name in items(data.get("extraSupported")):
			self.extras[text(name)] = []
		for extra in dicts(data.get("extra")):
			name = text(extra.get("name"))
			self.extras[name] = [text(o) for o in items(extra.get("options"))]
			if extra.get("isRequired"):
				self.required.add(name)
		if not self.extras.get("genre") and items(data.get("genres")):
			self.extras["genre"] = [text(g) for g in data["genres"]]

	@property
	def title(self):
		return "%s - %s" % (self.name, {"movie": _("Movies"), "series": _("Series"), "tv": _("Live TV")}.get(self.type, self.type.title()))

	@property
	def browsable(self):
		return not self.required

	def load(self, skip=0, genre=None, search=None):
		extra = []
		if search:
			extra.append("search=" + _component(search))
		if genre:
			extra.append("genre=" + _component(genre))
		if skip:
			extra.append("skip=%d" % skip)
		key = (self.addon.url, self.type, self.id, "&".join(extra))
		found = _pages.get(key)
		if found and 0 <= time.monotonic() - found[0] < PAGE_AGE:
			return list(found[1])
		data = self.addon.request("catalog", self.type, self.id, key[3])
		metas = [dict({k: m[k] for k in PREVIEW_FIELDS if k in m}, id=str(m["id"]), type=text(m.get("type")) or self.type) for m in dicts(data.get("metas")) if m.get("id")]
		if metas and not search and skip < 60:
			_pages[key] = (time.monotonic(), metas)
			_pages.move_to_end(key)
			while len(_pages) > PAGE_COUNT:
				_pages.popitem(last=False)
		return list(metas)

	def cached(self, genre=None, skip=0):
		"""(page, whether it is still new) if it is at hand, without any waiting."""
		extra = ["genre=" + _component(genre)] * bool(genre) + ["skip=%d" % skip] * bool(skip)
		found = _pages.get((self.addon.url, self.type, self.id, "&".join(extra)))
		age = time.monotonic() - found[0] if found else -1
		return (list(found[1]), age < PAGE_AGE) if 0 <= age < PAGE_KEPT else (None, False)


class Addon:
	builtin = False  # Built-in add-ons are never saved or updated.
	source = ""  # The account that an add-on came from, empty if the user added it here.

	def __init__(self, url, manifest):
		if not manifest.get("id") or not manifest.get("name"):
			raise AddonError(_("This address does not contain an add-on"))
		self.url = url
		self.manifest = manifest
		self.name = text(manifest["name"])
		head, _found, query = url.partition("/manifest.json")
		self.base = head
		self.query = query if query.startswith("?") else ""
		self.catalogs = [Catalog(self, c) for c in dicts(manifest.get("catalogs"))]

	@classmethod
	def install(cls, url):
		url = normalise_manifest_url(url)
		addon = cls(url, fetch_json(url))
		hints = addon.manifest.get("behaviorHints")
		if isinstance(hints, dict) and hints.get("configurationRequired"):
			raise AddonError(_("This add-on must be configured first. Open its configure page in a browser and use the address it gives you"))
		return addon

	def request(self, resource, kind, ident, extra=""):
		path = "/".join((self.base, resource, _component(kind), _component(ident)))
		if extra:
			path += "/" + extra
		return fetch_json(path + ".json" + self.query, 25 if resource == "stream" else 15)

	def supports(self, resource, kind, ident):
		for entry in items(self.manifest.get("resources")):
			source = self.manifest
			if isinstance(entry, dict):
				if entry.get("name") != resource:
					continue
				source = dict(self.manifest, **{k: v for k, v in entry.items() if v is not None})
			elif entry != resource:
				continue
			prefixes = items(source.get("idPrefixes"))
			if kind in items(source.get("types")) and (
					not prefixes or any(str(ident).startswith(str(p)) for p in prefixes)):
				return True
		return False


SEARCHES = 10  # So many previous searches are kept.


def merge(order, names):
	"""The order, with every missing name behind the one it follows in names."""
	order = list(order)
	for position, name in enumerate(names):
		if name not in order:
			order.insert(order.index(names[position - 1]) + 1 if position else 0, name)
	return order


class Store:
	"""Installed add-ons, saved titles and playback progress."""

	def __init__(self, folder):
		self.folder = folder
		self.lock = threading.RLock()
		os.makedirs(folder, mode=0o700, exist_ok=True)
		saved = self._read("addons.json", None)
		self.first_run = saved is None
		self.addons = self._load(saved)
		self.aside = self._load(self._read("addons-aside.json", None))
		library = self._read("library.json", {})
		self.library = library if isinstance(library, dict) else {}
		self.listener = None  # Called with every change of the progress.
		# Watched marks from accounts: {service: {"items": {title: {episode: time}}, "same": {title: title}}}
		seen = self._read("watched.json", {})
		self.seen = seen if isinstance(seen, dict) else {}
		# My list of the account, {type|id: {"meta": {...}, "t": time}}. Titles saved on this receiver stay in the library.
		listed = self._read("list.json", {})
		self.listed = {k: v for k, v in listed.items() if isinstance(v, dict) and isinstance(v.get("meta"), dict)} if isinstance(listed, dict) else {}
		self._list_index = None  # Every id under which a title of that list is known.
		# The home page on this receiver, {"order": [row], "hidden": [row], "removed": [row]}. Never sent anywhere.
		self.home = self._arrangement("home.json")
		self.search = self._arrangement("search.json")  # The same for the rows of a search.
		self.searches = [text(q) for q in items(self._read("searches.json", [])) if text(q)][:SEARCHES]  # Newest first, only kept here.
		self.list_shared = lambda: False  # Whether My list is shared with an account now.

	@staticmethod
	def _load(saved):
		found = []
		for entry in dicts(saved):
			try:
				addon = Addon(entry["url"], entry["manifest"])
				addon.source = text(entry.get("source"))
				found.append(addon)
			except (KeyError, AddonError, TypeError, AttributeError):
				continue
		return found

	@staticmethod
	def _entries(addons):
		return [dict({"url": a.url, "manifest": a.manifest}, **({"source": a.source} if a.source else {})) for a in addons if not a.builtin]

	def _read(self, name, default):
		try:
			with open(os.path.join(self.folder, name), encoding="utf-8") as handle:
				return json.load(handle)
		except (OSError, ValueError):
			return default

	def _write(self, name, data):
		# Add-on addresses often contain personal keys, so keep them owner-only.
		path = os.path.join(self.folder, name)
		with self.lock:
			fd = os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
			with os.fdopen(fd, "w", encoding="utf-8") as handle:
				json.dump(data, handle)
			os.replace(path + ".new", path)

	def save_addons(self):
		self.first_run = False
		self._write("addons.json", self._entries(self.addons))

	def add(self, addon):
		for index, old in enumerate(self.addons):
			if old.url == addon.url:
				addon.source = old.source
				self.addons[index] = addon
				break
		else:
			self.addons.append(addon)
		self.save_addons()

	def use_account(self, source, addons):
		"""Use the list of an account. Add-ons from this receiver are set aside until leave_account()."""
		own = [a for a in self.addons if not a.builtin and a.source != source]
		if own:
			urls = {a.url for a in own}
			self.aside = [a for a in self.aside if a.url not in urls] + own
			self._write("addons-aside.json", self._entries(self.aside))
		fresh = []
		for addon in addons:
			if all(addon.url != a.url for a in fresh):
				if addon in own:
					addon = Addon(addon.url, addon.manifest)
				addon.source = source
				fresh.append(addon)
		fresh = [a for a in self.addons if a.builtin] + fresh
		describe = lambda found: [(a.url, a.source, a.manifest) for a in found]
		if describe(fresh) == describe(self.addons):
			return False
		self.addons = fresh
		self.save_addons()
		return True

	def leave_account(self):
		self.addons = [a for a in self.addons if a.builtin or not a.source]
		urls = {a.url for a in self.addons}
		self.addons += [a for a in self.aside if a.url not in urls]
		self.save_addons()
		self.aside = []
		self._write("addons-aside.json", [])

	def remove(self, addon):
		self.addons = [a for a in self.addons if a is not addon]
		self.save_addons()

	def move(self, index, delta):
		target = index + delta
		if 0 <= index < len(self.addons) and 0 <= target < len(self.addons):
			self.addons[index], self.addons[target] = self.addons[target], self.addons[index]
			self.save_addons()
			return target
		return index

	def supporting(self, resource, kind, ident):
		found = [a for a in self.addons if a.supports(resource, kind, ident)]
		if not found and resource == "meta":
			# Nuvio has its own source of details, so an account may lack an add-on for them.
			found = [a for a in self.aside if a.supports(resource, kind, ident)]
		return found

	# --- library ---

	def entry(self, meta):
		return self.library.get("%s|%s" % (meta.get("type"), meta.get("id")), {})

	@staticmethod
	def _short(meta):
		return {k: meta[k] for k in (
			"id", "type", "name", "poster", "background", "description",
			"releaseInfo", "imdbRating", "runtime", "genres") if meta.get(k)}

	def _touch(self, meta):
		key = "%s|%s" % (meta.get("type"), meta.get("id"))
		entry = self.library.setdefault(key, {"videos": {}})
		entry["meta"] = self._short(meta)
		self._describe(entry, meta)
		entry["time"] = int(time.time())
		return entry

	@staticmethod
	def _describe(entry, meta):
		aired = [v for v in dicts(meta.get("videos")) if number(v.get("season")) and text(v.get("released"))[:10] <= time.strftime("%Y-%m-%d")]
		if aired:
			entry["episodes"] = len(aired)
		entry["ids"] = dict(entry.get("ids") or {}, **external_ids(meta))

	def save_library(self):
		self._write("library.json", self.library)

	# --- home page ---

	def _arrangement(self, name):
		saved = self._read(name, {})
		return {k: [text(n) for n in items(saved.get(k))] if isinstance(saved, dict) else [] for k in ("order", "hidden", "removed")}

	def visible_rows(self, names, page="home"):
		saved = getattr(self, page)
		return [n for n in merge(saved["order"], names) if n in names and n not in saved["hidden"] and n not in saved["removed"]]

	def save_rows(self, page, order, hidden, removed=()):
		"""Rows that are not there now, for example those of an account, keep their place. The page is "home" or "search"."""
		saved, known = getattr(self, page), set(order) | set(removed)
		kept = {k: [n for n in saved[k] if n not in known] for k in ("hidden", "removed")}
		saved = {"order": merge(order, saved["order"]), "hidden": kept["hidden"] + list(hidden), "removed": kept["removed"] + list(removed)}
		setattr(self, page, saved)
		self._write(page + ".json", saved)

	def remember_search(self, query):
		query = " ".join(query.split())
		if query:
			self.searches = ([query] + [q for q in self.searches if fold(q) != fold(query)])[:SEARCHES]
			self._write("searches.json", self.searches)

	def forget_search(self, query=None):
		"""Without a query all of them."""
		self.searches = [q for q in self.searches if query is not None and q != query]
		self._write("searches.json", self.searches)

	# --- my list ---

	def _list_names(self, meta):
		"""Where a title is in the list of the account, also under another id."""
		if not self.listed or not self.list_shared():
			return []
		if self._list_index is None:
			self._list_index = {}
			for name, saved in self.listed.items():
				kind, _bar, ident = name.partition("|")
				for other in keys_of(kind, ident, external_ids(saved["meta"])):
					self._list_index.setdefault(other, []).append(name)
		kind = meta.get("type") or "movie"
		ids = dict(self.entry(dict(meta, type=kind)).get("ids") or {}, **external_ids(meta))
		return list(dict.fromkeys(n for other in keys_of(kind, text(meta.get("id")), ids) for n in self._list_index.get(other, ())))

	def is_saved(self, meta):
		return bool(self.entry(dict(meta, type=meta.get("type") or "movie")).get("saved") or self._list_names(meta))

	def save_list(self):
		self._write("list.json", self.listed)

	def list_put(self, meta, when):
		short = dict(self._short(meta), type=text(meta.get("type")), id=text(meta.get("id")))
		if meta.get("moviedb_id") or meta.get("imdb_id"):  # To find it again under its other id.
			short.update({k: meta[k] for k in ("moviedb_id", "imdb_id") if meta.get(k)})
		self.listed["%s|%s" % (short["type"], short["id"])] = {"meta": short, "t": when}
		self._list_index = None

	def list_drop(self, name):
		self._list_index = None
		return self.listed.pop(name, None)

	def list_clear(self):
		self.listed, self._list_index = {}, None

	def toggle_saved(self, meta):
		"""With an account that shares its list, new titles go there. Otherwise they stay on this receiver."""
		meta = dict(meta, type=meta.get("type") or "movie")
		entry, names, now = self.entry(meta), self._list_names(meta), int(time.time() * 1000)
		if entry.get("saved") or names:
			if entry.get("saved"):
				entry["saved"] = False
				self.save_library()
			gone = [self.list_drop(n)["meta"] for n in names]
			if gone:
				self.save_list()
			for old in gone:
				self._tell("unlist", old, "", t=now)
			return False
		if self.list_shared() and meta["type"] in ("movie", "series"):
			self._list(meta, now)
			self.save_list()
			return True
		entry = self._touch(meta)
		entry["saved"], entry["saved_t"] = True, now
		self.save_library()
		return True

	def _list(self, meta, now):
		self.list_put(meta, now)
		self._tell("list", meta, "", t=now, saved=self._short(meta))

	def keep_here(self, meta, when):
		"""A title that did not reach the account before signing out."""
		entry = self.library.setdefault("%s|%s" % (meta.get("type"), meta.get("id")), {"videos": {}, "time": when // 1000})
		entry.setdefault("meta", self._short(meta))
		entry["saved"], entry["saved_t"] = True, when

	def own_saved(self):
		"""Titles saved on this receiver that are not in the list of the account."""
		return [m for m in self._metas("saved") if m.get("type") in ("movie", "series") and not self._list_names(m)]

	def share_saved(self):
		"""Copy the titles saved on this receiver to the list of the account."""
		found = self.own_saved()
		now = int(time.time() * 1000)
		for position, meta in enumerate(found):
			self._list(meta, now - position)
		if found:
			self.save_list()
		return len(found)

	def progress(self, meta, video_id):
		entry = self.entry(meta)
		state = entry.get("videos", {}).get(video_id, {})
		if self.seen and not state.get("done"):
			when = self._seen_at(meta, entry, place(meta, video_id))
			if when and when > self._time(entry, video_id):
				return dict(state, pos=0, share=0, done=True)
		return state

	def watched(self, meta):
		"""A film that was seen, or a series of which every episode was."""
		meta = dict(meta, type=meta.get("type") or "movie")
		entry = self.entry(meta)
		if meta["type"] != "series":
			return any(v.get("done") for v in entry.get("videos", {}).values()) or bool(self.progress(meta, meta.get("id")).get("done"))
		done = set()
		for video, state in entry.get("videos", {}).items():
			spot = place(meta, video)
			if state.get("done") and (not spot or spot[0]):
				done.add("%d:%d" % tuple(spot) if spot else video)
		undone = {"%d:%d" % tuple(place(meta, v)): self._time(entry, v) for v, state in entry.get("videos", {}).items() if not state.get("done") and place(meta, v)}
		for spots in self._seen(meta, entry):
			if spots.get("", 0) > max(undone.values(), default=0):
				return True
			done.update(s for s, when in spots.items() if s and not s.startswith("0:") and when > undone.get(s, 0))
		return len(done) >= entry.get("episodes", 1 << 30)

	def last_video(self, meta):
		"""The video that was played last, here or elsewhere."""
		entry = self.entry(meta)
		last, when = entry.get("last"), self._time(entry, entry.get("last"))
		# Many can have the same time, then the last episode counts.
		newest = max(((t, [int(n) for n in s.split(":")]) for spots in self._seen(meta, entry) for s, t in spots.items() if s), default=None)
		if newest and newest[0] > when:
			for video in dicts(meta.get("videos")):
				if [number(video.get("season")), number(video.get("episode") or video.get("number"))] == newest[1]:
					return str(video.get("id"))
		return last

	def _tell(self, op, meta, video_id, final=True, **values):
		if self.listener:
			ids = dict(self.entry(meta).get("ids") or {}, **external_ids(meta))
			self.listener(dict({"op": op, "type": meta.get("type"), "id": text(meta.get("id")), "ids": ids, "name": text(meta.get("name")),
				"video": video_id, "spot": place(meta, video_id), "pos": 0, "dur": 0, "done": False, "t": int(time.time() * 1000)}, **values), final)

	def set_progress(self, meta, video_id, position, duration, final=True):
		entry = self._touch(meta)
		was = entry["videos"].get(video_id, {}).get("done") or self.progress(meta, video_id).get("done")
		done = bool(duration) and position >= duration * finished_at
		now = int(time.time() * 1000)
		entry["videos"][video_id] = {"pos": 0 if done else int(position), "dur": int(duration), "done": done, "t": now}
		entry["last"] = video_id
		# A finished episode still counts as "in progress" for the series.
		entry["watching"] = not done or meta.get("type") == "series"
		self._plan(entry, meta)
		self.save_library()
		self._tell("unwatched" if was and not done and not position else "progress", meta, video_id, final, pos=int(position), dur=int(duration), done=done, t=now)

	def mark(self, meta, video_ids, done):
		"""Mark several episodes at once. Returns how many changed."""
		wanted = [v for v in video_ids if bool(self.progress(meta, v).get("done")) != done]
		if not wanted:
			return 0
		entry, now = self._touch(meta), int(time.time() * 1000)
		for video in wanted:
			entry["videos"][video] = {"pos": 0, "dur": 1, "done": done, "t": now}
		if done:  # The last one may have been watched before. It is where the viewer is now.
			entry["videos"].setdefault(video_ids[-1], {"pos": 0, "dur": 1, "done": True})["t"] = now
		entry["last"] = video_ids[-1] if done else wanted[0]
		entry["watching"] = True
		self._plan(entry, meta)
		self.save_library()
		spots = [s for s in (place(meta, v) for v in wanted) if s]
		if spots:
			self._tell("marks", meta, "", spots=spots, done=done, t=now)
		return len(wanted)

	# --- the next episode ---

	def upcoming(self, meta):
		"""The episode to go on with: the last one if it is unfinished, otherwise the next that was not watched.

		Needs the episodes of the series. The episode may not be out yet. None if there is no other."""
		seasons = episodes(meta)
		videos = [v for season, found in seasons if season for v in found]
		last = self.last_video(meta)
		if not last:
			return None
		if not self.progress(meta, last).get("done"):
			return next((v for _season, found in seasons for v in found if v["id"] == last), None)
		position = next((i for i, v in enumerate(videos) if v["id"] == last), None)
		if position is None:  # A special.
			return next((v for v in videos if not self.progress(meta, v["id"]).get("done")), None)
		following = videos[position + 1:]
		fresh = next((v for v in following if not self.progress(meta, v["id"]).get("done")), None)
		if fresh and is_released(fresh):
			return fresh
		# Everything that is out was watched before. If the last one was played, not only marked, somebody watches it again.
		again = self.entry(meta).get("videos", {}).get(last, {}).get("dur", 0) > 1
		return next((v for v in following[:1] if again and is_released(v)), fresh)

	def _plan(self, entry, meta):
		if meta.get("type") != "series" or not dicts(meta.get("videos")):
			entry.pop("next", None)
			return
		video = self.upcoming(meta)
		entry["next"] = {"after": entry.get("last"), "done": bool(video and self.progress(meta, video["id"]).get("done")), "video": video and {
			"id": video["id"], "season": number(video.get("season")), "episode": number(video.get("episode") or video.get("number")),
			"title": text(video.get("title") or video.get("name")), "released": text(video.get("released"))}}

	def next_known(self, entry):
		"""Whether the stored next episode still fits what was watched."""
		plan = entry.get("next")
		if not plan or plan["after"] != entry.get("last"):
			return False
		video = plan["video"]
		return not video or bool(self.progress(entry["meta"], video["id"]).get("done")) == plan["done"]

	def learn(self, meta):
		"""Take over the current episodes of a series. Returns whether that changed anything."""
		entry = self.entry(meta)
		if not entry:
			return False
		before = entry.get("next"), entry.get("episodes")
		entry["looked"] = int(time.time())
		if dicts(meta.get("videos")):
			self._describe(entry, meta)
			self._plan(entry, meta)
		return before != (entry.get("next"), entry.get("episodes"))

	def outdated(self, age, limit):
		"""Series in progress whose episodes should be read again, the longest waiting first."""
		now = time.time()
		found = [e for e in self.library.values() if e.get("watching") and e.get("meta") and e["meta"].get("type") == "series"
			and not 0 <= now - e.get("looked", 0) < (age if self.next_known(e) else 600)]
		found.sort(key=lambda e: (self.next_known(e), e.get("looked", 0) if self.next_known(e) else -e.get("time", 0)))
		return [e["meta"] for e in found[:limit]]

	def next_line(self, meta):
		"""What opening a title under "Continue watching" goes on with."""
		entry = self.entry(meta)
		if not entry:
			return ""
		if meta.get("type") == "series":
			video = entry["next"]["video"] if self.next_known(entry) else None
			if not video:
				return ""
			line = "%dx%02d  %s" % (video["season"], video["episode"], video_title(video))
			state = self.progress(meta, video["id"])
		else:
			line, state = "", self.progress(meta, entry.get("last") or meta.get("id"))
		if state.get("pos"):
			line += _("   (at %s)") % clock(state["pos"])
		elif state.get("share"):
			line += _("   (at %s)") % ("%d%%" % (state["share"] * 100))
		return line.strip()

	def forget_progress(self, meta):
		entry = self.entry(meta)
		entry["watching"] = False
		self.save_library()
		if entry.get("last"):
			self._tell("forget", meta, entry["last"])

	# --- what was watched elsewhere ---

	@staticmethod
	def _time(entry, video_id):
		"""When a video was played here, in milliseconds. Older versions only kept the time of the title."""
		state = entry.get("videos", {}).get(video_id)
		if not state:
			return 0
		return state.get("t") or (entry.get("time", 0) * 1000 if entry.get("last") == video_id else 0)

	def find(self, kind, ident, ids):
		"""The entry of a title, also if it is known here under another id."""
		names = keys_of(kind, ident, ids)
		for name in names:
			if name in self.library:
				return self.library[name]
		for name, entry in list(self.library.items()):
			if name.startswith(kind + "|") and entry.get("ids") and set(keys_of(kind, name.partition("|")[2], entry["ids"])) & set(names):
				return entry
		return None

	def _seen(self, meta, entry):
		"""The watched marks {episode: time} of a title, one dictionary for each service that has any."""
		names = keys_of(meta.get("type"), text(meta.get("id")), dict(entry.get("ids") or {}, **external_ids(meta)))
		for service in self.seen.values():
			for name in names:
				spots = service["items"].get(service["same"].get(name, name))
				if spots:
					yield spots
					break

	def _seen_at(self, meta, entry, spot):
		if meta.get("type") == "series" and not spot:
			return 0
		return max((spots.get("%d:%d" % tuple(spot) if spot else "", 0) for spots in self._seen(meta, entry)), default=0)

	def save_seen(self):
		self._write("watched.json", self.seen)

	def drop_seen(self, service, save=True):
		if self.seen.pop(service, None) is not None and save:
			self.save_seen()

	def _marks(self, service):
		return self.seen.setdefault(service, {"items": {}, "same": {}})

	def see_title(self, service, kind, ids, spots):
		"""Replace all marks of a title."""
		names, marks = keys_of(kind, idents("", ids)[1], ids), self._marks(service)
		marks["items"].pop(names[0], None)
		if spots:
			marks["items"][names[0]] = spots
			marks["same"].update({name: names[0] for name in names[1:]})

	def _local(self, item):
		"""(entry, video id) for an item from an account."""
		entry = self.find(item["type"], item["id"], item["ids"])
		if not entry or not entry.get("meta"):
			return None, ""
		ident = entry["meta"]["id"]
		if item.get("video") and ident == item["id"]:
			return entry, item["video"]
		if not item["spot"]:
			return entry, ident
		for video in entry["videos"]:
			if place(entry["meta"], video) == item["spot"]:
				return entry, video
		return entry, "%s:%d:%d" % (ident, item["spot"][0], item["spot"][1])

	def see(self, service, item):
		entry, video = self._local(item)
		state = entry["videos"].get(video) if entry else None
		if state and not state.get("done"):
			when = self._time(entry, video)
			if state.get("dur") and state["pos"] >= state["dur"] * AUTOMATIC and abs(item["t"] - when) < 600000:
				return  # Nuvio's own mark for what was just played here. The setting here asks for more.
			if item["t"] > when:
				state.update(pos=0, share=0, done=True, t=item["t"])
		spot = "%d:%d" % tuple(item["spot"]) if item["spot"] else ""
		self._marks(service)["items"].setdefault("%s|%s" % (item["type"], item["id"]), {})[spot] = item["t"]

	def unsee(self, service, item):
		name = "%s|%s" % (item["type"], item["id"])
		spots = self._marks(service)["items"].get(name, {})
		spots.pop("%d:%d" % tuple(item["spot"]) if item["spot"] else "", None)
		if not spots:
			self._marks(service)["items"].pop(name, None)
		entry, video = self._local(item)
		state = entry["videos"].get(video) if entry else None
		if state and state.get("done") and self._time(entry, video) <= item["t"]:
			state["done"] = False

	def take(self, item, meta=None):
		"""Take over a position from an account, unless something newer happened here."""
		entry, video = self._local(item)
		if not entry:
			if not meta:
				return
			fresh = self._touch(meta)
			fresh["time"] = 0
			entry, video = self._local(item)
		if item["t"] <= self._time(entry, video):
			return
		old = entry["videos"].get(video, {})
		length = int(item["dur"] or old.get("dur", 0))
		share = item.get("share", 0)
		position = int(item["pos"] or share * length)
		entry["videos"][video] = {"pos": 0 if item["done"] else position, "dur": length, "done": item["done"], "t": item["t"]}
		if share and not position and not item["done"]:
			entry["videos"][video]["share"] = share  # The length is not known yet.
		if item["t"] > entry.get("time", 0) * 1000:
			entry["time"], entry["last"] = item["t"] // 1000, video
			entry["watching"] = not item["done"] or item["type"] == "series"

	def gone(self, item):
		"""A position was removed elsewhere."""
		entry, video = self._local(item)
		state = entry["videos"].get(video) if entry else None
		if state and entry.get("watching") and not state.get("done") and self._time(entry, video) <= item["t"]:
			state.update(pos=0, share=0)
			if entry.get("last") == video:
				entry["watching"] = False

	def _metas(self, flag):
		found = [e for e in self.library.values() if e.get(flag) and e.get("meta")]
		return [e["meta"] for e in sorted(found, key=lambda e: -e.get("time", 0))]

	def watching(self):
		"""Titles to go on with. A series without a next episode comes back when one is out."""
		found = []
		for entry in list(self.library.values()):
			meta = entry.get("meta")
			if not entry.get("watching") or not meta:
				continue
			when = entry.get("time", 0)
			if meta.get("type") != "series":
				if self.watched(meta):
					continue
			elif self.next_known(entry):
				video = entry["next"]["video"]
				if not video or not is_released(video):
					continue
				if video["id"] != entry.get("last"):
					when = max(when, when_released(video))  # A new episode comes to the front.
			found.append((when, meta))
		return [meta for _when, meta in sorted(found, key=lambda f: -f[0])]

	def saved(self):
		found = [(e.get("saved_t") or e.get("time", 0) * 1000, e["meta"]) for e in self.library.values() if e.get("saved") and e.get("meta")]
		if self.listed and self.list_shared():
			found = [f for f in found if not self._list_names(f[1])] + [(e["t"], e["meta"]) for e in self.listed.values()]
		return [meta for _when, meta in sorted(found, key=lambda f: -f[0])]


# --- metadata -------------------------------------------------------------

# Asked while somebody types. It is quick and knows parts of words. Installed add-ons are only asked for a finished
# search, because some of them pay for each one, for example those that use AI.
SUGGESTIONS = "https://v3-cinemeta.strem.io/manifest.json"


def suggest(query):
	"""Films and series in turn, for a word that may be unfinished."""
	addon = Addon(SUGGESTIONS, {"id": "suggestions", "name": "Cinemeta"})
	found, error = [], None
	for kind in ("movie", "series"):
		try:
			found.append(Catalog(addon, {"type": kind, "id": "top"}).load(search=query))
		except Exception as err:
			error = err
	if error and not any(found):
		raise error
	return [m for pair in itertools.zip_longest(*found) for m in pair if m]


def fold(value):
	"""Small letters without accents, for comparing titles."""
	return "".join(c for c in unicodedata.normalize("NFKD", text(value).lower()) if not unicodedata.combining(c))


def best_first(metas, query):
	"""Titles that begin with the query, then those with a word that does, then the rest. Each title once."""
	query, seen, ranked = fold(query).strip(), set(), ([], [], [])
	for meta in metas:
		if (meta.get("type"), meta["id"]) not in seen:
			seen.add((meta.get("type"), meta["id"]))
			name = fold(meta.get("name"))
			ranked[0 if name.startswith(query) else 1 if re.search(r"\b" + re.escape(query), name) else 2].append(meta)
	return ranked[0] + ranked[1] + ranked[2]


def load_meta(addons, kind, ident):
	error = None
	for addon in addons:
		try:
			meta = addon.request("meta", kind, ident).get("meta")
			if isinstance(meta, dict) and meta.get("id"):
				return meta
		except Exception as err:
			error = err
	if error:
		raise error
	return None


def directors(kind, ident):
	"""From Cinemeta, because some add-ons list assistants as directors. Empty if it does not know them."""
	if kind not in ("movie", "series") or not re.match(r"tt\d+$", text(ident)):
		return []
	meta = Addon(SUGGESTIONS, {"id": "suggestions", "name": "Cinemeta"}).request("meta", kind, ident).get("meta")
	return names(meta.get("director")) if isinstance(meta, dict) else []


def summary(meta):
	years = text(meta.get("releaseInfo") or meta.get("year"))
	if meta.get("type") == "movie":
		years = years.rstrip("-\u2013 ")  # Some add-ons write "2021-" as if a film went on.
	parts = [years, text(meta.get("runtime"))]
	if meta.get("imdbRating"):
		parts.append("IMDb " + text(meta["imdbRating"]))
	parts.append(text(items(meta.get("genres") or meta.get("genre"))[:3]))
	return "   ".join(p for p in parts if p)


def episodes(meta):
	"""Return [(season, [video, ...])] with the specials last."""
	seasons = {}
	for video in dicts(meta.get("videos")):
		if video.get("id"):
			seasons.setdefault(number(video.get("season")), []).append(dict(video, id=str(video["id"])))
	for videos in seasons.values():
		videos.sort(key=lambda v: number(v.get("episode") or v.get("number")))
	return sorted(seasons.items(), key=lambda s: (s[0] == 0, s[0]))


def is_released(video):
	released = text(video.get("released"))
	return not released or released[:19] <= time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def video_title(video):
	return text(video.get("title") or video.get("name")) or _("Episode %d") % number(video.get("episode"))


def image_url(url, width):
	"""Choose the smallest version that image servers offer for this use."""
	url = re.sub(r"(image\.tmdb\.org/t/p/)[^/]+/", r"\1%s/" % ("w185" if width < 200 else "w300" if width < 400 else "w780" if width < 800 else "w1280"), text(url))
	return re.sub(r"(images\.metahub\.space/(?:poster|background)/)[^/]+/", r"\1%s/" % ("small" if width < 700 else "medium"), url)


def names(value):
	"""A list of people. Add-ons send a list or one line of text."""
	found = value if isinstance(value, list) else text(value).split(",")
	return list(dict.fromkeys(n for n in (text(v.get("name") if isinstance(v, dict) else v) for v in found) if n and n != "N/A"))


def trailers(meta):
	"""YouTube ids of the trailers."""
	found = [text(t.get("source") or t.get("ytId")) for t in dicts(meta.get("trailers")) + dicts(meta.get("trailerStreams"))]
	return list(dict.fromkeys(i for i in found if re.match(r"[\w-]{11}$", i)))


# --- intro, recap and credits ----------------------------------------------

SEGMENTS = "https://api.introdb.app/segments"


def load_segments(meta, video_id):
	"""[(kind, start, end)] in seconds from introdb.app. Only episodes and films with an IMDb id are known there."""
	ids, spot = external_ids(meta), place(meta, video_id)
	if not ids.get("imdb") or (meta.get("type") == "series" and (not spot or not spot[0])) or meta.get("type") not in ("movie", "series"):
		return []
	where = "&season=%d&episode=%d" % tuple(spot) if spot else "&is_movie=true"
	data = json.loads(fetch("%s?imdb_id=%s%s" % (SEGMENTS, ids["imdb"], where), 10, 65536).decode("utf-8", "replace"))
	found = {}
	for name in ("intro", "recap", "outro", "post_credits"):
		part = data.get(name) if isinstance(data, dict) else None
		try:
			start, end = float(part["start_sec"]), float(part["end_sec"])
		except (TypeError, KeyError, ValueError):
			continue
		if 0 <= start < end < 86400:
			found[name] = (start, end)
	extra = found.pop("post_credits", None)
	if spot is None:
		# Behind the credits of a film there is nothing to go to, unless it has a scene there.
		credits = found.pop("outro", None)
		if credits and extra and extra[0] > credits[0]:
			found["outro"] = (credits[0], extra[0])
	return [(kind, start, end) for kind, (start, end) in found.items()]


# --- streams --------------------------------------------------------------

class Stream:
	def __init__(self, addon_name, data):
		self.addon_name = addon_name
		self.data = data
		self.name = text(data.get("name")) or addon_name
		self.description = text(data.get("description") or data.get("title"))
		self.hints = data.get("behaviorHints") if isinstance(data.get("behaviorHints"), dict) else {}
		self._known = None

	@property
	def traits(self):
		if self._known is None:
			self._known = _traits(self)
		return self._known

	@property
	def group(self):
		"""Streams of the same release type share this across episodes."""
		return text(self.hints.get("bingeGroup"))

	@property
	def label(self):
		line = " ".join(self.name.split())
		detail = " ".join(self.description.split())
		return "%s   %s" % (line, detail) if detail else line

	def address(self):
		"""Return the video address for the player, or None if this is not a plain video link."""
		url = self.data.get("url")
		if isinstance(url, str) and url.startswith(("http://", "https://")):
			return url.split("#")[0] + self._headers()
		return None

	def _headers(self):
		proxy = self.hints.get("proxyHeaders")
		request = proxy.get("request") if isinstance(proxy, dict) else None
		if not isinstance(request, dict):
			return ""
		# Enigma2 splits this list on "&", so such values cannot be passed on.
		pairs = ["%s=%s" % (k, v) for k, v in request.items()
			if not re.search(r"[&=\r\n]", str(k)) and not re.search(r"[&\r\n]", str(v))]
		pairs.sort(key=lambda p: not p.lower().startswith("user-agent="))
		pairs = [re.sub(r"(?i)^user-agent=", "User-Agent=", p) for p in pairs]
		return "#" + "&".join(pairs) if pairs else ""


FLAGS = {"HU": "hun", "GB": "eng", "US": "eng", "DE": "ger", "AT": "ger", "FR": "fre", "ES": "spa", "MX": "spa", "IT": "ita", "NL": "dut",
	"PL": "pol", "CZ": "cze", "SK": "slo", "RO": "rum", "RS": "scc", "HR": "hrv", "SI": "slv", "PT": "por", "BR": "por", "TR": "tur",
	"GR": "gre", "SA": "ara", "AE": "ara", "RU": "rus", "SE": "swe", "DK": "dan", "NO": "nor", "FI": "fin"}
SPOKEN = {"hun": "hungarian magyar", "eng": "english", "ger": "german deutsch", "fre": "french français francais vostfr",
	"spa": "spanish español espanol castellano latino", "ita": "italian italiano", "dut": "dutch", "pol": "polish polski", "cze": "czech",
	"slo": "slovak", "rum": "romanian", "scc": "serbian", "hrv": "croatian", "slv": "slovenian", "por": "portuguese português portugues dublado",
	"tur": "turkish", "gre": "greek", "ara": "arabic", "rus": "russian", "swe": "swedish", "dan": "danish", "nor": "norwegian", "fin": "finnish"}
# Short codes count in capitals only, "por" and "rum" are words too.
SHORT = {"hun": "HUN", "eng": "ENG", "ger": "GER DEU", "fre": "FRE FRA VFF", "spa": "SPA ESP", "ita": "ITA", "dut": "DUT NLD", "pol": "POL",
	"cze": "CZE CES", "slo": "SLK SLO", "rum": "RUM RON", "scc": "SRP", "hrv": "HRV", "slv": "SLV", "por": "POR", "tur": "TUR", "gre": "GRE",
	"rus": "RUS", "swe": "SWE", "dan": "DAN", "nor": "NOR", "fin": "FIN"}
_words = {word: code for code, words in SPOKEN.items() for word in words.split()}
_codes = {word: code for code, words in SHORT.items() for word in words.split()}
_RESOLUTIONS = ((2160, r"(?:3840x)?2160p?|4k|uhd"), (1440, r"(?:2560x)?1440p|2k"), (1080, r"(?:1920x)?1080[pi]?|fhd|full ?hd"), (720, r"(?:1280x)?720p?"),
	(480, r"(?:360|480|540|576)[pi]?|sd"))
_SIZE = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*([KMGT])i?B(?![\w/])", re.I)


def _within(words, line):
	return re.search(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])" % words, line, re.I)


def _traits(stream):
	"""(lines, bytes, languages) as far as the add-on tells them. 0 and an empty set mean unknown."""
	own = "\n".join((stream.name, stream.description, text(stream.hints.get("filename"))))
	lines = next((n for n, words in _RESOLUTIONS if _within(words, own)), 0)
	size = number(stream.hints.get("videoSize"))
	if size <= 0:
		match = _SIZE.search(own)
		size = int(float(match.group(1).replace(",", ".")) * 1024 ** (" KMGT".index(match.group(2).upper()))) if match else 0
	flags = re.findall("[\U0001f1e6-\U0001f1ff]{2}", own)
	found = {FLAGS.get("".join(chr(ord(c) - 0x1f1e6 + 65) for c in flag)) for flag in flags} - {None}
	for word in re.findall(r"[^\W\d_]{3,}", own):
		found.add(_codes.get(word) or _words.get(word.lower()))
	found.discard(None)
	return lines, size, found


def arrange(streams, order="", limit=0, language=""):
	"""Leave out what is above the limit, then sort. Equal streams keep the sequence of the add-ons."""
	streams = [s for s in streams if not limit or s.traits[0] <= limit]
	last = float("inf")
	keys = {
		"quality": lambda s: (-s.traits[0], language not in s.traits[2]),
		"language": lambda s: language not in s.traits[2],
		"large": lambda s: -s.traits[1],
		"small": lambda s: s.traits[1] or last}
	return sorted(streams, key=keys[order]) if order in keys else streams


def alike(streams, old, complete):
	"""The stream for the next episode that fits the one before. Without a common release type only when all add-ons answered."""
	for stream in streams:
		if old.group and stream.group == old.group:
			return stream
	if complete and old.traits[0]:
		for stream in streams:
			if stream.addon_name == old.addon_name and stream.traits[0] == old.traits[0]:
				return stream
	return None


def load_streams(addon, kind, video_id):
	data = addon.request("stream", kind, video_id)
	found = [Stream(addon.name, s) for s in dicts(data.get("streams"))]
	for stream in found:
		stream.traits  # Worked out here, in the background: there can be hundreds.
	return found


# --- subtitles ------------------------------------------------------------

def load_subtitle_list(addons, kind, video_id, stream=None):
	found = [s for s in dicts(stream.data.get("subtitles"))] if stream else []
	extra = []
	if stream:
		if stream.hints.get("videoHash"):
			extra.append("videoHash=" + _component(stream.hints["videoHash"]))
		if stream.hints.get("videoSize"):
			extra.append("videoSize=" + _component(stream.hints["videoSize"]))
		if stream.hints.get("filename"):
			extra.append("filename=" + _component(stream.hints["filename"]))
	for addon in addons:
		try:
			found += dicts(addon.request("subtitles", kind, video_id, "&".join(extra)).get("subtitles"))
		except Exception as err:
			print("[CocoStremio] subtitles from %s failed: %s" % (addon.name, type(err).__name__))
	return [s for s in found if s.get("url")]


_TIMING = re.compile(
	r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")


def parse_subtitles(data):
	"""Parse SRT or WebVTT into a sorted list of (start, end, text), in seconds."""
	if isinstance(data, bytes):
		for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1250", "latin-1"):
			try:
				data = data.decode(encoding)
				break
			except UnicodeDecodeError:
				continue
	cues = []
	current = None
	for line in data.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
		match = _TIMING.search(line)
		if match:
			g = match.groups()
			start, end = (
				int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0
				for h, m, s, ms in (g[:4], g[4:]))
			current = (start, end, [])
			cues.append(current)
		elif not line.strip():
			current = None
		elif current:
			current[2].append(re.sub(r"<[^>]*>|\{\\[^}]*\}", "", line).strip())
	return sorted((s, e, "\n".join(t)) for s, e, t in cues if any(t))


def subtitle_at(cues, starts, position):
	from bisect import bisect_right
	index = bisect_right(starts, position)
	# Overlapping cues are rare, looking back a few is enough.
	lines = [c[2] for c in cues[max(0, index - 4):index] if c[1] > position]
	return "\n".join(lines)


def clock(seconds):
	seconds = max(0, int(seconds))
	return "%d:%02d:%02d" % (seconds // 3600, seconds // 60 % 60, seconds % 60)
