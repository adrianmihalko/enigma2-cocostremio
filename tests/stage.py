"""What both walkthroughs share: the simulated receiver, a local stream add-on and a stand-in for introdb.app."""
import json, os, sys, tempfile, threading, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
here = os.path.dirname(os.path.abspath(__file__)); sys.path[:0] = [here, os.path.join(here, "..", "src")]
import fake_enigma as fe
from CocoStremio import core
out = sys.argv[1]; os.makedirs(out, exist_ok=True)
RealStore = core.Store; core.Store = lambda folder: RealStore(tempfile.mkdtemp())
from CocoStremio import ui, settings, images, player, tasks
settings.options.glide.value = False  # Timers only run when a test fires them.
fe.watch(tasks.api, tasks.pictures, tasks.tracking, tasks.chores)
from CocoStremio import remoteadd
remoteadd.RemoteAdd.__init__.__defaults__ = (0,)  # Any free port, so runs can overlap.
images.real_cache_folder = images._cache_folder; images._cache_folder = lambda d=tempfile.mkdtemp(): d

class H(BaseHTTPRequestHandler):
	def do_GET(self):
		if "manifest" in self.path: d = {"id": "t", "name": "Test Streams", "version": "1", "types": ["movie", "series", "tv"], "resources": ["stream", "catalog"], "idPrefixes": ["tt", "live"], "catalogs": [{"type": "tv", "id": "c", "name": "Channels"}]}
		elif "/catalog/" in self.path: d = {"metas": [{"id": "live1", "name": "Channel One"}]}
		else: d = {"streams": [{"name": "⚡ Test 1080p", "title": "🎬 Sample file\n👤 128 💾 2.1 GB 🔊 5.1 🌍 🇭🇺/🇬🇧 ⚙️ Example 🔥✅❤️⭐😂📺🎄 🇩🇪 🇪🇸 🇺🇸", "url": "http://127.0.0.1/a.mkv", "behaviorHints": {"bingeGroup": "g1", "proxyHeaders": {"request": {"User-Agent": "X"}}}}, {"name": "Torrent", "title": "x", "infoHash": "b" * 40}, {"name": "Web", "externalUrl": "https://example.com"}]}
		b = json.dumps(d).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
	def log_message(self, *a): pass
SEGMENTS = {"intro": {"start_sec": 100, "end_sec": 160}, "outro": {"start_sec": 2900, "end_sec": 2990}}
class Intro(BaseHTTPRequestHandler):
	asked = []
	def do_GET(self): Intro.asked.append(self.path); b = json.dumps(SEGMENTS).encode(); self.send_response(200); self.end_headers(); self.wfile.write(b)
	def log_message(self, *a): pass
intro = HTTPServer(("127.0.0.1", 0), Intro); threading.Thread(target=intro.serve_forever, daemon=True).start(); core.SEGMENTS = "http://127.0.0.1:%d/segments" % intro.server_port
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()

s = fe.Session(); shot = lambda n: fe.render(s.top, os.path.join(out, n + ".png"))
def ok(cond, what): print(("ok    " if cond else "FAIL  ") + what); ok.bad += not cond
ok.bad = 0
def group(name):
	"""Go to a line of the settings from the home page, and open it if it leads somewhere."""
	s.press("menu"); s.top.at = s.top.order.index(name); s.top.draw()
	if s.top.entries[name].action: s.press("ok")
	return s.top
