"""Small web server that runs while CocoStremio is open.

/       paste an add-on address from a phone. Only while the add-on screen is open, with a PIN.
/nuvio  sign in to Nuvio from a phone. Only while the sign-in screen is open, with the code from its QR picture.
/debug  recent events, read-only, can be turned off in the settings.
"""
import hmac
import json
import random
import re
import secrets
import socket
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs

from . import debug
from .lang import _

PORT = 8097
MAX_FAILURES = 5


def _page(template):
	return re.sub(r"\{\{(.+?)\}\}", lambda found: _(found.group(1)), template)


PAGE = """<!doctype html><meta name=viewport content="width=device-width">
<title>CocoStremio</title><style>body{font:18px sans-serif;background:#0d1614;color:#eef2ea;max-width:32em;margin:2em auto;padding:0 1em}
input,button{font:inherit;width:100%%;box-sizing:border-box;padding:.7em;margin:.4em 0 1em;border:0;border-radius:4px}
button{background:#f2a541;color:#0d1614}</style><h1>{{Add an add-on}}</h1><p>%s</p>
<form method=post><label>{{Add-on address}}<input name=url placeholder="https://.../manifest.json" required></label>
<label>{{PIN shown on the TV}}<input name=pin inputmode=numeric autocomplete=off required></label><button>{{Add to CocoStremio}}</button></form>"""


# The fields have no names, so a browser without scripts cannot send the password here by mistake.
SIGN_IN_PAGE = """<!doctype html><meta name=viewport content="width=device-width"><title>CocoStremio</title>
<style>body{font:18px sans-serif;background:#0d1614;color:#eef2ea;max-width:32em;margin:2em auto;padding:0 1em}
input,button{font:inherit;width:100%%;box-sizing:border-box;padding:.7em;margin:.4em 0 1em;border:0;border-radius:4px}
button{background:#f2a541;color:#0d1614}button:disabled{opacity:.5}#m{color:#f2a541}</style><h1>{{Sign in to Nuvio}}</h1>
<p>{{For CocoStremio on your receiver. The password goes directly to Nuvio, the receiver never gets it.}}</p>
<p>{{The add-ons and home page on the receiver are replaced by those from Nuvio until you sign out.}}</p>
<form id=f><label>{{Email}}<input id=e type=email autocomplete=username required></label>
<label>{{Password}}<input id=p type=password autocomplete=current-password required></label><button id=b>{{Sign in}}</button></form><p id=m role=status></p>
<script>const $=i=>document.getElementById(i),say=t=>$("m").textContent=t;
$("f").onsubmit=async v=>{v.preventDefault();$("b").disabled=true;say("{{Signing in}}");try{
const r=await fetch(%s+"/auth/v1/token?grant_type=password",{method:"POST",headers:{apikey:%s,"Content-Type":"application/json"},
body:JSON.stringify({email:$("e").value.trim(),password:$("p").value})});
if(!r.ok)say(r.status<429?"{{Nuvio did not accept this email and password.}}":"{{Nuvio answered with error }}"+r.status+".");
else{const a=await fetch(location.pathname,{method:"POST",body:new URLSearchParams({token:(await r.json()).refresh_token})});
say(await a.text());if(a.ok)$("f").remove()}}catch(x){say("{{Could not connect. Is the sign-in screen still open on the TV?}}")}
if($("b"))$("b").disabled=false}</script>"""

DEBUG_PAGE = """<!doctype html><meta name=viewport content="width=device-width"><title>CocoStremio debug</title>
<style>body{background:#0d1614;color:#eef2ea;margin:1em}pre{font:14px monospace;white-space:pre-wrap}</style><pre id=o>Loading</pre>
<script>async function f(){try{o.textContent=await(await fetch("/debug.txt")).text()}catch(e){o.textContent="CocoStremio is closed"}setTimeout(f,1000)}f()</script>"""


class Server(ThreadingMixIn, HTTPServer):
	daemon_threads = True


def local_address():
	probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
	try:
		probe.connect(("192.0.2.1", 9))  # Picks the network interface, sends nothing.
		return probe.getsockname()[0]
	except OSError:
		return None
	finally:
		probe.close()


