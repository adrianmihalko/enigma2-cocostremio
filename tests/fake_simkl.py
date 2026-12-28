"""A small stand-in for the Simkl server, after https://api.simkl.org."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit


class Simkl:
	def __init__(self):
		self.calls, self.polls, self.turn, self.scope = [], ["authorization_pending"], 0, "media:read media:write"
		self.all, self.items, self.playback, self.removed, self.busy = "2026-01-01T00:00:00Z", {}, [], None, 0
		owner = self

		class H(BaseHTTPRequestHandler):
			protocol_version = "HTTP/1.1"
			def go(self):
				body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
				parts = urlsplit(self.path); q = dict(parse_qsl(parts.query)); path = parts.path; code, d = 200, None
				owner.calls.append((self.command, path, q, body))
				if not (q.get("client_id") and q.get("app-name") and q.get("app-version")): code, d = 412, {"error": "client_id_failed"}
				elif path == "/oauth2/device": d = {"device_code": "DEVICE", "user_code": "BDWP-HQPK", "verification_uri": "https://simkl.com/pin", "verification_uri_complete": "https://simkl.com/pin?user_code=BDWP-HQPK", "expires_in": 900, "interval": 5}
				elif path == "/oauth2/token":
					if body["grant_type"] != "refresh_token" and owner.polls: code, d = 400, {"error": owner.polls.pop(0)}
					elif body.get("refresh_token", "RT") != "RT": code, d = 400, {"error": "invalid_grant"}
					else: owner.turn += 1; d = {"access_token": "AT%d" % owner.turn, "refresh_token": "RT", "expires_in": 604800, "scope": owner.scope}
				elif path == "/oauth2/revoke": owner.turn += 1
				elif self.headers.get("Authorization") != "Bearer AT%d" % owner.turn: code, d = 401, {"error": "user_token_failed"}
				elif self.command != "GET" and owner.busy: owner.busy -= 1; code, d = 400, {"error": "RATE_LIMIT"}
				elif path == "/sync/activities": d = {"all": owner.all, "tv_shows": {"removed_from_list": owner.removed}, "movies": {}, "anime": {}}
				elif path.startswith("/sync/all-items"): d = {k: v for k, v in owner.items.items() if path in ("/sync/all-items", "/sync/all-items/" + k)}
				elif path == "/sync/playback": d = owner.playback
				elif self.command == "DELETE": owner.playback = [p for p in owner.playback if p["id"] != int(path.rpartition("/")[2])]
				else: code, d = 201, {}
				data = json.dumps(d).encode() if d is not None else b""
				self.send_response(code); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
			do_GET = do_POST = do_DELETE = go
			def log_message(self, *a): pass
		self.server = ThreadingHTTPServer(("127.0.0.1", 0), H); self.server.daemon_threads = True
		self.base = "http://127.0.0.1:%d" % self.server.server_port
		threading.Thread(target=self.server.serve_forever, daemon=True).start()

	def writes(self): return [(p, b) for m, p, _q, b in self.calls if m != "GET" and "oauth2" not in p]
