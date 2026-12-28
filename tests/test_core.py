import json, time
import os, sys, stat
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import unittest, tempfile
from CocoStremio import core, nuvio, simkl, tracking
from fake_nuvio import Nuvio
from fake_simkl import Simkl

M = {"id": "x", "name": "X", "types": ["movie"], "resources": ["catalog", {"name": "stream", "types": ["movie"], "idPrefixes": ["tt"]}],
	"catalogs": [{"type": "movie", "id": "a", "extra": [{"name": "search", "isRequired": True}]}, {"type": "movie", "id": "b"}]}

class Core(unittest.TestCase):
	def test_urls(self):
		n = core.normalise_manifest_url
		self.assertEqual(n("stremio://h/k/manifest.json"), "https://h/k/manifest.json")
		self.assertEqual(n("h.com/k/"), "https://h.com/k/manifest.json")
		self.assertRaises(core.AddonError, n, "ftp://h/x")

	def test_request_path(self):
		seen = []
		old, core.fetch_json = core.fetch_json, lambda u, t=0: seen.append(u) or {}
		try:
			a = core.Addon("https://h/k/manifest.json?t=1", M)
			a.request("stream", "series", "tt1:2:3")
			a.catalogs[1].load(skip=100, genre="Sci-Fi & more")
		finally:
			core.fetch_json = old
		self.assertEqual(seen, ["https://h/k/stream/series/tt1%3A2%3A3.json?t=1",
			"https://h/k/catalog/movie/b/genre=Sci-Fi%20%26%20more&skip=100.json?t=1"])

	def test_catalog_cache(self):
		calls = []
		old, core.fetch_json = core.fetch_json, lambda u, t=0: calls.append(u) or {"metas": [{"id": "1"}]}
		try:
			c = core.Addon("https://cache/manifest.json", M).catalogs[1]
			self.assertEqual(c.cached(), (None, False)); c.load().append("x"); self.assertEqual(len(c.load()), 1); self.assertEqual(len(c.cached()[0]), 1); self.assertTrue(c.cached()[1])
			self.assertEqual(len(calls), 1); c.load(search="a"); c.load(search="a"); self.assertEqual(len(calls), 3)
			c.load(skip=50); c.load(genre="A"); self.assertEqual(len(core._pages), 3); self.assertTrue(c.cached("A")[1]); self.assertTrue(c.cached(skip=50)[1]); c.load(skip=60); self.assertEqual(len(core._pages), 3); self.assertIsNone(c.cached("B")[0])
			for n in range(core.PAGE_COUNT + 9): c.id = "c%d" % n; c.load()
			self.assertEqual(len(core._pages), core.PAGE_COUNT)
		finally:
			core.fetch_json = old; core._pages.clear()

	def test_supports(self):
		a = core.Addon("https://h/manifest.json", M)
		self.assertTrue(a.supports("stream", "movie", "tt1"))
		self.assertFalse(a.supports("stream", "movie", "kitsu:1"))
		self.assertFalse(a.supports("stream", "series", "tt1"))
		self.assertFalse(a.supports("meta", "movie", "tt1"))
		self.assertEqual([c.browsable for c in a.catalogs], [False, True])

	def test_streams(self):
		S = core.Stream
		s = S("A", {"url": "https://v/x.mkv", "behaviorHints": {"proxyHeaders": {"request": {"Referer": "https://r/?a=1", "user-agent": "UA 1", "Bad": "a&b"}}}})
		self.assertEqual(s.address(), "https://v/x.mkv#User-Agent=UA 1&Referer=https://r/?a=1")
		t = S("A", {"infoHash": "A" * 40})
		self.assertIsNone(t.address())
		self.assertIsNone(S("A", {"url": "file:///etc/passwd"}).address())

	def test_visible_pictures_first(self):
		import types
		calls = []
		sys.modules.setdefault("twisted", types.ModuleType("twisted")); m = types.ModuleType("twisted.internet")
		m.reactor = types.SimpleNamespace(callFromThread=lambda f, *a: f(*a)); sys.modules["twisted.internet"] = m
		from CocoStremio import tasks
		import threading
		pool, go, end = tasks.Pool(1), threading.Event(), threading.Event()
		pool.run(go.wait, lambda *a: None, order=-9)
		for name, order in (("ahead1", 1), ("old1", -1), ("ahead2", 1), ("new1", -2), ("new2", -2)):
			pool.run(lambda n=name: calls.append(n), lambda *a: None, order=order)
		pool.run(end.set, lambda *a: None, order=9)
		go.set(); self.assertTrue(end.wait(5))
		self.assertEqual(calls, ["new1", "new2", "old1", "ahead1", "ahead2"])

	def test_webp(self):
		from CocoStremio import webp
		self.assertIsNone(webp.to_bmp(b"RIFF1234WEBPjunk", 180, 270))
		self.assertIsNone(webp.to_bmp(b"\xff\xd8", 180, 270))
		self.assertEqual(webp.crop(300, 450, 2 / 3), (0, 0, 300, 450))
		self.assertEqual(webp.crop(300, 400, 2 / 3), (16, 0, 267, 400))
		self.assertEqual(webp.crop(400, 200, 2 / 3), (0, 0, 400, 200))
		try:
			from PIL import Image
		except ImportError:
			return
		import io
		if not webp.available():
			return
		# Red left edge, blue bottom, green rest: shows wrong cropping, colours or line order.
		image = Image.new("RGB", (301, 400), (0, 200, 0)); image.paste((200, 0, 0), (0, 0, 10, 400)); image.paste((0, 0, 200), (0, 360, 301, 400))
		out = io.BytesIO(); image.save(out, "WEBP", quality=95)
		result = Image.open(io.BytesIO(webp.to_bmp(out.getvalue(), 400, 600))).convert("RGB")
		self.assertEqual(result.size, (267, 400))
		for point, channel in (((2, 5), 1), ((264, 5), 1), ((130, 395), 2)):
			pixel = result.getpixel(point); self.assertEqual(pixel.index(max(pixel)), channel, (point, pixel))
		small = Image.open(io.BytesIO(webp.to_bmp(out.getvalue(), 180, 270))).convert("RGB"); self.assertEqual(small.size, (180, 270))
		for point, channel in (((2, 5), 1), ((176, 5), 1), ((90, 265), 2)):
			pixel = small.getpixel(point); self.assertEqual(pixel.index(max(pixel)), channel, (point, pixel))
		for lossless in (False, True):
			out = io.BytesIO(); image.save(out, "WEBP", lossless=lossless); data = out.getvalue()
			self.assertIsNotNone(webp.to_bmp(data, 180, 270)); self.assertIsNone(webp.to_bmp(data[:len(data) // 2], 180, 270))
			for size, want in (((6606, 3000), None if lossless else (341, 192)), ((1920, 1080), (341, 192)), ((500, 288), (341, 192)), ((300, 450), (128, 192)), ((101, 57), (101, 57))):
				out = io.BytesIO(); Image.new("RGB", size, (200, 30, 0)).save(out, "WEBP", lossless=lossless)
				bitmap = webp.to_bmp(out.getvalue(), 341, 192)
				if want is None:
					self.assertIsNone(bitmap); continue
				made = Image.open(io.BytesIO(bitmap)).convert("RGB"); self.assertEqual(made.size, want); self.assertGreater(made.getpixel((50, 50))[0], 150)

	def test_small_images(self):
		i = core.image_url
		self.assertEqual(i("https://image.tmdb.org/t/p/original/a.jpg", 180), "https://image.tmdb.org/t/p/w185/a.jpg")
		self.assertEqual(i("https://images.metahub.space/background/medium/tt1/img", 640), "https://images.metahub.space/background/small/tt1/img")
		self.assertEqual(i("https://images.metahub.space/background/small/tt1/img", 1060), "https://images.metahub.space/background/medium/tt1/img")
		self.assertEqual(i("https://h/medium/a.jpg", 180), "https://h/medium/a.jpg")

	def test_kept_connection(self):
		import threading
		from http.server import BaseHTTPRequestHandler, HTTPServer
		from socketserver import ThreadingMixIn
		ports = []
		class H(BaseHTTPRequestHandler):
			protocol_version = "HTTP/1.1"
			def do_GET(self):
				ports.append(self.client_address[1])
				if self.path == "/moved":
					self.send_response(302); self.send_header("Location", "/a"); self.send_header("Content-Length", "0"); self.end_headers(); return
				if self.path == "/none":
					self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
				self.send_response(200); self.send_header("Content-Length", "3"); self.end_headers(); self.wfile.write(b"abc")
				if self.path == "/drop": self.close_connection = True
			def log_message(self, *a): pass
		class S(ThreadingMixIn, HTTPServer): daemon_threads = True
		s = S(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start()
		u = "http://127.0.0.1:%d" % s.server_port
		for path in ("/a", "/b", "/c?x=1"): self.assertEqual(core.fetch_kept(u + path), b"abc")
		self.assertEqual(len(set(ports)), 1)
		for path in ("/drop", "/a", "/moved", "/a"): self.assertEqual(core.fetch_kept(u + path), b"abc")
		self.assertRaises(OSError, core.fetch_kept, u + "/none")
		before = len(ports); self.assertRaises(OSError, core.fetch_kept, u + "/none"); self.assertEqual(len(ports), before + 1)
		self.assertRaises(core.AddonError, core.fetch_kept, "file:///etc/passwd")
		s.shutdown(); s.server_close()

	def test_configuration_required(self):
		old, core.fetch_json = core.fetch_json, lambda u, t=0: dict(M, behaviorHints={"configurationRequired": True})
		try:
			self.assertRaises(core.AddonError, core.Addon.install, "https://h/manifest.json")
		finally:
			core.fetch_json = old

	def test_malformed_answers(self):
		junk = [None, 0, 5, "x", [], {}, [None, 1, "x", {}, []], {"a": 1}, True]
		old = core.fetch_json
		try:
			for j in junk:
				a = core.Addon("https://h/manifest.json", {"id": "x", "name": j or "n", "types": j, "resources": j, "idPrefixes": j, "behaviorHints": j,
					"catalogs": [{"type": j, "id": j, "name": j, "genres": j, "extra": j, "extraSupported": j, "extraRequired": j}, {"extra": [{"name": j, "options": j}]}]})
				a.supports("stream", "movie", "tt1"); [c.title for c in a.catalogs]
				core.fetch_json = lambda u, t=0: {"metas": j, "streams": j, "meta": j, "subtitles": j}
				a.catalogs[0].load(); core.load_streams(a, "movie", "t"); core.load_meta([a], "movie", "t"); core.load_subtitle_list([a], "movie", "t")
				core.fetch_json = lambda u, t=0: {"metas": [{"id": 5, "genres": j, "name": j}]}
				for m in a.catalogs[0].load(): core.summary(m)
				core.episodes({"videos": [{"id": 1, "season": j, "episode": j, "title": j}]})
				s = core.Stream("a", {"name": j, "title": j, "url": j, "infoHash": j, "fileIdx": j, "behaviorHints": {"bingeGroup": j, "proxyHeaders": {"request": j}}})
				s.label, s.group, s.address()
		finally:
			core.fetch_json = old

	def test_subtitles(self):
		c = core.parse_subtitles("\ufeff1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>Hi</i>\r\nthere\r\n\r\n2\r\n00:00:02,000 --> 00:00:04,000\r\nTwo\r\n".encode("utf-8"))
		starts = [x[0] for x in c]
		self.assertEqual(core.subtitle_at(c, starts, 1.5), "Hi\nthere")
		self.assertEqual(core.subtitle_at(c, starts, 2.2), "Hi\nthere\nTwo")
		self.assertEqual(core.subtitle_at(c, starts, 5), "")
		self.assertEqual(core.parse_subtitles("WEBVTT\n\n00:01.000 --> 00:02.000 line:1\nA")[0], (1.0, 2.0, "A"))
		self.assertEqual(core.parse_subtitles("1\n00:00:01,000 --> 00:00:02,000\nárvíztűrő".encode("cp1250"))[0][2], "árvíztűrő")

	def test_store(self):
		with tempfile.TemporaryDirectory() as d:
			s = core.Store(d); self.assertTrue(s.first_run)
			s.add(core.Addon("https://h/manifest.json", M))
			m = {"id": "tt1", "type": "movie", "name": "N"}
			s.set_progress(m, "tt1", 100, 1000)
			self.assertEqual(stat.S_IMODE(os.stat(d + "/addons.json").st_mode), 0o600)
			s = core.Store(d); self.assertFalse(s.first_run)
			self.assertEqual((len(s.addons), s.progress(m, "tt1")["pos"], len(s.watching())), (1, 100, 1))
			s.set_progress(m, "tt1", 990, 1000)
			self.assertEqual(s.watching(), [])

	def account(self, folder):
		n = Nuvio(); nuvio.BASE = n.base; self.addCleanup(n.server.shutdown)
		old, core.fetch_json = core.fetch_json, lambda u, t=0: dict(M, id=u.split("/")[2], catalogs=[{"type": "movie", "id": "a"}, {"type": "movie", "id": "b"}, {"type": "movie", "id": "g", "extra": [{"name": "genre", "isRequired": True, "options": ["Drama"]}]}])
		self.addCleanup(setattr, core, "fetch_json", old)
		s = core.Store(folder); s.add(core.Addon.install("https://own/manifest.json"))
		n.addons = [{"url": "https://one", "name": "One", "enabled": True}, {"url": "https://off/manifest.json", "enabled": False}, {"url": "https://two/k/manifest.json", "enabled": True}]
		row = lambda a, c, o, on=True, t="": {"addon_id": a, "type": "movie", "catalog_id": c, "order": o, "enabled": on, "custom_title": t}
		n.items = [row("two", "b", 3, t="Mine"), row("one", "a", 1), row("one", "b", 2, False), row("one", "g", 4), row("off", "a", 5), {"is_collection": True, "collection_id": "c1", "order": 0, "enabled": True}, {"is_collection": True, "collection_id": "c2", "order": 6, "enabled": False}]
		src = lambda a, c, g=None: {"addonId": a, "type": "movie", "catalogId": c, "genre": g}
		n.collections = [{"id": "c1", "title": "Col", "folders": [{"title": "F", "coverImageUrl": "u", "catalogSources": [src("one", "a", "X"), src("off", "a")]}, {"title": "Empty", "catalogSources": [src("off", "a")]}]}, {"id": "c2", "title": "Hidden", "folders": [{"title": "F", "catalogSources": [src("one", "a")]}]}]
		return n, s, nuvio.Account(s)

	def test_nuvio(self):
		with tempfile.TemporaryDirectory() as d:
			n, s, a = self.account(d)
			self.assertRaises(core.AddonError, a.sign_in, "me@x", "wrong"); self.assertFalse(a.signed_in)
			free, locked = a.sign_in("me@x", "right"); self.assertEqual(([p["name"] for p in free], locked), (["Main", "Kids"], 1))
			a.choose(free[0]); self.assertTrue(a.apply(a.sync(True)))
			self.assertEqual([x.base for x in s.addons], ["https://one", "https://two/k"]); self.assertEqual([x.base for x in s.aside], ["https://own"]); self.assertEqual([x.base for x in s.supporting("meta", "movie", "tt1")], [])
			want = ["Col", "a - Movies", "Mine", "g - Movies", "a - Movies", "a - Movies", "b - Movies"]
			got = a.layout(); self.assertEqual(got[0][3][0]["name"], "F"); self.assertEqual(len(got[0][3]), 1); self.assertEqual(got[0][3][0]["folder"][0][1], "X")
			self.assertEqual([g[0] for g in got][:4], want[:4]); self.assertNotIn("Hidden", [g[0] for g in got])
			self.assertNotIn(("one", "b"), [(g[1].addon.manifest["id"], g[1].id) for g in got if g[1]])
			path = os.path.join(d, "nuvio.json"); self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
			self.assertNotIn("right", open(path).read()); self.assertNotIn("me@x", open(path).read())
			before = os.stat(path).st_mtime_ns; self.assertFalse(a.apply(a.sync())); self.assertEqual(os.stat(path).st_mtime_ns, before)
			b = nuvio.Account(core.Store(d)); n.addons = n.addons[:1]; self.assertTrue(b.apply(b.sync()))
			self.assertEqual([x.base for x in b.store.addons], ["https://one"]); self.assertEqual([x.base for x in b.store.aside], ["https://own"])
			b.access = "stale"; b.sync()
			late = b.sync(); b.sign_out(); self.assertFalse(b.apply(late)); self.assertFalse(b.signed_in)
			self.assertEqual([x.base for x in core.Store(d).addons], ["https://own"]); self.assertEqual(core.Store(d).aside, []); self.assertEqual(open(path).read(), "{}")
			self.assertTrue(all("push" not in p and "delete" not in p for p, _ in n.calls))

	def test_nuvio_expired(self):
		with tempfile.TemporaryDirectory() as d:
			n, s, a = self.account(d); a.sign_in("me@x", "right"); a.apply(a.sync(True)); n.revoked = True; a.until = 0
			self.assertRaises(nuvio.SignedOut, a.sync); self.assertFalse(a.signed_in); self.assertEqual(len(s.addons), 2)

	def test_nuvio_phone(self):
		with tempfile.TemporaryDirectory() as d:
			n, s, a = self.account(d); n.turn = 5; self.assertRaises(core.AddonError, a.adopt, "bad"); self.assertFalse(a.signed_in)
			self.assertEqual(len(a.adopt("R5")[0]), 2); self.assertEqual(a.data["refresh"], "R6"); self.assertFalse(a.ready)

	def test_font(self):
		try:
			from fontTools.ttLib import TTFont
		except ImportError:
			return
		font = TTFont(os.path.join(os.path.dirname(core.__file__), "fonts", "cocostremio.ttf")); known = font.getBestCmap()
		for sign in "aőŰ€🎬💾⚡👤🔊🌍⚙🎄📺⭐✅🍿🔥📅\u200d\ufe0f\U0001f3fd":
			self.assertIn(ord(sign), known, sign)
		self.assertEqual(known[0x1f1ed], known[ord("H")]); self.assertEqual(font["hmtx"][known[0xfe0f]][0], 0)

	def test_colour_table(self):
		with open(os.path.join(os.path.dirname(core.__file__), "fonts", "colors.txt"), encoding="utf-8") as f:
			table = dict(line.rstrip("\n").split("\t") for line in f)
		for sign in "🎬 💾 ⚡ 👤 🔊 🌍 ⚙ 🔥 ✅ ❤ ⭐ 🇭🇺 🇬🇧 🇩🇪 🇪🇸 🇺🇸 🇨🇿 🇸🇰".split():
			self.assertIn(sign, table)
		for shapes in table.values():
			self.assertTrue(shapes and len(shapes) % 11 == 0 and len(shapes) <= 88)
			int(shapes, 16)

	def test_file_size(self):
		import threading
		from http.server import BaseHTTPRequestHandler, HTTPServer
		from CocoStremio import debug
		class Files(BaseHTTPRequestHandler):
			def do_GET(self):
				ranged = self.path.startswith("/ranged"); body = b"x" if ranged else b"x" * 50
				self.send_response(206 if ranged else 200)
				if ranged: self.send_header("Content-Range", "bytes 0-0/" + ("*" if "unknown" in self.path else "123456"))
				self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
			def log_message(self, *a): pass
		server = HTTPServer(("127.0.0.1", 0), Files); threading.Thread(target=server.serve_forever, daemon=True).start()
		base = "http://127.0.0.1:%d" % server.server_port
		try: self.assertEqual([debug.size_of(base + p) for p in ("/ranged.mkv#User-Agent=X", "/ranged-unknown.mkv", "/plain.mkv", "/list.m3u8")], [123456, 0, 50, 0])
		finally: server.shutdown(); server.server_close()

	def test_themes(self):
		import io
		from PIL import Image, ImageChops
		from CocoStremio import theme
		table = json.load(open(theme.ICONS + "/theme.json"))
		self.assertEqual({n[:-4] for n in os.listdir(theme.ICONS) if n.endswith(".png")}, set(table))
		for name, drawing in table.items():
			shipped, made = Image.open("%s/%s.png" % (theme.ICONS, name)), Image.open(io.BytesIO(theme.draw(drawing, *theme.NORMAL)))
			self.assertEqual((shipped.size, shipped.mode), (made.size, made.mode))
			self.assertLessEqual(max(high for _low, high in ImageChops.difference(shipped, made).getextrema()), 3, name)
		self.assertEqual(Image.open(io.BytesIO(theme.draw(table["card_1800"], "black", "blue"))).getpixel((0, 0)), (0, 0, 0))
		def light(color): return theme.light(theme.rgb(color))
		def contrast(one, two): return (max(light(one), light(two)) + .05) / (min(light(one), light(two)) + .05)
		colors = [c for row in theme.palette() for c in row]; self.assertEqual((len(colors), len(set(colors))), (50, 50))
		self.assertEqual([theme.background_of(t) for t in ("#123", "1a2B3c ", "red", "", None, "#12345")][:1] + [theme.background_of(t) for t in ("red", "", None, "#12345")], ["112233", None, None, None, None])
		colors += [theme.background_of(t) for t in ("ffffff", "ff0000", "00ff00", "0000ff", "ffff00")]
		for back, card, _circle, _off, _sign, muted in list(theme.BACKGROUNDS.values()) + [theme.shades(c) for c in colors]:
			self.assertGreater(contrast(muted, card), 4.5)
			for accent, behind in theme.ACCENTS.values():
				self.assertGreater(contrast(accent, back), 4.5); self.assertGreater(contrast("eef2ea", behind), 4.5)

	def test_translations(self):
		import ast, glob, re
		folder = os.path.dirname(core.__file__); used = set()
		for name in glob.glob(folder + "/*.py"):
			for node in ast.walk(ast.parse(open(name, encoding="utf-8").read())):
				if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_" and isinstance(node.args[0], ast.Constant): used.add(node.args[0].value)
		used |= set(re.findall(r"\{\{(.+?)\}\}", open(folder + "/remoteadd.py", encoding="utf-8").read())) - {r"(.+?)\\"}
		self.assertGreater(len(used), 150)
		for path in glob.glob(folder + "/locale/*.json"):
			table = json.load(open(path, encoding="utf-8"))
			self.assertEqual([t for t in used if t not in table and "(.+?)" not in t], [])
			for text, translated in table.items():
				self.assertEqual(sorted(re.findall(r"%[+.\d]*[a-z]", text)), sorted(re.findall(r"%[+.\d]*[a-z]", translated)), text)
				self.assertEqual(text.count("\n") > 0, translated.count("\n") > 0, text)

	def test_watched(self):
		store = core.Store(tempfile.mkdtemp()); film = {"id": "tt1", "type": "movie", "name": "A"}
		self.assertFalse(store.watched(film)); store.set_progress(film, "tt1", 100, 6000); self.assertFalse(store.watched(film))
		store.set_progress(film, "tt1", 5900, 6000); self.assertTrue(store.watched(film)); self.assertTrue(store.watched({"id": "tt1"}))
		show = {"id": "tt2", "type": "series", "name": "B", "videos": [{"id": "s", "season": 0, "released": "2020-01-01"}, {"id": "1", "season": 1, "released": "2020-01-01"}, {"id": "2", "season": 1, "released": "2020-01-08"}, {"id": "3", "season": 1, "released": "2999-01-01"}]}
		store.set_progress(show, "1", 99, 100); self.assertFalse(store.watched(show)); store.set_progress(show, "2", 99, 100); self.assertTrue(store.watched(show))

	FILM = {"id": "tt1", "type": "movie", "name": "A"}
	SHOW = {"id": "tt2", "type": "series", "name": "B", "videos": [{"id": "tt2:1:%d" % n, "season": 1, "episode": n, "released": "2020-01-01"} for n in (1, 2, 3)]}

	def tracked(self, use=("nuvio", "simkl")):
		folder = tempfile.mkdtemp(); n, s, a = self.account(folder); m = Simkl(); self.addCleanup(m.server.shutdown)
		for module, name, value in ((simkl, "BASE", m.base), (simkl, "CLIENT_ID", "test"), (tracking, "LOCK_WAIT", 0), (core, "finished_at", .9),
				(core, "load_meta", lambda addons, kind, ident: dict({"tt1": self.FILM, "tt2": self.SHOW}[ident]) if ident in ("tt1", "tt2") else None)):
			self.addCleanup(setattr, module, name, getattr(module, name)); setattr(module, name, value)
		if "nuvio" in use: a.sign_in("me@x", "right"); a.choose({"index": 1, "shared": False})
		k = simkl.Account(s)
		if "simkl" in use: d = k.begin(); self.assertEqual([k.poll(d), k.poll(d)], ["wait", "done"])
		t = tracking.Tracker(s, a, k); return n, m, s, t

	def pull(self, t):
		results, problem = t.pull(t.services()); self.assertIsNone(problem); return t.apply(results)

	def test_place(self):
		self.assertEqual(core.place(self.SHOW, "tt2:1:3"), [1, 3]); self.assertIsNone(core.place(self.FILM, "tt1"))
		self.assertEqual(core.place({"id": "kitsu:5", "type": "series"}, "kitsu:5:7"), [1, 7])
		self.assertEqual(core.place({"id": "x", "type": "series", "videos": [{"id": "odd", "season": 2, "number": 4}]}, "odd"), [2, 4]); self.assertIsNone(core.place({"id": "x", "type": "series"}, "odd"))
		self.assertEqual(core.external_ids({"id": "tmdb:5", "imdb_id": "tt9"}), {"imdb": "tt9", "tmdb": 5})

	def test_finished_setting(self):
		n, m, s, t = self.tracked(())
		core.finished_at = .95; s.set_progress(self.FILM, "tt1", 92, 100); self.assertFalse(s.watched(self.FILM))
		core.finished_at = .8; s.set_progress(self.FILM, "tt1", 82, 100); self.assertTrue(s.watched(self.FILM))

	def test_send_nuvio(self):
		n, m, s, t = self.tracked(("nuvio",))
		s.set_progress(self.SHOW, "tt2:1:2", 600, 3000); n.broken = True; self.assertIsNotNone(t.flush()); self.assertFalse(n.progress)
		n.broken = False; t = tracking.Tracker(s, t.nuvio, t.simkl); self.assertIsNone(t.flush()); self.assertEqual(t.data["queue"]["nuvio"], {})
		row = n.progress["tt2", 1, 2]; self.assertEqual((row["position"], row["duration"], row["video_id"], row["content_type"]), (600000, 3000000, "tt2:1:2", "series"))
		core.finished_at = .8; s.set_progress(self.SHOW, "tt2:1:2", 2500, 3000); t.flush(); self.assertIn(("tt2", 1, 2), n.watched); self.assertEqual(n.progress["tt2", 1, 2]["position"], 3000000)
		s.set_progress(self.SHOW, "tt2:1:2", 0, 1); t.flush(); self.assertFalse(n.watched or n.progress)
		s.set_progress(self.FILM, "tt1", 1, 1); t.flush(); self.assertIn(("tt1", None, None), n.watched); self.assertFalse(n.progress)
		self.pull(t); self.assertTrue(s.watched(self.FILM)); self.assertFalse(s.progress(self.SHOW, "tt2:1:2").get("done"))
		s.set_progress({"id": "live", "type": "tv"}, "live", 50, 100); self.assertEqual(t.data["queue"]["nuvio"], {})

	def test_nuvio_own_mark(self):
		"""Nuvio marks at 90 %, a higher setting here must not be overruled by that."""
		n, m, s, t = self.tracked(("nuvio",)); core.finished_at = .95; self.pull(t)
		s.set_progress(self.FILM, "tt1", 5520, 6000); t.flush(); self.assertTrue(n.watched); self.pull(t)
		self.assertEqual(s.progress(self.FILM, "tt1")["pos"], 5520); self.assertFalse(s.watched(self.FILM))

	def test_read_nuvio(self):
		n, m, s, t = self.tracked(("nuvio",)); now = tracking.now()
		old = {"content_id": "tt2", "content_type": "series", "season": 1, "episode": 1}
		n.put("watched", dict(old, watched_at=now - 9000)); n.put("progress", dict(old, episode=2, video_id="tt2:1:2", position=600000, duration=3000000, last_watched=now - 5000))
		n.put("progress", {"content_id": "nobody", "content_type": "movie", "video_id": "nobody", "position": 600000, "duration": 3000000, "last_watched": now})
		self.assertTrue(self.pull(t)); self.assertEqual([x["id"] for x in s.watching()], ["tt2"]); self.assertEqual(s.progress(self.SHOW, "tt2:1:2")["pos"], 600)
		self.assertTrue(s.progress(self.SHOW, "tt2:1:1")["done"]); self.assertEqual(s.last_video(self.SHOW), "tt2:1:2"); self.assertEqual([w["id"] for w in t.data["nuvio"]["waiting"]], ["nobody"])
		self.assertFalse(self.pull(t)); self.assertFalse(t.data["queue"].get("nuvio"))
		s.set_progress(self.SHOW, "tt2:1:2", 1200, 3000)  # Newer here than what comes now.
		n.put("progress", dict(old, episode=2, video_id="tt2:1:2", position=60000, duration=3000000, last_watched=now - 1000)); self.pull(t); self.assertEqual(s.progress(self.SHOW, "tt2:1:2")["pos"], 1200)
		later = tracking.now() + 5000
		for e in (2, 3): n.put("watched", dict(old, episode=e, watched_at=later))
		self.pull(t); self.assertTrue(s.watched(self.SHOW)); n.cut("watched", ("tt2", 1, 3)); self.pull(t); self.assertFalse(s.watched(self.SHOW))
		again = core.Store(s.folder); self.assertTrue(again.progress(self.SHOW, "tt2:1:1")["done"])
		t.nuvio.sign_out(); t.forget("nuvio"); self.assertFalse(s.progress(self.SHOW, "tt2:1:1").get("done")); self.assertNotIn("nuvio", t.data)

	def test_other_profile(self):
		n, m, s, t = self.tracked(("nuvio",)); s.set_progress(self.FILM, "tt1", 600, 6000); late = t.pull(["nuvio"])[0]
		t.nuvio.choose({"index": 2, "shared": False}); self.assertFalse(t.apply(late)); t.flush(); self.assertFalse(n.progress)

	def test_send_simkl(self):
		n, m, s, t = self.tracked(("simkl",)); simkl.last_write[0] = -9
		s.set_progress(self.SHOW, "tt2:1:2", 300, 3000, False); self.assertFalse(t.data["queue"])
		m.busy = 1; s.set_progress(self.SHOW, "tt2:1:2", 600, 3000); self.assertIsNone(t.flush())
		self.assertEqual(m.writes()[-1], ("/scrobble/pause", {"progress": 20.0, "show": {"title": "B", "ids": {"imdb": "tt2"}}, "episode": {"season": 1, "number": 2}}))
		s.set_progress(self.SHOW, "tt2:1:2", 2900, 3000); t.flush(); path, body = m.writes()[-1]
		self.assertEqual((path, body["shows"][0]["seasons"][0]["number"], body["shows"][0]["seasons"][0]["episodes"][0]["number"]), ("/sync/history", 1, 2)); self.assertRegex(body["shows"][0]["seasons"][0]["episodes"][0]["watched_at"], r"^20\d\d-.+Z$")
		s.set_progress(self.SHOW, "tt2:1:2", 0, 1); t.flush(); path, body = m.writes()[-1]; self.assertEqual((path, body["shows"][0]["seasons"]), ("/sync/history/remove", [{"number": 1, "episodes": [{"number": 2}]}]))
		s.set_progress(self.FILM, "tt1", 1, 1); s.set_progress(self.FILM, "tt1", 0, 1); t.flush(); self.assertEqual(m.writes()[-1], ("/sync/add-to-list", {"movies": [{"title": "A", "ids": {"imdb": "tt1"}, "to": "plantowatch"}]}))
		count = len(m.writes()); odd = {"id": "x", "type": "series", "name": "X", "imdb_id": "tt5"}; s.set_progress(odd, "odd", 99, 100); t.flush(); self.assertEqual(len(m.writes()), count, "an unknown episode must not mark the whole series")

	def test_read_simkl(self):
		n, m, s, t = self.tracked(("simkl",)); simkl.last_write[0] = -9; stamp = tracking.iso(tracking.now() - 60000)
		m.items = {"movies": [{"status": "completed", "last_watched_at": stamp, "movie": {"ids": {"imdb": "tt1", "tmdb": "7"}}}],
			"shows": [{"status": "watching", "show": {"ids": {"imdb": "tt2"}}, "seasons": [{"number": 1, "episodes": [{"number": 1, "watched_at": stamp}, {"number": 3}]}]}],
			"anime": [{"status": "watching", "show": {"ids": {"imdb": "tt3"}}, "seasons": [{"number": 1, "episodes": [{"number": 1, "tvdb": {"season": 2, "episode": 5}, "watched_at": stamp}]}]}]}
		m.playback = [{"id": 4, "progress": 40, "paused_at": stamp, "type": "episode", "show": {"ids": {"imdb": "tt2"}}, "episode": {"season": 1, "number": 2}}]
		self.pull(t); self.assertTrue(s.watched(self.FILM)); self.assertTrue(s.watched({"id": "tmdb:7", "type": "movie"}))
		self.assertEqual([bool(s.progress(self.SHOW, "tt2:1:%d" % e).get("done")) for e in (1, 2, 3)], [True, False, False]); self.assertEqual(s.progress(self.SHOW, "tt2:1:2")["share"], .4)
		self.assertTrue(s.progress({"id": "tt3", "type": "series"}, "tt3:2:5")["done"]); self.assertEqual([x["id"] for x in s.watching()], ["tt2"])
		count = len(m.calls); self.assertFalse(self.pull(t)); self.assertEqual(len(m.calls), count + 1, "nothing changed, one question is enough")
		s.forget_progress(self.SHOW); t.flush(); self.assertEqual(m.playback, []); self.assertEqual(s.watching(), [])
		m.items, m.all, m.removed = {}, "2026-01-02T00:00:00Z", "2026-01-02T00:00:00Z"; self.pull(t); self.assertFalse(s.watched(self.FILM))

	def test_simkl_account(self):
		n, m, s, t = self.tracked(("simkl",)); k = t.simkl; path = os.path.join(s.folder, "simkl.json"); self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
		m.turn += 1; k.call("GET", "/sync/activities"); self.assertEqual(k.data["access"], "AT%d" % m.turn)
		k.data["refresh"], k.data["until"] = "gone", 0; self.assertRaises(simkl.SignedOut, k.call, "GET", "/sync/activities"); self.assertFalse(k.ready); self.assertEqual(open(path).read(), "{}")
		m.scope = "media:read"; self.assertRaises(core.AddonError, k.poll, k.begin()); self.assertFalse(k.ready)

	ROW = {"content_id": "tmdb:7", "content_type": "movie", "name": "A", "poster": None, "imdb_rating": 7.5, "genres": ["Drama"], "added_at": 5}

	def test_list(self):
		n, m, s, t = self.tracked(("nuvio",)); ids = lambda: [x["id"] for x in s.saved()]
		mine = {"id": "tt9", "type": "movie", "name": "Mine", "imdbRating": "8.1", "genres": ["Drama"]}
		s.toggle_saved(mine); self.assertEqual(ids(), ["tt9"]); self.assertFalse(t.data["queue"].get("nuvio"), "before the first look it stays here")
		n.save(self.ROW); n.save({"content_id": "tt2", "content_type": "series", "name": "B", "added_at": 9}); self.pull(t)
		self.assertEqual(ids(), ["tt9", "tt2", "tmdb:7"]); self.assertEqual(s.saved()[2]["imdbRating"], "7.5"); self.assertEqual(len(n.library), 2, "nothing is uploaded unasked")
		self.assertTrue(s.is_saved({"id": "tt1", "type": "movie", "moviedb_id": 7})); self.assertFalse(s.is_saved({"id": "tt1", "type": "movie"}))
		self.assertFalse(s.toggle_saved({"id": "tt1", "type": "movie", "moviedb_id": 7})); t.flush(); self.assertNotIn((1, "movie", "tmdb:7"), n.library)
		self.assertTrue(s.toggle_saved(dict(self.FILM, imdbRating="6", releaseInfo="1999"))); t.flush(); row = n.library[1, "movie", "tt1"]
		self.assertEqual((row["name"], row["imdb_rating"], row["release_info"], row["poster_shape"]), ("A", 6.0, "1999", "POSTER")); self.assertGreater(row["added_at"], 1e12)
		self.pull(t); self.assertEqual(ids(), ["tt1", "tt9", "tt2"]); self.assertFalse(self.pull(t))
		with t.together(): self.assertEqual(s.share_saved(), 1)
		self.assertEqual(s.own_saved(), []); t.flush(); self.assertIn((1, "movie", "tt9"), n.library); self.assertEqual(sorted(ids()), ["tt1", "tt2", "tt9"])
		self.pull(t); n.unsave("movie", "tt9"); self.pull(t); self.assertEqual(ids(), ["tt1", "tt2"], "removed elsewhere")
		self.assertEqual([x["id"] for x in core.Store(s.folder).listed.values() for x in [x["meta"]]].count("tt1"), 1)

	def test_list_offline(self):
		n, m, s, t = self.tracked(("nuvio",)); n.save(self.ROW); self.pull(t); n.broken = True; s.toggle_saved(self.FILM); s.toggle_saved({"id": "tmdb:7", "type": "movie"}); self.assertIsNotNone(t.flush())
		n.broken = False; n.save({"content_id": "tt3", "content_type": "movie", "name": "C", "added_at": 1}); self.pull(t); self.assertEqual([x["id"] for x in s.saved()], ["tt1", "tt3"], "what waits is not undone")
		t.data["nuvio"].pop("list"); self.pull(t); self.assertEqual([x["id"] for x in s.saved()], ["tt1", "tt3"], "also not by a full look")
		t.flush(); self.assertEqual(sorted(k[2] for k in n.library), ["tt1", "tt3"])
		n.broken = True; s.toggle_saved({"id": "tt4", "type": "movie", "name": "D"}); t.flush(); t.nuvio.sign_out(); t.forget("nuvio"); self.assertEqual([x["id"] for x in s.saved()], ["tt4"], "unsent titles are kept")
		self.assertEqual(core.Store(s.folder).listed, {})

	def test_list_profiles(self):
		n, m, s, t = self.tracked(("nuvio",)); n.save(self.ROW); n.save({"content_id": "kid", "content_type": "movie", "name": "K", "added_at": 1}, 2); self.pull(t); s.toggle_saved(self.FILM)
		t.nuvio.choose({"index": 2, "shared": False}); self.assertEqual(s.saved(), [], "the list of the other profile is not shown"); t.flush(); self.assertIn((1, "movie", "tt1"), n.library); self.assertNotIn((2, "movie", "tt1"), n.library)
		self.pull(t); self.assertEqual([x["id"] for x in s.saved()], ["kid"])

	def test_list_missing(self):
		n, m, s, t = self.tracked(("nuvio",)); n.listless = True; n.put("watched", {"content_id": "tt1", "content_type": "movie", "watched_at": tracking.now()}); self.pull(t)
		self.assertTrue(s.watched(self.FILM)); s.toggle_saved(self.FILM); self.assertEqual(len(s.saved()), 1); self.assertFalse(t.data["queue"].get("nuvio"))

	def series(self, *released):
		return dict(self.SHOW, videos=[{"id": "tt2:%d:%d" % (1 + i // 3, 1 + i % 3), "season": 1 + i // 3, "episode": 1 + i % 3, "title": "T%d" % i, "released": r} for i, r in enumerate(released)] + [{"id": "tt2:0:1", "season": 0, "episode": 1, "released": "2019-01-01"}])

	def test_next_episode(self):
		s = core.Store(tempfile.mkdtemp()); past, future = "2020-01-01T00:00:00.000Z", "2999-01-01T00:00:00.000Z"; show = self.series(past, past, past, past, future)
		self.assertIsNone(s.upcoming(show)); s.set_progress(show, "tt2:1:3", 700, 3000); self.assertEqual(s.upcoming(show)["id"], "tt2:1:3"); self.assertEqual(s.next_line(show), "1x03  T2   (at 0:11:40)")
		s.set_progress(show, "tt2:1:3", 2990, 3000); self.assertEqual(s.next_line(show), "2x01  T3"); self.assertEqual(len(s.watching()), 1); self.assertEqual(s.outdated(3600, 5)[0]["id"], "tt2"); s.learn(show); self.assertEqual(s.outdated(3600, 5), [])
		s.set_progress(show, "tt2:2:1", 2990, 3000); self.assertEqual(s.watching(), [], "nothing is out"); again = core.Store(s.folder); self.assertEqual(again.watching(), [])
		film = dict(self.FILM); s.set_progress(film, "tt1", 100, 6000); new = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - 1)); s.entry(show)["time"] -= 999; s.learn(self.series(past, past, past, past, new))
		self.assertEqual([x["id"] for x in s.watching()][0], "tt2" if core.when_released({"released": new}) >= s.entry(film)["time"] else "tt1"); self.assertEqual(s.next_line(show), "2x02  T4"); self.assertEqual(s.next_line(film), "(at 0:01:40)")
		s.set_progress(show, "tt2:1:1", 2990, 3000); self.assertEqual(s.upcoming(show)["id"], "tt2:1:2", "the first that was not watched"); s.set_progress(show, "tt2:0:1", 2990, 3000); self.assertEqual(s.upcoming(show)["id"], "tt2:1:2", "after a special")

	def test_watched_again(self):
		s = core.Store(tempfile.mkdtemp()); show = self.series("2020-01-01", "2020-01-01", "2020-01-01"); s.mark(show, ["tt2:1:1", "tt2:1:2", "tt2:1:3"], True); self.assertIsNone(s.upcoming(show)); self.assertEqual(s.watching(), [])
		s.set_progress(show, "tt2:1:1", 2990, 3000); self.assertEqual(s.next_line(show)[:4], "1x02"); self.assertEqual(len(s.watching()), 1)
		s.set_progress(show, "tt2:1:1", 1, 1); self.assertEqual(s.watching(), [], "a mark is not watching again")

	def test_next_stale(self):
		n, m, s, t = self.tracked(("nuvio",)); show = self.series("2020-01-01", "2020-01-01", "2020-01-01", "2020-01-01"); s.set_progress(show, "tt2:1:1", 2990, 3000); s.learn(show); t.flush(); self.pull(t); self.assertEqual(s.outdated(3600, 5), [])
		n.put("watched", {"content_id": "tt2", "content_type": "series", "season": 1, "episode": 2, "watched_at": tracking.now() + 9000}); self.pull(t); self.assertEqual(len(s.watching()), 1); self.assertEqual(s.next_line(show), "")
		s.entry(show)["looked"] -= 700; self.assertEqual(len(s.outdated(3600, 5)), 1); s.learn(show); self.assertEqual(s.next_line(show)[:4], "1x03")

	def test_marks(self):
		n, m, s, t = self.tracked(); simkl.last_write[0] = -9; show = self.series(*["2020-01-01"] * 6); s.set_progress(show, "tt2:1:2", 600, 3000); t.flush(); self.assertIn(("tt2", 1, 2), n.progress)
		m.playback = [{"id": 4, "progress": 20, "paused_at": "2026-01-01T00:00:00Z", "show": {"ids": {"imdb": "tt2"}}, "episode": {"season": 1, "number": 2}}, {"id": 5, "progress": 20, "paused_at": "2026-01-01T00:00:00Z", "show": {"ids": {"imdb": "tt2"}}, "episode": {"season": 9, "number": 2}}]
		calls = len(n.calls); self.assertEqual(s.mark(show, ["tt2:1:1", "tt2:1:2", "tt2:1:3", "tt2:2:1"], True), 4); self.assertIsNone(t.flush()); self.assertEqual(sorted(k[1:] for k in n.watched), [(1, 1), (1, 2), (1, 3), (2, 1)]); self.assertFalse(n.progress); self.assertEqual(len(n.calls) - calls, 2, "one request for all")
		path, body = [w for w in m.writes() if "history" in w[0]][-1]; self.assertEqual((path, [(x["number"], [e["number"] for e in x["episodes"]]) for x in body["shows"][0]["seasons"]]), ("/sync/history", [(1, [1, 2, 3]), (2, [1])])); self.assertEqual([x["id"] for x in m.playback], [5])
		self.assertEqual(s.next_line(show)[:4], "2x02"); self.pull(t); self.assertEqual(s.last_video(show), "tt2:2:1"); self.assertEqual(s.mark(show, ["tt2:1:1"], True), 0)
		self.assertEqual(s.mark(show, ["tt2:1:1", "tt2:1:2", "tt2:1:3"], False), 3); s.set_progress(show, "tt2:1:1", 1, 1); t.flush(); self.assertEqual(sorted(k[1:] for k in n.watched), [(1, 1), (2, 1)], "the sequence of the changes is kept")
		self.assertEqual([w[0] for w in m.writes() if "history" in w[0]][-2:], ["/sync/history/remove", "/sync/history"])

	def test_streams_arranged(self):
		S = lambda name, text="", addon="a", **hints: core.Stream(addon, {"name": name, "description": text, "url": "http://x", "behaviorHints": hints})
		self.assertEqual(S("X 4K", "Film.2019.2160p\n💾 12,5 GB 🔊 5.1 🇭🇺/🇬🇧").traits, (2160, int(12.5 * 1024 ** 3), {"hun", "eng"})); self.assertEqual(S("4KHub", "1080p 850 MB 40 GB/s", videoSize=123).traits, (1080, 123, set()))
		self.assertEqual(S("x", "The Rum Diary por favor 5.1").traits, (0, 0, set())); self.assertEqual(S("x", "Film.HUN.1920x1080 Magyar").traits, (1080, 0, {"hun"})); self.assertEqual(S("SD", "700MB").traits, (480, 700 * 1024 ** 2, set())); self.assertEqual(S("x", "20 Mb/s 10 GBps").traits[1], 0)
		a, b, c, d = S("720p 1 GB"), S("2160p 20 GB 🇭🇺"), S("unknown"), S("2160p 9 GB", addon="b"); every = [a, b, c, d]
		self.assertEqual(core.arrange(every), every); self.assertEqual(core.arrange(every, "quality"), [b, d, a, c]); self.assertEqual(core.arrange(every, "small"), [a, d, b, c]); self.assertEqual(core.arrange(every, "large"), [b, d, a, c]); self.assertEqual(core.arrange(every, "language", 0, "hun"), [b, a, c, d]); self.assertEqual(core.arrange(every, "", 1080), [a, c])
		old = S("2160p", addon="b", bingeGroup="g"); self.assertIsNone(core.alike(every, old, False)); self.assertIs(core.alike(every, old, True), d); same = S("x", bingeGroup="g"); self.assertIs(core.alike(every + [same], old, False), same); self.assertIsNone(core.alike(every, S("no idea"), True))

	def test_segments(self):
		answers, asked = {}, []; old = core.fetch; self.addCleanup(setattr, core, "fetch", old)
		def fetch(url, *a): asked.append(url); return json.dumps(answers).encode()
		core.fetch = fetch; part = lambda a, b: {"start_sec": a, "end_sec": b}
		answers.update(intro=part(10, 70), recap=None, outro=part(2900, 3000), post_credits=None); self.assertEqual(core.load_segments(self.SHOW, "tt2:1:2"), [("intro", 10, 70), ("outro", 2900, 3000)]); self.assertTrue(asked[0].endswith("?imdb_id=tt2&season=1&episode=2"))
		self.assertEqual(core.load_segments(self.FILM, "tt1"), [("intro", 10, 70)]); answers["post_credits"] = part(2950, 2990); self.assertEqual(core.load_segments(self.FILM, "tt1")[1], ("outro", 2900, 2950))
		answers.update(intro=part(70, 10), outro={"start_sec": "x"}, post_credits=5); self.assertEqual(core.load_segments(self.SHOW, "tt2:1:2"), []); many = len(asked)
		self.assertEqual(core.load_segments({"id": "kitsu:1", "type": "series"}, "kitsu:1:2"), []); self.assertEqual(core.load_segments({"id": "tt5", "type": "tv"}, "tt5"), []); self.assertEqual(core.load_segments(self.SHOW, "tt2:0:1"), []); self.assertEqual(len(asked), many)

	def test_best_first(self):
		m = lambda i, n: {"id": i, "type": "movie", "name": n}
		self.assertEqual([x["id"] for x in core.best_first([m("1", "Prison Break"), m("2", "Zebra"), m("3", "Breaking Bad"), m("4", "Bréking"), m("3", "Breaking Bad"), {"id": "5", "type": "x"}], "BRE")], ["3", "4", "1", "2", "5"])
		self.assertEqual(core.fold("Árvíztűrő"), "arvizturo"); self.assertEqual(len(core.best_first([m("1", "What? (2)")], "(2")), 1)

	def test_home_rows(self):
		s = core.Store(tempfile.mkdtemp()); names = ["w", "l", "a", "b", "c"]; self.assertEqual(s.visible_rows(names), names)
		s.save_rows("home", ["b", "w", "l", "a", "c"], ["a"]); s = core.Store(s.folder); self.assertEqual(s.visible_rows(names), ["b", "w", "l", "c"]); self.assertEqual(s.visible_rows(["a", "b", "c"]), ["b", "c"], "empty rows")
		self.assertEqual(s.visible_rows(["w", "l", "a", "b", "new", "c"]), ["b", "new", "w", "l", "c"], "a new row follows its neighbour"); self.assertEqual(s.visible_rows(["new", "b"]), ["new", "b"])
		s.save_rows("home", ["l", "w", "own"], []); self.assertEqual(s.home["hidden"], ["a"], "rows of a signed out account are remembered"); self.assertEqual(s.visible_rows(["w", "own"]), ["w", "own"])
		self.assertEqual([n for n in s.home["order"] if n in "bac"], ["b", "a", "c"]); s.save_rows("home", ["a", "b"], [], ["c", "w", "l"]); s = core.Store(s.folder); self.assertEqual(s.visible_rows(names), ["a", "b"]); s.save_rows("home", [], [], names); self.assertEqual(s.visible_rows(names), []); s.save_rows("home", names, []); self.assertEqual(s.visible_rows(names), names); open(os.path.join(s.folder, "home.json"), "w").write("[1]"); self.assertEqual(core.Store(s.folder).visible_rows(names), names)

	def test_search_rows(self):
		s = core.Store(tempfile.mkdtemp()); s.save_rows("search", ["b", "a"], ["a"]); s = core.Store(s.folder)
		self.assertEqual(s.visible_rows(["a", "b", "c"], "search"), ["b", "c"]); self.assertEqual(s.visible_rows(["a", "b", "c"]), ["a", "b", "c"], "the home page has its own order")

	def test_previous_searches(self):
		s = core.Store(tempfile.mkdtemp()); [s.remember_search(q) for q in ("dune", " a  varázsló ", "", "elf", "DUNE")]; s = core.Store(s.folder)
		self.assertEqual(s.searches, ["DUNE", "elf", "a varázsló"]); s.forget_search("elf"); self.assertEqual(core.Store(s.folder).searches, ["DUNE", "a varázsló"])
		[s.remember_search("q%d" % n) for n in range(20)]; self.assertEqual((len(s.searches), s.searches[0]), (10, "q19")); s.forget_search(); self.assertEqual(core.Store(s.folder).searches, [])

	def test_people(self):
		self.assertEqual(core.names(["A B", {"name": "C"}, None, "A B"]), ["A B", "C"]); self.assertEqual(core.names("A, B"), ["A", "B"]); self.assertEqual(core.names(None), [])
		self.assertEqual(core.trailers({"trailers": [{"source": "VFkjBy2b50Q"}, {"source": "bad&x"}], "trailerStreams": [{"ytId": "VFkjBy2b50Q"}]}), ["VFkjBy2b50Q"])

if __name__ == "__main__":
	unittest.main()