class RemoteAdd:
	def __init__(self, debug_allowed, port=PORT):
		self.install = None
		self.debug_allowed = debug_allowed
		self.sign_in, self.code = None, ""
		self.disallow()
		owner = self

		class Handler(BaseHTTPRequestHandler):
			timeout = 10

			def reply(self, message, status=200):
				self.send(_page(PAGE) % escape(message), status)

			def send(self, body, status=200, kind="text/html"):
				body = body.encode("utf-8", "replace")
				self.send_response(status)
				self.send_header("Content-Type", kind + "; charset=utf-8")
				self.send_header("Content-Length", str(len(body)))
				self.send_header("Cache-Control", "no-store")
				self.end_headers()
				self.wfile.write(body)

			def reply_plain(self, message, status=200):
				self.send(message, status, "text/plain")

			def code_fits(self):
				given = self.path[len("/nuvio/"):].encode("utf-8", "replace")
				return bool(owner.sign_in and owner.code) and hmac.compare_digest(given, owner.code.encode("ascii"))

			def do_GET(self):
				if self.path in ("/debug", "/debug.txt"):
					if not owner.debug_allowed():
						return self.reply(_("The debug page is turned off in the settings."), 403)
					if self.path == "/debug":
						return self.send(DEBUG_PAGE)
					return self.send(debug.report(), kind="text/plain")
				if self.path.startswith("/nuvio/"):
					if not self.code_fits():
						return self.reply_plain(_("This code has expired. Scan the one on the TV again."), 403)
					from . import nuvio
					return self.send(_page(SIGN_IN_PAGE) % (json.dumps(nuvio.BASE), json.dumps(nuvio.KEY)))
				if not owner.install:
					return self.reply(_("Open the add-on screen on the TV first."), 403)
				self.reply(_("Paste the address of the add-on's manifest."))

			def do_POST(self):
				try:
					length = int(self.headers.get("Content-Length", 0))
				except ValueError:
					length = -1
				if not 0 <= length <= 16384:
					return self.reply(_("That request is too large."), 413)
				form = parse_qs(self.rfile.read(length).decode("utf-8", "replace"))
				if self.path.startswith("/nuvio/"):
					sign_in = owner.sign_in
					if not sign_in or not self.code_fits():
						return self.reply_plain(_("This code has expired. Scan the one on the TV again."), 403)
					message, good = sign_in(form.get("token", [""])[0])
					return self.reply_plain(message, 200 if good else 400)
				install = owner.install
				if not install:
					return self.reply(_("Open the add-on screen on the TV first."), 403)
				if owner.failures >= MAX_FAILURES:
					return self.reply(_("Too many wrong PINs. Reopen the add-on screen on the TV."), 403)
				pin = form.get("pin", [""])[0].strip().encode("utf-8")
				if not hmac.compare_digest(pin, owner.pin.encode("utf-8")):
					owner.failures += 1
					return self.reply(_("Wrong PIN."), 403)
				self.reply(install(form.get("url", [""])[0]))

			def log_message(self, *args):
				pass

		self.server = Server(("", port), Handler)
		self.port = self.server.server_address[1]
		threading.Thread(target=self.server.serve_forever, args=(3,), daemon=True).start()

	def allow(self, install):
		"""install(url) runs in a server thread and returns a message."""
		self.pin = "%04d" % random.SystemRandom().randrange(10000)
		self.failures = 0
		self.install = install

	def disallow(self):
		self.install = None
		self.pin, self.failures = "", MAX_FAILURES

	def allow_sign_in(self, sign_in):
		"""sign_in(token) runs in a server thread and returns (message, worked). Returns the path for the phone."""
		self.code = secrets.token_urlsafe(8)
		self.sign_in = sign_in
		return "/nuvio/" + self.code

	def disallow_sign_in(self):
		self.sign_in, self.code = None, ""

	def close(self):
		# shutdown() waits for a running request, so keep it off the GUI thread.
		def stop():
			self.server.shutdown()
			self.server.server_close()
		threading.Thread(target=stop, daemon=True).start()
