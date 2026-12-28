"""Keep playback positions and watched marks in step with Nuvio and Simkl, and My list with Nuvio. No Enigma2 imports here.

Changes on this receiver go into a queue in flash, so nothing is lost without a connection. The newer
change wins on both sides. What was watched before an account was connected is not uploaded.
"""
import calendar
import contextlib
import threading
import time

from . import core, nuvio, simkl

KINDS = ("movie", "series")
DAY = 24 * 3600 * 1000
TITLES = 20  # As many titles that are new here are looked up in one go.
QUEUE = 500
LOCK_WAIT = 21
BATCH = 500


def now():
	return int(time.time() * 1000)


def millis(value):
	"""Milliseconds of a time like 2026-05-15T22:30:00Z, 0 if there is none."""
	try:
		return calendar.timegm(time.strptime(core.text(value)[:19], "%Y-%m-%dT%H:%M:%S")) * 1000
	except ValueError:
		return 0


def iso(value):
	return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(value / 1000))


def whole(value):
	return None if value is None else core.number(value, None)


class Tracker:
	def __init__(self, store, nuvio_account, simkl_account, nuvio_wanted=lambda: True, log=lambda line: None):
		self.store, self.nuvio, self.simkl, self.nuvio_wanted, self.log = store, nuvio_account, simkl_account, nuvio_wanted, log
		self.lock = threading.RLock()
		saved = store._read("tracking.json", {})
		self.data = saved if isinstance(saved, dict) else {}
		self.data.setdefault("queue", {})
		self.checked = {}  # Monotonic time of the last successful look, per service.
		self.wake = lambda: None  # Called when there is something to send.
		store.listener = self.changed
		store.list_shared = self.list_ready
		self.holding = False

	def services(self):
		found = ["nuvio"] if self.nuvio.ready and self.nuvio_wanted() else []
		return found + (["simkl"] if self.simkl.ready else [])

	def profile(self):
		return core.number(self.nuvio.data.get("profile"), 1)

	def list_ready(self):
		"""Whether the list here is that of the profile in use. Before the first look, titles are saved on the receiver."""
		state = self.data.get("nuvio") or {}
		return state.get("list") is not None and state.get("profile") == self.profile() and "nuvio" in self.services()

	@contextlib.contextmanager
	def together(self):
		"""Many changes that are saved and sent once."""
		self.holding = True
		try:
			yield
		finally:
			self.holding = False
			self._save()
			self.wake()

	def _save(self):
		with self.lock:
			self.store._write("tracking.json", self.data)

	# --- changes on this receiver, GUI thread ---

	def changed(self, change, final=True):
		"""final is False for the save every few minutes. Simkl only wants to hear about the end."""
		listing, many = change["op"] in ("list", "unlist"), change["op"] == "marks"
		if not listing and (change["type"] not in KINDS or (change["type"] == "series" and not change["spot"] and not many)):
			return
		added = False
		for service in self.services():
			if service == "simkl" and (not final or listing or not change["ids"]):
				continue
			with self.lock:
				queue = self.data["queue"].setdefault(service, {})
				# Every group of marks has its own place, so that the sequence with single episodes stays right.
				name = "%s|%s|%s" % (change["type"], change["id"], "#list" if listing else "#%d" % change["t"] if many else change["video"])
				queue.pop(name, None)
				queue[name] = dict(change, profile=self.profile())
				while len(queue) > QUEUE:
					queue.pop(next(iter(queue)))
			added = True
		if added and not self.holding:
			self._save()
			self.wake()

	def forget(self, service):
		"""After signing out."""
		with self.lock:
			unsent = self.data["queue"].pop(service, None) or {}
			self.data.pop(service, None)
			self.checked.pop(service, None)
			self._save()
		self.store.drop_seen(service)
		if service == "nuvio":
			unsent = [c for c in unsent.values() if c["op"] == "list"]
			for change in unsent:
				self.store.keep_here(dict(change["saved"], type=change["type"], id=change["id"]), change["t"])
			if unsent:
				self.store.save_library()
			self.store.list_clear()
			self.store.save_list()

	# --- network, background thread ---

	def flush(self):
		"""Send what is waiting. Returns the first error, the rest stays in the queue for the next time."""
		problem = None
		for service in self.services():
			send = self._send_nuvio if service == "nuvio" else self._send_simkl
			with self.lock:
				waiting = list(self.data["queue"].get(service, {}).items())
			for name, change in waiting:
				try:
					# My list goes to the profile it was meant for, positions of another profile are dropped.
					if service != "nuvio" or change["profile"] == self.profile() or change["op"] in ("list", "unlist"):
						send(change)
				except (nuvio.Refused, simkl.Refused) as err:
					if err.status not in (400, 404, 409, 422) or getattr(err, "busy", False):
						problem = problem or err
						break
					self.log("%s refused a change, error %d" % (service, err.status))
				except Exception as err:
					problem = problem or err
					break
				with self.lock:
					queue = self.data["queue"].get(service, {})
					if queue.get(name) is change:  # Otherwise it changed again meanwhile.
						del queue[name]
			if waiting:
				self._save()
		return problem

	def _send_nuvio(self, change):
		where = {"content_id": change["id"]}
		progress_key = change["id"]
		if change["spot"]:
			where.update(season=change["spot"][0], episode=change["spot"][1])
			progress_key += "_s%de%d" % tuple(change["spot"])
		item = dict(where, content_type=change["type"])
		profile = {"p_profile_id": change["profile"]}
		with nuvio.Link() as link:
			def call(name, **values):
				self.nuvio._get(link, "/rest/v1/rpc/sync_" + name, dict(values, **profile))
			if change["op"] == "list":
				return call("push_library_items", p_items=[self._list_row(change)])
			if change["op"] == "unlist":
				return call("delete_library_items", p_keys=[item])
			if change["op"] == "marks":
				for start in range(0, len(change["spots"]), BATCH):
					spots = change["spots"][start:start + BATCH]
					call("delete_watch_progress", p_keys=["%s_s%de%d" % (change["id"], s, e) for s, e in spots])
					places = [{"content_id": change["id"], "season": s, "episode": e} for s, e in spots]
					if change["done"]:
						call("push_watched_items", p_items=[dict(p, content_type=change["type"], title=change["name"], watched_at=change["t"]) for p in places])
					else:
						call("delete_watched_items", p_keys=places)
				return
			if change["op"] == "progress" and change["dur"] >= 60:
				length = int(change["dur"] * 1000)
				call("push_watch_progress", p_entries=[dict(item, video_id=change["video"], duration=length,
					position=length if change["done"] else int(change["pos"] * 1000), last_watched=change["t"])])
			elif change["op"] != "progress" or change["done"]:
				call("delete_watch_progress", p_keys=[progress_key])
			if change["op"] == "progress" and change["done"]:
				call("push_watched_items", p_items=[dict(item, title=change["name"], watched_at=change["t"])])
			elif change["op"] == "unwatched":
				call("delete_watched_items", p_keys=[where])

	@staticmethod
	def _list_row(change):
		meta = change["saved"]
		try:
			rating = float(meta.get("imdbRating"))
		except (TypeError, ValueError):
			rating = None
		return {"content_id": change["id"], "content_type": change["type"], "name": change["name"], "poster": meta.get("poster"), "poster_shape": "POSTER",
			"background": meta.get("background"), "description": meta.get("description"), "release_info": core.text(meta.get("releaseInfo")) or None,
			"imdb_rating": rating, "genres": [core.text(g) for g in core.items(meta.get("genres"))], "addon_base_url": None, "added_at": change["t"]}

	def _send_simkl(self, change):
		try:
			self._write_simkl(change)
		except simkl.Refused as err:
			if not err.busy:
				raise
			time.sleep(LOCK_WAIT)
			self._write_simkl(change)

	def _write_simkl(self, change):
		film, spot, ids = change["type"] == "movie", change["spot"], change["ids"]
		media = {"title": change["name"], "ids": ids}
		anime = not ids.get("imdb") and not ids.get("tmdb")
		if change["op"] == "marks":
			seasons = {}
			for season, episode in change["spots"]:
				extra = {"watched_at": iso(change["t"])} if change["done"] else {}
				seasons.setdefault(season, []).append(dict(number=episode, **extra))
			body = {"shows": [dict(media, seasons=[{"number": s, "episodes": found} for s, found in seasons.items()])]}
			self.simkl.call("POST", "/sync/history" if change["done"] else "/sync/history/remove", body=body)
			return self._drop_playback(change, change["spots"])

		def history(**extra):
			if film:
				return {"movies": [dict(media, **extra)]}
			# Never without an episode: that would mean the whole series.
			return {"shows": [dict(media, seasons=[{"number": spot[0], "episodes": [dict(number=spot[1], **extra)]}])]}
		if change["op"] == "progress" and change["done"]:
			self.simkl.call("POST", "/sync/history", body=history(watched_at=iso(change["t"])))
		elif change["op"] == "progress":
			if change["dur"] < 60 or now() - change["t"] > DAY:
				return  # Simkl would take an old position for one from today.
			body = {"progress": round(min(99.0, 100.0 * change["pos"] / change["dur"]), 2)}
			if film:
				body["movie"] = media
			elif anime:
				body.update(anime=media, episode={"number": spot[1]})
			else:
				body.update(show=media, episode={"season": spot[0], "number": spot[1]})
			self.simkl.call("POST", "/scrobble/pause", body=body)
		else:
			if change["op"] == "unwatched" and film:
				# Removing a film from the history would delete it from the library, with its rating.
				self.simkl.call("POST", "/sync/add-to-list", body={"movies": [dict(media, to="plantowatch")]})
			elif change["op"] == "unwatched":
				self.simkl.call("POST", "/sync/history/remove", body=history())
			self._drop_playback(change, [spot or None])

	def _drop_playback(self, change, spots):
		"""Remove the positions of these episodes."""
		names = set(core.keys_of(change["type"], change["id"], change["ids"]))
		for row in core.dicts(self.simkl.call("GET", "/sync/playback")):
			item = self._playback(row)
			if item and row.get("id") and set(core.keys_of(item["type"], item["id"], item["ids"])) & names and (item["spot"] or None) in spots:
				self.simkl.call("DELETE", "/sync/playback/%d" % core.number(row["id"]))

	def due(self, pauses):
		"""The services whose last look is long enough ago."""
		return [s for s in self.services() if s not in self.checked or time.monotonic() - self.checked[s] >= pauses[s]]

	def pull(self, services):
		"""Read what changed elsewhere. Changes nothing here, that is what apply() does."""
		results, problem = [], None
		for service in services:
			try:
				result = self._pull_nuvio() if service == "nuvio" else self._pull_simkl()
				result["service"] = service
				self._find_titles(result)
				results.append(result)
			except Exception as err:
				problem = problem or err
		return results, problem

	def _find_titles(self, result):
		"""Titles in progress that are new here need a name and a poster for "Continue watching"."""
		waiting = (self.data.get(result["service"]) or {}).get("waiting") if not result["full"] else None
		merged = {}
		for item in core.dicts(waiting) + result["progress"]:
			name = (item["type"], item["id"])
			if item["t"] > now() - 90 * DAY and (name not in merged or merged[name]["t"] <= item["t"]):
				merged[name] = item
		missing = [i for i in merged.values() if not self.store.find(i["type"], i["id"], i["ids"]) and (i["type"] == "series" or not i["done"])]
		missing.sort(key=lambda i: -i["t"])
		result["metas"], result["waiting"] = [], []
		for item in missing[:TITLES]:
			for ident in core.idents(item["id"], item["ids"]):
				try:
					meta = core.load_meta(self.store.supporting("meta", item["type"], ident), item["type"], ident)
				except Exception:
					meta = None
				if meta:
					result["metas"].append((item, dict(meta, type=item["type"], id=ident)))
					break
			else:
				result["waiting"].append(item)

	def _pull_nuvio(self):
		profile = self.profile()
		state = self.data.get("nuvio") or {}
		full = state.get("profile") != profile
		result = {"full": full, "progress": [], "gone": [], "seen": [], "unseen": []}
		with nuvio.Link() as link:
			def call(name, **values):
				return self.nuvio._get(link, "/rest/v1/rpc/sync_" + name, dict(values, p_profile_id=profile))

			def events(name, since):
				while True:
					rows = core.dicts(call(name, p_since_event_id=since, p_limit=1000))
					for row in rows:
						since = max(since, core.number(row.get("event_id")))
						yield row
					if len(rows) < 1000:
						break
				cursors.append(since)
			def events_of(name, since):
				found = list(events(name, since))
				return found, cursors.pop()
			cursors = []
			# Version 0.11 did not read the list, so it may be missing here on its own.
			result["list_full"] = full or state.get("list") is None
			try:
				if result["list_full"]:
					listed, rows, offset = core.number(call("get_library_delta_cursor")), [], 0
					while offset < 40 * BATCH:
						page = core.dicts(call("pull_library", p_limit=BATCH, p_offset=offset))
						rows += page
						offset += BATCH
						if len(page) < BATCH:
							break
				else:
					rows, listed = events_of("pull_library_delta", core.number(state["list"]))
			except nuvio.Refused as err:
				if err.status != 404:
					raise
				listed, rows = None, []  # An older server of somebody's own. The list stays on this receiver then.
				self.log("this Nuvio server has no list to share")
			result["list"] = rows
			if full:
				# The cursors come first: what changes during the reading is then read again, not missed.
				cursors = [core.number(call("get_watch_progress_delta_cursor")), core.number(call("get_watched_items_delta_cursor"))]
				progress = core.dicts(call("pull_watch_progress", p_limit=200))
				watched, page = [], 1
				while page <= 100:
					rows = core.dicts(call("pull_watched_items", p_page=page, p_page_size=500))
					watched += rows
					page += 1
					if len(rows) < 500:
						break
			else:
				progress = list(events("pull_watch_progress_delta", core.number(state.get("progress"))))
				watched = list(events("pull_watched_items_delta", core.number(state.get("watched"))))
		latest = {}
		for row in progress:
			item = self._row(row, row.get("last_watched"))
			if item:
				item.update(video=core.text(row.get("video_id")), pos=core.number(row.get("position")) / 1000.0, dur=core.number(row.get("duration")) / 1000.0)
				item["done"] = item["dur"] > 0 and item["pos"] >= item["dur"] * core.finished_at
				latest[item["type"], item["id"], str(item["spot"])] = (row.get("operation") == "delete", item)
		for gone, item in latest.values():
			result["gone" if gone else "progress"].append(item)
		latest = {}
		for row in watched:
			item = self._row(row, row.get("watched_at"), True)
			if item:
				latest[item["type"], item["id"], str(item["spot"])] = (row.get("operation") == "delete", item)
		for gone, item in latest.values():
			result["unseen" if gone else "seen"].append(item)
		result["state"] = {"profile": profile, "progress": cursors[0], "watched": cursors[1], "list": listed}
		return result

	def _apply_list(self, result):
		store, before = self.store, dict(self.store.listed)
		if result["list_full"]:
			store.list_clear()
		for row in result["list"]:
			kind, ident = core.text(row.get("content_type")).lower(), core.text(row.get("content_id"))
			if not kind or not ident:
				continue
			if row.get("operation") == "delete":
				store.list_drop("%s|%s" % (kind, ident))
				continue
			store.list_put({"id": ident, "type": kind, "name": core.text(row.get("name")) or ident, "poster": core.text(row.get("poster")),
				"background": core.text(row.get("background")), "description": core.text(row.get("description")), "releaseInfo": core.text(row.get("release_info")),
				"imdbRating": core.text(row.get("imdb_rating")), "genres": core.items(row.get("genres"))}, core.number(row.get("added_at")))
		if not result["list_full"]:
			# Removed in Nuvio means removed here too, even if it was once saved on this receiver.
			for name in set(before) - set(store.listed):
				kind, _bar, ident = name.partition("|")
				entry = store.find(kind, ident, core.external_ids(before[name]["meta"]))
				if entry and entry.get("saved"):
					entry["saved"] = False
					store.save_library()
		with self.lock:
			waiting = [c for c in self.data["queue"].get("nuvio", {}).values() if c["op"] in ("list", "unlist") and c["profile"] == self.profile()]
		for change in waiting:  # Not there yet, so the answer could not know it.
			if change["op"] == "list":
				store.list_put(dict(change["saved"], type=change["type"], id=change["id"]), change["t"])
			else:
				store.list_drop("%s|%s" % (change["type"], change["id"]))
		if store.listed == before:
			return False
		store.save_list()
		return True

	@staticmethod
	def _row(row, when, whole_series=False):
		kind, ident = core.text(row.get("content_type")).lower(), core.text(row.get("content_id"))
		kind = "series" if kind == "tv" else kind
		season, episode = whole(row.get("season")), whole(row.get("episode"))
		spot = [season, episode] if kind == "series" and season is not None and episode is not None else None
		if kind not in KINDS or not ident or (kind == "series" and not spot and not whole_series):
			return None
		return {"type": kind, "id": ident, "ids": core.external_ids({"id": ident}), "spot": spot, "t": core.number(when)}

	def _pull_simkl(self):
		state = self.data.get("simkl") or {}
		activities = self.simkl.call("GET", "/sync/activities")
		if not isinstance(activities, dict):
			raise ValueError("activities")
		mark = core.text(activities.get("all"))
		removed = [core.text((activities.get(k) or {}).get("removed_from_list")) for k in ("tv_shows", "movies", "anime")]
		result = {"full": False, "progress": [], "gone": [], "seen": [], "unseen": [], "titles": [], "state": {"all": mark, "removed": removed}}
		if mark and mark == state.get("all"):
			return result
		# A removed title is not among the changes, only a complete read shows that it is gone.
		result["full"] = full = not state.get("all") or removed != state.get("removed")
		options = {"extended": "full_anime_seasons", "episode_watched_at": "yes", "episode_tvdb_id": "yes", "include_all_episodes": "yes"}
		for path in ("/shows", "/movies", "/anime") if full else ("",):
			query = dict(options) if full else dict(options, date_from=state["all"])
			try:
				answer = self.simkl.call("GET", "/sync/all-items" + path, query)
			except simkl.Refused as err:
				if err.reason != "max_items":
					raise
				answer = self.simkl.call("GET", "/sync/all-items" + path, dict(query, include_all_episodes="original"))
			for group in ("shows", "movies", "anime"):
				for row in core.dicts(answer.get(group) if isinstance(answer, dict) else None):
					found = self._library_row(group, row)
					if found:
						result["titles"].append(found)
		for row in core.dicts(self.simkl.call("GET", "/sync/playback")):
			item = self._playback(row)
			if item:
				result["progress"].append(item)
		return result

	@staticmethod
	def _media(media):
		"""The ids of a title at Simkl that add-ons know too."""
		given = media.get("ids") if isinstance(media, dict) and isinstance(media.get("ids"), dict) else {}
		ids = {}
		if core.text(given.get("imdb")).startswith("tt"):
			ids["imdb"] = core.text(given["imdb"])
		if core.number(given.get("tmdb")):
			ids["tmdb"] = core.number(given["tmdb"])
		return ids

	def _library_row(self, group, row):
		"""(type, ids, {episode: time}) of a title. The empty episode stands for the whole title."""
		film = group == "movies" or row.get("anime_type") == "movie"
		ids = self._media(row.get("movie") or row.get("show") or row.get("anime"))
		if not ids or row.get("is_rewatch"):
			return None
		last, spots = millis(row.get("last_watched_at")), {}
		if row.get("status") == "completed":
			spots[""] = last or 1
		if not film:
			for season in core.dicts(row.get("seasons")):
				for episode in core.dicts(season.get("episodes")):
					# Anime is numbered in its own way there, add-ons count like TVDB.
					tvdb = episode.get("tvdb") if group == "anime" and isinstance(episode.get("tvdb"), dict) else {}
					place = whole(tvdb.get("season", season.get("number"))), whole(tvdb.get("episode", episode.get("number")))
					if None not in place and episode.get("watched_at"):
						spots["%d:%d" % place] = millis(episode["watched_at"]) or last or 1
		return ("movie" if film else "series", ids, spots)

	def _playback(self, row):
		film = isinstance(row.get("movie"), dict) or (isinstance(row.get("anime"), dict) and not row.get("episode"))
		media = row.get("movie") or row.get("show") or row.get("anime")
		ids, spot = self._media(media), None
		if not film:
			episode = row.get("episode") if isinstance(row.get("episode"), dict) else {}
			spot = [whole(episode.get("tvdb_season", episode.get("season", 1))), whole(episode.get("tvdb_number", episode.get("number")))]
		if not ids or (spot and None in spot):
			return None
		try:
			share = max(0.0, min(1.0, float(row.get("progress") or 0) / 100))
		except (TypeError, ValueError):
			return None
		ident = ids.get("imdb") or "tmdb:%d" % ids["tmdb"]
		return {"type": "movie" if film else "series", "id": ident, "ids": ids, "spot": spot, "video": "", "pos": 0, "dur": 0,
			"share": share, "done": share >= core.finished_at, "t": millis(row.get("paused_at"))}

	# --- GUI thread ---

	def apply(self, results):
		"""Take over what pull() found. Returns whether anything changed."""
		changed = False
		for result in results:
			service = result["service"]
			if service not in self.services() or (service == "nuvio" and result["state"]["profile"] != self.profile()):
				continue  # Signed out, or another profile, in the meantime.
			store, before = self.store, self.data.get(service)
			if service == "nuvio" and self._apply_list(result):
				changed = True
			if result["full"]:
				store.drop_seen(service, False)
			for kind, ids, spots in result.get("titles", ()):
				store.see_title(service, kind, ids, spots)
			for item in result["seen"]:
				store.see(service, item)
			for item in result["unseen"]:
				store.unsee(service, item)
			for item, meta in result["metas"]:
				store.take(item, meta)
			for item in result["progress"]:
				store.take(item)
			for item in result["gone"]:
				store.gone(item)
			fresh = dict(result["state"], waiting=result["waiting"])
			if result["full"] or result.get("titles") or any(result[n] for n in ("progress", "gone", "seen", "unseen", "metas")):
				changed = True
				store.save_library()
				store.save_seen()
			if fresh != before:
				with self.lock:
					self.data[service] = fresh
				self._save()
			self.checked[service] = time.monotonic()
		return changed
