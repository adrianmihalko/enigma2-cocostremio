"""Recent events for the /debug page. Addresses are shortened, they may hold personal keys."""
import re
import threading
import time
from collections import deque
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

_lines = deque(maxlen=400)
_lock = threading.Lock()
state = {}


def _short(match):
	try:
		parts = urlsplit(match.group())
		kind = re.search(r"\.(\w{2,4})$", parts.path)
		return "%s://%s/...%s" % (parts.scheme, parts.hostname, kind.group() if kind else "")
	except ValueError:
		return "(address)"


def redact(value):
	return re.sub(r"[a-z][a-z0-9+.-]*://[^\s'\"<>]+", _short, str(value), flags=re.I)


def log(message):
	line = "%s  %s" % (time.strftime("%H:%M:%S"), redact(message))
	with _lock:
		_lines.append(line)
	print("[CocoStremio] " + line)


def report():
	with _lock:
		lines = list(_lines)
	now = ["%s: %s" % (k, redact(v)) for k, v in sorted(state.items())]
	return "\n".join(["NOW"] + (now or ["nothing is playing"]) + ["", "EVENTS (newest last)"] + lines) + "\n"


def size_of(url):
	"""Size of a video file in bytes, 0 if the server does not tell."""
	address, _, extra = url.partition("#")
	if ".m3u" in address:
		return 0  # A playlist, its size says nothing.
	headers = dict(p.split("=", 1) for p in extra.split("&") if "=" in p)
	headers["Range"] = "bytes=0-0"
	with urlopen(Request(address, headers=headers), timeout=10) as answer:
		total = (answer.headers.get("Content-Range") or "").rpartition("/")[2] if answer.status == 206 else answer.headers.get("Content-Length")
		return int(total) if total and total.isdigit() else 0


def probe(url):
	"""Ask the server for the first bytes of a stream and describe the answer."""
	address, _, extra = url.partition("#")
	headers = dict(p.split("=", 1) for p in extra.split("&") if "=" in p)
	headers["Range"] = "bytes=0-1023"
	began = time.time()
	try:
		with urlopen(Request(address, headers=headers), timeout=20) as answer:
			data = answer.read(1024)
			return "server check: HTTP %s, type %s, size %s, final host %s, first bytes %s, %.1f s" % (
				answer.status, answer.headers.get("Content-Type"),
				answer.headers.get("Content-Range") or answer.headers.get("Content-Length"),
				urlsplit(answer.geturl()).hostname, data[:12].hex(), time.time() - began)
	except Exception as err:
		return "server check failed after %.1f s: %s %s" % (time.time() - began, type(err).__name__, err)
