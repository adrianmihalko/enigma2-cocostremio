"""A small stand-in for the Nuvio server. Refresh tokens work once, as on the real one."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Nuvio:
	def __init__(self):
		self.calls, self.turn, self.revoked = [], 0, False
		self.profiles = [{"profile_index": 1, "name": "Main"}, {"profile_index": 2, "name": "Kids", "uses_primary_addons": True}, {"profile_index": 3, "name": "Locked", "pin_enabled": True}]
		self.addons, self.items, self.collections = [], [], []
		self.progress, self.watched, self.events, self.broken = {}, {}, {"progress": [], "watched": []}, False
		self.library, self.shelf_events, self.listless = {}, [], False
		owner = self

		class H(BaseHTTPRequestHandler):
			protocol_version = "HTTP/1.1"
			def go(self):
				body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
				path = self.path; code, d = 200, None
				owner.calls.append((path, body))
				if "grant_type" in path:
					good = body.get("password") == "right" if "password" in path else body["refresh_token"] == "R%d" % owner.turn and not owner.revoked
					if good:
						owner.turn += 1; d = {"access_token": "A%d" % owner.turn, "refresh_token": "R%d" % owner.turn, "expires_in": 3600}
					else: code = 400
				elif self.headers.get("Authorization") != "Bearer A%d" % owner.turn or not self.headers.get("apikey"): code = 401
				elif "sync_pull_profiles" in path: d = owner.profiles
				elif "/addons?" in path: d = owner.addons
				elif "home_catalog" in path: d = [{"settings_json": {"items": owner.items}}] if body["p_platform"] == "home_catalog_shared" else []
				elif "collections" in path: d = [{"collections_json": owner.collections}]
				elif "/sync_" in path and owner.broken: code = 503
				elif "library" in path and owner.listless: code = 404
				elif "library" in path: d = owner.shelve(path.rpartition("/")[2], body)
				elif "watch" in path: d = owner.track(path.rpartition("/")[2], body)
				elif "logout" in path: assert "scope=local" in path
				else: code = 404
				data = json.dumps(d).encode(); self.send_response(code); self.send_header("Content-Length", str(len(data))); self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(data)
			do_GET = do_POST = go
			def log_message(self, *a): pass
		self.server = ThreadingHTTPServer(("127.0.0.1", 0), H); self.server.daemon_threads = True
		self.base = "http://127.0.0.1:%d" % self.server.server_port
		threading.Thread(target=self.server.serve_forever, daemon=True).start()

	# --- progress, one profile ---

	def note(self, kind, op, row): self.events[kind].append(dict(row, operation=op, event_id=len(self.events[kind]) + 1))

	def put(self, kind, row):
		"""Also used by the tests as another device."""
		row = dict({"season": None, "episode": None}, **row); name = (row["content_id"], row["season"], row["episode"])
		(self.progress if kind == "progress" else self.watched)[name] = row; self.note(kind, "upsert", row)
		if kind == "progress" and row["duration"] >= 60000 and row["position"] >= .9 * row["duration"]:
			self.put("watched", {k: row[k] for k in ("content_id", "content_type", "season", "episode")} | {"watched_at": row["last_watched"]})

	def cut(self, kind, name):
		row = (self.progress if kind == "progress" else self.watched).pop(name, None)
		if row: self.note(kind, "delete", row)

	# --- my list, by profile ---

	def save(self, row, profile=1): self.library[profile, row["content_type"], row["content_id"]] = row; self.shelf_events.append((profile, dict(row, operation="upsert", event_id=len(self.shelf_events) + 1)))

	def unsave(self, kind, ident, profile=1):
		row = self.library.pop((profile, kind, ident), None)
		if row: self.shelf_events.append((profile, dict(row, operation="delete", event_id=len(self.shelf_events) + 1)))

	def shelve(self, call, body):
		profile = body["p_profile_id"]; mine = [e for p, e in self.shelf_events if p == profile]
		if call == "sync_get_library_delta_cursor": return max([e["event_id"] for e in mine], default=0)
		if call == "sync_pull_library_delta": return [e for e in mine if e["event_id"] > body["p_since_event_id"]][:body["p_limit"]]
		if call == "sync_pull_library": return sorted((r for k, r in self.library.items() if k[0] == profile), key=lambda r: -r["added_at"])[body["p_offset"]:][:body["p_limit"]]
		if call == "sync_push_library_items": [self.save(r, profile) for r in body["p_items"]]
		elif call == "sync_delete_library_items": [self.unsave(k["content_type"], k["content_id"], profile) for k in body["p_keys"]]
		else: raise AssertionError(call)  # sync_push_library would replace the whole list.

	def track(self, call, body):
		kind = "progress" if "progress" in call else "watched"; rows = self.progress if kind == "progress" else self.watched
		when = "last_watched" if kind == "progress" else "watched_at"
		if call.endswith("delta_cursor"): return len(self.events[kind])
		if call.endswith("delta"): return [e for e in self.events[kind] if e["event_id"] > body["p_since_event_id"]][:body["p_limit"]]
		if "pull" in call:
			found = sorted(rows.values(), key=lambda r: -r[when])
			return found[:200] if kind == "progress" else found[(body["p_page"] - 1) * body["p_page_size"]:][:body["p_page_size"]]
		if "push" in call: [self.put(kind, r) for r in body.get("p_entries") or body["p_items"]]
		elif kind == "progress": [self.cut(kind, n) for n in list(rows) if n[0] + ("_s%de%d" % n[1:] if n[1] is not None else "") in body["p_keys"]]
		else: [self.cut(kind, (k["content_id"], k.get("season"), k.get("episode"))) for k in body["p_keys"]]
