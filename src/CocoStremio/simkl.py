"""Optional Simkl account. Uses the device sign-in (AUTH V2) described at https://api.simkl.org.

Only the sign-in tokens are stored, readable by root only, until the user signs out.
"""
import gzip
import http.client
import json
import threading
import time
from urllib.parse import urlencode

from . import VERSION, core, nuvio
from .lang import _

BASE = "https://api.simkl.com"
# Public, not a secret. Register an app of the type "TV, devices & command line" at https://simkl.com/settings/developer/
CLIENT_ID = ""
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
LIMIT = 24 * 1024 * 1024
last_write = [0.0]  # Simkl allows one write a second.


class SignedOut(core.AddonError):
	pass


class Refused(core.AddonError):
	def __init__(self, status, reason=""):
		core.AddonError.__init__(self, _("Simkl answered with error %d") % status)
		self.status, self.reason = status, reason

	@property
	def busy(self):
		"""Only one write at a time is accepted, the next one up to 20 seconds later."""
		return self.status == 429 or self.reason.lower() == "rate_limit"


def request(method, path, query=None, body=None, token=None):
	address = path + "?" + urlencode(dict(query or {}, **{"client_id": CLIENT_ID, "app-name": "cocostremio", "app-version": VERSION}))
	headers = {"User-Agent": core.USER_AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"}
	if body is not None:
		headers["Content-Type"] = "application/json"
	if token:
		headers["Authorization"] = "Bearer " + token
	connection = nuvio.connect(BASE, 30)
	try:
		connection.request(method, address, None if body is None else json.dumps(body), headers)
		answer = connection.getresponse()
		data = answer.read(LIMIT)
	except http.client.HTTPException as err:
		raise OSError(type(err).__name__)
	finally:
		connection.close()
	if data[:2] == b"\x1f\x8b":
		data = gzip.decompress(data)
	try:
		found = json.loads(data) if data else None
	except ValueError:
		if 200 <= answer.status < 300:
			raise
		found = None
	if not 200 <= answer.status < 300:
		raise Refused(answer.status, core.text(found.get("error")) if isinstance(found, dict) else "")
	return found


class Account:
	def __init__(self, store):
		self.store = store
		self.lock = threading.RLock()
		saved = store._read("simkl.json", {})
		self.data = saved if isinstance(saved, dict) else {}

	@property
	def ready(self):
		return bool(self.data.get("refresh"))

	def _accept(self, session):
		if "media:write" not in core.text(session.get("scope")):
			raise core.AddonError(_("Simkl did not allow changes"))
		self.data = {"access": session["access_token"], "refresh": session["refresh_token"],
			"until": int(time.time()) + core.number(session.get("expires_in"), 604800) - 3600}
		self.store._write("simkl.json", self.data)

	# The methods below wait for the network, so they run in a background thread.

	def begin(self):
		"""Ask for a code. The answer holds device_code, which must never be shown or logged."""
		return request("POST", "/oauth2/device", body={"client_id": CLIENT_ID, "scope": "media:read media:write"})

	def poll(self, device):
		"""Returns "done", "wait", "slower" or "expired"."""
		try:
			session = request("POST", "/oauth2/token", body={"grant_type": DEVICE_GRANT, "client_id": CLIENT_ID, "device_code": device["device_code"]})
		except Refused as err:
			known = {"authorization_pending": "wait", "slow_down": "slower", "expired_token": "expired"}
			if err.reason in known:
				return known[err.reason]
			raise
		with self.lock:
			self._accept(session)
		return "done"

	def _token(self, used=None):
		"""A valid token. With used, that one was refused and is replaced."""
		with self.lock:
			data = self.data
			if not data.get("refresh"):
				raise SignedOut(_("Sign in to Simkl first"))
			if data["access"] != used and time.time() < data.get("until", 0):
				return data["access"]
			try:
				session = request("POST", "/oauth2/token", body={"grant_type": "refresh_token", "client_id": CLIENT_ID, "refresh_token": data["refresh"]})
			except Refused as err:
				if err.status not in (400, 401) or err.busy:
					raise
				if self.data is data:
					self._forget()
				raise SignedOut(_("The Simkl sign-in has expired. Sign in again in the settings"))
			if self.data is not data:
				raise SignedOut(_("Sign in to Simkl first"))
			self._accept(session)
			return self.data["access"]

	def call(self, method, path, query=None, body=None):
		if method != "GET":
			time.sleep(max(0.0, min(1.1, last_write[0] + 1.1 - time.monotonic())))
		token = self._token()
		try:
			return request(method, path, query, body, token)
		except Refused as err:
			if err.status != 401:
				raise
			return request(method, path, query, body, self._token(token))
		finally:
			if method != "GET":
				last_write[0] = time.monotonic()

	def revoke(self, data):
		request("POST", "/oauth2/revoke", body={"client_id": CLIENT_ID, "token": data["refresh"]})

	def _forget(self):
		self.data = {}
		self.store._write("simkl.json", self.data)

	def sign_out(self):
		"""Returns what revoke() needs to end the sign-in at Simkl. Does not wait for a running request."""
		data = self.data
		self._forget()
		return data if data.get("refresh") else None
