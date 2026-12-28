"""Drives the real screens against live public add-ons and a local stream add-on."""
from stage import *
installed = lambda: sum(not a.builtin for a in settings.store.addons)
home = s.open(ui.Home); fe.pump(20); shot("1-home")
ok(fe.Nav.current is None, "the TV channel stops while CocoStremio is open")
ok(installed() == 2 and home.selected(), "first run installs add-ons and fills the home screen")
films = [x for x in settings.store.addons if x.builtin]
if films:
	ok(home.shelf().catalog.addon is films[0] and len(home.shelf().metas) == 5, "test films are the first row")
	s.press("ok"); fe.pump(20); s.press("ok"); fe.pump(20); shot("0-testfilm"); s.press("ok")
	ok(isinstance(s.top, player.CocoStremioPlayer) and fe.Nav.played[-1].path.endswith("bunny/movie.mp4"), "test film starts")
	s.press("cancel"); s.press("cancel"); s.press("cancel")
	saved = json.load(open(os.path.join(settings.store.folder, "addons.json")))
	ok(len(saved) == 2 and "testfilms" not in str(saved), "test films are not saved")
	settings.store.remove(films[0]); home.build(); fe.pump(20)
for _ in range(12): s.press("right")
fe.pump(20); ok(home.shelf().index == 12 and home.shelf().first == 4, "row scrolls")
s.press("blue"); ok(home.shelves[0].title == "My list" and home.shelf().catalog, "saving a title keeps the selection")
s.press("down"); s.press("up"); s.press("green"); fe.pump(20); shot("2-grid")
def blank():
	g = s.top; return [m["name"] for r in g.strips for i, m in enumerate(r.shown) if isinstance(m, dict) and m.get("poster") and not g["%s_p%d" % (r.name, i)].visible]
print("   blank cards:", blank()); ok(len(blank()) <= 1, "posters are shown, WebP included")
ok(not [f for f in os.listdir(images._cache_folder()) if f.endswith(".bmp")], "no temporary pictures are left")
for _ in range(9): s.press("down")
fe.pump(20); ok(len(s.top.metas) > 60, "grid loads more pages (%d titles)" % len(s.top.metas))
s.press("yellow"); s.top.close(("Drama", "Drama")); fe.pump(20); ok(len(s.top.metas) > 5 and s.top.genre == "Drama", "genre filter")
ok(0 < sum(k[1]*k[2]*4 for k in images._decoded) <= images.MAX_DECODED, "decoded pictures stay within the limit")
s.press("cancel"); s.press("red"); f = s.top; ok(isinstance(f, ui.Search), "the search opens"); shot("3-search-empty"); asked = []; suggest = core.suggest; core.suggest = lambda q: asked.append(q) or suggest(q)
[s.press("right") for _ in range(9)]; ok(not f.in_results, "without titles there is nothing to go to"); [s.press("left") for _ in range(9)]
s.press("right"); s.press("ok"); ok(f.typed == "b" and not f.timer.active, "one letter asks nothing"); f.write("r"); f.write("e"); ok(f.timer.active and not asked, "it waits for a pause"); f.timer.fire(); f.write("a"); f.timer.fire(); fe.pump(20); ok(asked[-1] == "brea" and any(m["name"] == "Breaking Bad" for m in f.metas) and f.metas == core.best_first(f.metas, "brea"), "titles while typing: %s" % [m["name"] for m in f.metas][:4]); shot("3-search")
count = len(asked); s.press("red"); f.timer.fire(); fe.pump(20); s.press("yellow"); s.press("red"); f.write("a"); ok(not f.waiting and len(asked) <= count + 1, "known texts are not asked again")
[s.press("right") for _ in range(5)]; ok(f.in_results and f.index == 0, "right goes to the titles"); s.press("right"); s.press("down"); s.press("down"); ok(f.index == 7, "and moves there"); shot("3-search-results"); s.press("ok"); fe.pump(20); ok(isinstance(s.top, ui.Details) and s.top.meta["name"] == f.metas[7]["name"], "ok opens the title"); s.press("cancel"); s.press("cancel"); ok(s.top is f and not f.in_results, "exit goes back to the letters")
[s.press("left") for _ in range(9)]; [s.press("down") for _ in range(9)]; ok(f.row == 7, "the search key is below"); shot("3-search-keys"); s.press("up"); s.press("right"); s.press("right"); ok(f.row == 6 and f.column == 4 or print(f.row, f.column), "the wide keys are one step each"); s.press("ok"); ok(f.typed == "" and not f.metas, "clear")
[s.press(k) for k in "2255"]; ok(f.typed == "bk", "number keys type letters: " + f.typed); s.press("blue"); s.top.close(None); ok(f.typed == "bk", "the other keyboard can be left"); s.press("blue"); s.top.close("wizard of oz"); core.suggest = suggest; ok(isinstance(s.top, ui.Results), "what is confirmed there is searched at once"); s.press("cancel")
f.row, f.column = 7, 3; s.press("ok"); ok(isinstance(s.top, ui.Results), "so does the search key"); s.press("cancel"); f.row = f.column = 0
s.press("green"); fe.pump(20); g = s.top; print("   ", [(x.title, len(x.metas)) for x in g.shelves]); ok(isinstance(g, ui.Results) and len(g.shelves) > 1 and any("Oz" in m["name"] for m in g.shelves[0].metas) and [x.title for x in g.shelves][:2] == ["Cinemeta: Movies", "Cinemeta: Series"], "the green button gives a row for each add-on"); shot("3-search-rows")
size = len(g.shelves[0].metas); [s.press("right") for _ in range(size + 3)]; fe.pump(5); ok(len(g.shelves[0].metas) == size, "a search is asked once"); s.press("green"); fe.pump(5); ok(isinstance(s.top, ui.Grid) and len(s.top.metas) == size, "see all shows only the results"); s.press("cancel"); s.press("ok"); fe.pump(20); ok(isinstance(s.top, ui.Details), "a result opens"); s.press("cancel"); s.press("cancel"); ok(s.top is f, "back to the letters")
past = settings.store.searches; ok(past[0] == "wizard of oz" and len(past) == 2, "searches and opened titles are remembered: %s" % past); s.press("cancel"); s.press("red"); f = s.top; [settings.store.remember_search(q) for q in ("Dűne", "a varázsló", "elf", "breaking bad")]; f.draw(); shot("3-search-past"); ok(f["past"].visible and f["h0"].text.strip() == "breaking bad" and f["h5"].visible and not f["h6"].visible, "they are listed when the search opens")
[s.press("right") for _ in range(6)]; ok(f.in_results and f["key_red"].text == "Remove", "right goes to them"); s.press("down"); shot("3-search-past-chosen"); s.press("red"); ok("elf" not in settings.store.searches and f.in_results, "one can be removed"); s.press("up"); s.press("ok"); fe.pump(20); ok(isinstance(s.top, ui.Results) and s.top.query == "breaking bad" and any(m["name"] == "Breaking Bad" for x in s.top.shelves for m in x.metas), "ok shows the rows of the add-ons"); shot("3-search-again"); s.press("cancel"); ok(s.top is f and f.in_results, "and exit leads back to the list")
f.change("d"); ok(f.previous() == ["Dűne"], "one letter narrows them"); f.change(""); [s.press("right") for _ in range(6)]; s.press("left"); ok(not f.in_results, "left goes back"); [s.press("right") for _ in range(6)]; f.index = f.previous().index("wizard of oz"); s.press("green"); fe.pump(20); ok(isinstance(s.top, ui.Results) and s.top.query == "wizard of oz", "green asks all add-ons again"); s.press("cancel"); ok(f.in_results and f.index == 0 and f.previous()[0] == "wizard of oz", "it is the newest then"); s.press("yellow"); ok(not settings.store.searches and not f.in_results and not f["past"].visible, "all can be removed")
g = s.open(ui.Results, "wizard of oz"); fe.pump(20); loads = []; load = core.Catalog.load; core.Catalog.load = lambda c, *a, **k: loads.append(c) or load(c, *a, **k); was = [x.key for x in g.shelves]; s.press("menu"); r = s.top; ok(isinstance(r, ui.SearchRows) and "b0_2" in r and "b0_3" not in r and len(r.order) >= 2, "the search add-ons can be edited from the results"); s.press("down"); s.press("ok"); s.press("down"); s.press("yellow"); ok("(off)" in r["gone1"].text and r["key_yellow"].text == "Turn on", "one can be turned off"); shot("3-search-addons"); first, off = r.order[0], r.order[1]; s.press("green"); fe.pump(20)
ok(s.top is g and g.shelves[0].key == first and off not in [x.key for x in g.shelves] and not loads, "the results follow without asking again"); s.press("cancel")
g = s.open(ui.Results, "dune"); fe.pump(20); ok(loads and off not in [x.key for x in ui.with_keys([ui.Shelf("", c) for c in loads])], "one that is off is never asked"); s.press("menu"); r = s.top; r.hidden = set(r.order); s.press("cancel"); fe.pump(5); ok("Menu key" in g["info"].text and not g.shelves, "with all off it says how to turn them on"); s.press("menu"); s.press("blue"); s.press("yellow"); s.press("green"); s.press("green"); fe.pump(20); ok([x.key for x in g.shelves] == was or print(was, [x.key for x in g.shelves]), "and all come back"); core.Catalog.load = load; s.press("cancel")
e = s.open(ui.Results, "qzxqzxqzxv"); fe.pump(20); ok(not e.shelves and e["title"].text == "No titles found", "nothing found is said"); addons, settings.store.addons = settings.store.addons, []; e.build(); ok("can search" in e["info"].text, "and that no add-on can search"); settings.store.addons = addons; s.press("cancel")
s.press("cancel")

s.press("yellow"); a = s.top; ok(a.remote is not None, "phone page is running")
def post(pin):
	def go():
		data = urllib.parse.urlencode({"url": "http://127.0.0.1:%d/manifest.json" % srv.server_port, "pin": pin}).encode()
		try: post.r = urllib.request.urlopen("http://127.0.0.1:%d/" % a.remote.port, data, timeout=5).status
		except urllib.error.HTTPError as e: post.r = e.code
	t = threading.Thread(target=go); t.start(); fe.pump(20); t.join(); return post.r
ok(post("nope") == 403 and installed() == 2, "wrong PIN is refused")
ok(post(a.remote.pin) == 200 and installed() == 3, "add-on arrives from the phone"); shot("4-addons")
s.press("blue"); fe.pump(20); ok(installed() == 3 and a["heading"].text == "Add-ons", "update all")
s.press("cancel"); fe.pump(20)

s.open(ui.Details, {"id": "tt0944947", "type": "series", "name": "?"}); fe.pump(20); d = s.top; shot("5-details")
ok(len(d.seasons) >= 8 and d.seasons[0][0] == 1, "series has its seasons, specials last")
s.press("ok"); fe.pump(20); shot("6-streams"); st = s.top
ok(len(st["list"].list) == 1 and "2 hidden" in st["status"].text, "only video links are listed")
fe.Seek.dur, fe.Seek.pos = 3000, 0; s.press("ok"); p = s.top
ok(fe.Nav.played[-1].path == "http://127.0.0.1/a.mkv#User-Agent=X" and fe.Nav.played[-1].kind == 4097, "stream starts with its headers")
def ticks(n):
	for _ in range(n): p.tick_timer.fire()
ticks(4); fe.pump(20); ok(p.started and len(p.tracks) > 0, "playing, %d subtitles found" % len(p.tracks or []))
s.press("right"); s.press("right"); p.seek_timer.fire(); ok(abs(fe.Seek.pos - 60) < 1, "two presses skip 60 s once")
p.describe_video(); p.stream.hints["videoSize"] = 9000 * 10 ** 6; p.duration = 3000; p.find_size()
ok(p["facts"].text == "3840x2160    23.976 fps    24.0 Mbit/s average", "resolution, fps and bitrate"); ok(not p["corner"].visible, "not on the picture by itself")
s.press("info"); p.hide_timer.fire(); ok(p["corner"].visible and not p["facts"].visible, "the info key keeps them on the picture"); shot("7c-corner"); s.press("info"); ok(not p["corner"].visible, "and removes them"); p.show_bar()
def seek_by(*keys):
	fe.Seek.pos = p.position = 200; p.target = 200; p.target_tick = p.ticks; many = len(fe.Seek.seeks)
	for k in keys: s.press("seekdef:%d" % k)
	p.seek_timer.fire(); return round(fe.Seek.pos - 200), len(fe.Seek.seeks) - many
p.duration = 6000
ok([seek_by(k) for k in (1, 3, 4, 6, 9)] == [(-15, 1), (15, 1), (-60, 1), (60, 1), (300, 1)] and seek_by(7) == (-200, 1), "number keys skip 15 s, 1 min and 5 min both ways")
ok(seek_by(3, 3, 6) == (90, 1), "different number keys add up to one skip"); ok("1/3  15 s" in p["hint"].text and "7/9  5 min" in p["hint"].text, "the bar names the keys")
from Components.config import config
config.seek = type("K", (), {"selfdefined_13": type("V", (), {"value": 20})}); ok(seek_by(3) == (20, 1) and seek_by(6) == (60, 1), "the steps set on the receiver are used"); del config.seek
fe.Seek.pos = p.position = 60; p.target = 60; p.target_tick = p.ticks; shot("7b-player-keys")
settings.options.skip_13.value = "10"; ok(seek_by(1) == (-10, 1) and seek_by(6) == (60, 1), "a step chosen in CocoStremio wins"); settings.options.skip_13.value = ""
fe.Seek.pos = p.position = 60; p.target = 60; p.target_tick = p.ticks

ok(not any("yellow" in w.actions for w in p.values() if isinstance(w, fe.ActionMap)), "yellow is left to the image's audio menu")
s.press("ok"); s.press("unPauseService"); ok(not p.paused, "play button resumes")
ok(p.step == 4, "one check a second without subtitles")
eng = [t for t in p.tracks if t.get("lang") == "eng"]
if eng:
	p.load_track(eng[0]); fe.pump(20); ok(len(p.cues) > 50, "subtitle parsed (%d lines)" % len(p.cues))
	if p.cues: p.target = fe.Seek.pos = p.cues[10][0] + .1; ticks(4); ok(bool(p["subtitle"].text), "subtitle is shown"); p.show_bar(); shot("7-player"); ok(p.step == 1, "four checks a second with subtitles")
p.target = fe.Seek.pos = 900; ticks(4); s.press("cancel"); ok(s.top is st and fe.Nav.current is None and "TV" not in fe.Nav.played, "stop returns to the list, the TV stays off")
s.press("ok"); s.top.close(True); p = s.top; many = len(fe.Seek.seeks); full, fe.Seek.dur = fe.Seek.dur, 0; fe.Seek.pos = 1; ticks(3); early = len(fe.Seek.seeks) - many
fe.Seek.dur = full; ticks(3); ok(p.started and early == 0 and len(fe.Seek.seeks) - many == 1 and abs(fe.Seek.pos - 900) < 2, "resumes once when the player tells the length late"); 
fe.Seek.pos = 5; ticks(5); ok(len(fe.Seek.seeks) - many == 2 and abs(fe.Seek.pos - 900) < 2, "tries again when the player ignored it"); ticks(25); ok(len(fe.Seek.seeks) - many == 2 and not p.resuming, "and then leaves it alone")
s.press("cancel")
s.press("ok"); ok(isinstance(s.top, fe.MessageBox), "offers to resume"); s.top.close(True); p = s.top; fe.Seek.pos = 0; ticks(3)
ok(abs(fe.Seek.pos - 900) < 1, "resumes at 15:00")
p.target = 2980; fe.Seek.pos = 2999; ticks(1); p.eventmap[fe.Events.evEOF]()
ok(isinstance(s.top, fe.MessageBox) and d.lines.getSelectionIndex() == 1, "finished episode offers the next one")
s.top.close(True); fe.pump(20); ok(isinstance(s.top, player.CocoStremioPlayer) and "1x02" in s.top.name, "next episode starts with the matching stream")
s.press("cancel"); s.press("cancel"); ok(s.top is d, "back to the series")
s.press("cancel"); home.refresh_local(); ok(home.shelves[0].title == "Continue watching", "continue watching row"); home.row = 0; home.draw(); fe.pump(20); shot("8-home-later")
s.open(ui.Details, {"id": "tt0944947", "type": "series", "name": "?"}); fe.pump(20); s.press("ok"); fe.pump(20); fe.Seek.pos, fe.Seek.dur = 0, 0; s.press("ok"); s.top.close(False) if isinstance(s.top, fe.MessageBox) else None
p = s.top; p.eventmap[fe.Events.evUser + 12](); ok(s.top is p, "a player warning does not stop playback"); fe.Seek.pos = 4; ticks(2); p.eventmap[fe.Events.evEOF]()
ok(isinstance(s.top, fe.MessageBox) and "missing plugin" in s.top.text, "an early end explains itself"); s.top.close()
fe.Seek.pos, fe.Seek.dur = 0, 3000; s.press("ok"); p = s.top; fe.Seek.pos = 4; ticks(2); fe.Seek.pos = 2960; ticks(2); fe.Seek.pos = 3000; ticks(40); p.eventmap[fe.Events.evEOF]()
state = settings.store.progress(p.meta, p.video_id); print("   state of", p.video_id, state)
ok(isinstance(s.top, fe.MessageBox) and "ended early, at 0:00:04" in s.top.text and not state.get("done"), "a lost connection is not taken for the end of the film"); s.top.close(); s.press("cancel"); s.press("cancel")
import time; t = time.time(); quick = s.open(ui.Home); ok(all(x.metas for x in quick.shelves[:3]) and any(x.catalog for x in quick.shelves[:3]), "reopening shows the rows at once (%.0f ms)" % ((time.time() - t) * 1000)); s.press("cancel"); home.build(); fe.pump(20)
get = lambda u: urllib.request.urlopen("http://127.0.0.1:%d%s" % (home.web.port, u), timeout=5).read().decode()
r = get("/debug.txt"); print(r[-700:]); ok("NOT requested by CocoStremio" in r and "CocoStremio seeks to 0:01:00 (key)" in r and "(resume)" in r, "seeks and unrequested jumps are logged"); ok("player error" in r and "SECRETKEY" not in r and "ended early" not in get("/debug"), "debug page works and hides keys")
try: get("/"); closed = False
except urllib.error.HTTPError as e: closed = e.code == 403
ok(closed, "adding is refused while the add-on screen is closed")
live = [x for x in home.shelves if "Live TV" in x.title]; home.row = home.shelves.index(live[0]); home.draw(); fe.pump(20)
s.press("ok"); fe.pump(20); s.press("ok"); fe.pump(20); fe.Seek.pos, fe.Seek.dur = 0, 0; s.press("ok"); p = s.top; fe.Seek.pos = 50; ticks(2); fe.Seek.pos = 90; ticks(2)
s.press("cancel"); s.press("cancel"); s.press("cancel"); ok(not any("live1" in k for k in settings.store.library), "live channel plays and leaves no resume point")
from fake_nuvio import Nuvio
from CocoStremio import nuvio
n = Nuvio(); nuvio.BASE = n.base; n.addons = [{"url": [a.url for a in settings.store.addons if a.manifest["id"].endswith("cinemeta")][0], "enabled": True}, {"url": "http://127.0.0.1:%d/n" % srv.server_port, "enabled": True, "name": "N"}, {"url": "http://127.0.0.1:9/x", "enabled": True, "name": "Gone"}]
top = [c for c in home.shelves if c.catalog and c.catalog.addon.manifest["id"].endswith("cinemeta")][0].catalog; cid = top.addon.manifest["id"]
poster = home.selected() and core.load_meta(settings.store.addons, "movie", "tt1254207")["poster"]
n.items = [{"is_collection": True, "collection_id": "c", "order": 0, "enabled": True}, {"addon_id": cid, "type": "series", "catalog_id": "top", "order": 1, "enabled": True, "custom_title": "Sorozatok"}, {"addon_id": cid, "type": "movie", "catalog_id": "top", "order": 2, "enabled": False}]
n.collections = [{"id": "c", "title": "Genres", "folders": [{"title": g, "coverImageUrl": "https://raw.githubusercontent.com/ImKaptain/nuvio-art/main/art/genres/%s/%s-cover.png" % (g.lower(), g.lower()), "catalogSources": [{"addonId": cid, "type": t, "catalogId": "top", "genre": g} for t in ("movie", "series")]} for g in ("Drama", "Comedy", "Action", "Adventure", "Animation", "Anime", "Crime")]}]
group("nuvio"); shot("12-signin"); si = s.top; ok(isinstance(si, ui.SignIn) and os.path.exists(si.picture), "sign-in screen shows a QR code"); link = "http://127.0.0.1:%d/nuvio/%s" % (home.web.port, home.web.code); s.press("green"); ok(not os.path.exists(si.picture) and isinstance(s.top, fe.VirtualKeyBoard), "the remote can be used instead"); s.top.close("me@x"); s.top.close("wrong"); fe.pump(20)
ok("did not accept" in s.top.text, "a wrong password is explained"); s.top.close(); ok(isinstance(s.top, ui.Settings), "and leads back to the settings"); s.press("cancel")
home.type_sign_in(); s.top.close("me@x"); s.top.close("right"); fe.pump(20); s.top.close(None); ok(not settings.account.signed_in and "No profile" in s.top.text, "no profile means not signed in"); s.top.close()
def web(url, token=None):
	got = []
	def go():
		try:
			with urllib.request.urlopen(url, token and urllib.parse.urlencode({"token": token}).encode(), timeout=8) as x: got.append((x.status, x.read().decode()))
		except urllib.error.HTTPError as e: got.append((e.code, e.read().decode()))
	t = threading.Thread(target=go); t.start(); fe.pump(3); t.join(); return got[0]
ok(web(link)[0] == 403, "an old code is refused"); home.sign_in(); link = "http://127.0.0.1:%d/nuvio/%s" % (home.web.port, home.web.code)
ok(web(link)[0] == 200 and web(link + "x")[0] == 403, "phone page opens with the right code only"); ok(web(link, "bad")[0] == 400 and isinstance(s.top, ui.SignIn), "a bad sign-in is refused"); ok(web(link, "R%d" % n.turn) == (200, "Done. Continue on the TV.") and web(link)[0] == 403, "signing in on the phone works once"); fe.pump(5); ok([x[0] for x in s.top.list] == ["Main", "Kids"], "profiles without a PIN are offered"); s.top.close(s.top.list[0]); fe.pump(20)
ok("connected" in s.top.text and "Gone" in s.top.text, "sync reports the result"); s.top.close(); fe.pump(20)
names = [x.title for x in home.shelves if not x.local]; print("   rows:", names[:6]); ok(names[:2] == ["Genres", "Sorozatok"] and not any(x.catalog is top for x in home.shelves if top.type == "movie"), "home page follows Nuvio")
home.row = [x.title for x in home.shelves].index("Genres"); home.draw(); fe.pump(20); shot("10-nuvio-home"); g = home.shelf(); cache = images._cache_folder(); sizes = [os.path.getsize(os.path.join(cache, f)) for f in os.listdir(cache) if "-" in f]; print("   small covers (KB):", [n // 1024 for n in sizes]); ok(len(sizes) >= 5 and max(sizes) < 60000 and not any(images._path(core.image_url(m["poster"], 341)) == os.path.join(cache, f) for f in os.listdir(cache) for m in g.metas[:5]), "large covers are replaced by small ones")
broken = os.path.join(cache, "broken"); data = urllib.request.urlopen(n.collections[0]["folders"][0]["coverImageUrl"]).read(); open(broken, "wb").write(data[:40] + b"\xff\xc4\x00\x05junk" + data[60:]); good = os.path.join(cache, "good"); open(good, "wb").write(data)
ok(not images._shrink(broken, broken + "-s", 341, 192) and images._shrink(good, good + "-s", 341, 192), "a broken cover only ends the helper, the next one works"); [os.remove(f) for f in (broken, good, good + "-s")]
ok(g.wide and home["a_p0"].size == (round(341 * fe.WIDTH / 1920), round(192 * fe.WIDTH / 1920)) and home["a_p0"].visible and not home["a_p5"].visible, "folders are landscape cards"); s.press("green"); fe.pump(9); shot("14-folders"); ok(s.top.columns == 5, "see all shows folders in landscape"); s.press("cancel"); home.change_row(1); fe.pump(9); ok(home["a_p0"].size == (round(180 * fe.WIDTH / 1920), round(270 * fe.WIDTH / 1920)) and home["a_p8"].visible, "titles stay portrait cards"); shot("15-after"); home.change_row(-1); fe.pump(9); home.refresh_local(); ok("Genres" in [x.title for x in home.shelves], "collections stay after a refresh")
s.press("blue"); s.press("ok"); fe.pump(20); shot("11-folder"); ok(isinstance(s.top, ui.Folder) and len(s.top.shelves) == 2 and all(x.metas for x in s.top.shelves), "a folder opens with its catalogs"); s.press("menu"); s.press("yellow"); ok(isinstance(s.top, ui.Folder), "folder ignores the other buttons")
s.press("green"); fe.pump(20); ok(s.top.genre == "Drama" and s.top.metas, "see all keeps the genre"); s.press("cancel"); s.press("ok"); fe.pump(20); ok(isinstance(s.top, ui.Details), "a title opens from a folder"); s.press("cancel"); s.press("cancel"); ok(s.top is home, "back to the home page")
s.press("yellow"); fe.pump(5); shot("13-managed"); s.top["list"].moveToIndex([a.source for a in settings.store.addons].index("nuvio")); s.press("red"); ok("come from Nuvio" in s.top.text and all(a.source or a.builtin for a in settings.store.addons), "Nuvio add-ons are managed there"); s.top.close(); s.press("cancel")
ok("R%d" % n.turn not in __import__("CocoStremio.debug").debug.report() and "right" not in str(settings.account.data), "tokens and password are not logged or stored in clear")
home.sign_out(); fe.pump(20); s.top.close(); ok(installed() == 3 and not any(a.source for a in settings.store.addons) and "Genres" not in [x.title for x in home.shelves] and any("logout" in c[0] for c in n.calls), "signing out removes it all"); fe.pump(20)
s.press("menu"); shot("9-settings"); s.press("cancel"); group("skip"); shot("9-skip"); ok(len(s.top.order) == 5 and s.top["name0"].text == "Skip with 1 and 3", "the skip times are in the settings")
fe.module("Plugins"); fe.module("Plugins.Plugin", PluginDescriptor=type("PluginDescriptor", (), {"WHERE_PLUGINMENU": 1, "WHERE_EXTENSIONSMENU": 2, "WHERE_MENU": 3, "__init__": lambda self, **k: self.__dict__.update(k)}))
from CocoStremio import plugin
entry = [d for d in plugin.Plugins() if d.where == 3][0].fnc
ok(entry("mainmenu")[0][:2] == ("CocoStremio", plugin.main) and entry("setup") == [], "in the main menu only"); s.press("cancel"); s.press("cancel"); group("mainmenu"); ok(s.top.entries["mainmenu"].option is settings.options.mainmenu, "main menu setting is listed")
settings.options.mainmenu.value = False; ok(entry("mainmenu") == [], "the setting removes it at once"); settings.options.mainmenu.value = True

from CocoStremio import components
here, calls = {"ca-certificates", "libjpeg62"}, []
for part in components.PARTS: part.present = lambda p=part: p.package in here
def fake_opkg(*a):
	calls.append(a)
	if a[0] == "install" and a[1] == "libwebp": return "Collected errors: unknown package libwebp"
	if a[0] == "install": here.add(a[1])
	return ""
components.opkg = fake_opkg
s.press("cancel"); s.press("menu"); st = s.top; ok(st.entries["components"].state == "3 not installed", "settings point to missing components")
st.at = st.order.index("components"); s.press("ok"); c = s.top; shot("16-components"); ok(isinstance(c, ui.Components) and len(c.lacking) == 3 and c["key_green"].visible, "components screen lists what is missing")
s.press("green"); s.top.close(False); ok(not calls, "nothing is installed without a yes")
s.press("green"); ok("exteplayer3" in s.top.text, "the packages are named first"); s.top.close(True); ok(c.busy, "installing"); s.press("cancel"); ok(s.top is c, "it cannot be left half way"); fe.pump(5)
ok(calls == [("update",), ("install", "enigma2-plugin-systemplugins-serviceapp"), ("install", "exteplayer3"), ("install", "libwebp")] and "Restart" in s.top.text, "installs one by one, then offers a restart"); s.top.close(False)
shot("17-components-after"); ok("libwebp" in c["status"].text and "unknown package" in c["status"].text and len(c.lacking) == 1, "a failure is explained"); here.add("libwebp"); c.draw(); ok(not c["key_green"].visible, "nothing left to install"); s.press("ok"); ok(s.top is c, "ok does nothing then"); s.press("cancel"); ok(s.top is st, "back in the settings")
ok(st.entries["components"].state == "All installed", "which show the new state"); s.press("cancel"); s.press("cancel"); ok(not s.stack and images._decoded and images._idle.active, "closes cleanly and keeps the pictures")
asks, loads, load, decode = [], [], core.Addon.request, fe.ePicLoad.startDecode; core.Addon.request = lambda a, *x: asks.append(x) or load(a, *x); fe.ePicLoad.startDecode = lambda p, path: loads.append(path) or decode(p, path)
s.open(ui.Home); home = s.top; ok(not images._idle.active and not any("Loading" in home["row_" + x.name].text for x in home.strips) and home["a_p0"].visible and home["b_p0"].visible, "opening again shows rows and posters at once"); fe.pump(20); near = [x for x in asks if x[0] == "catalog"]; ok(not near and len(loads) <= 9, "and loads none of them again: %d lists, %d pictures" % (len(near), len(loads)))
key = next(iter(core._pages)); was = {k: v for k, v in core._pages.items()}; core._pages.update({k: (v[0] - core.PAGE_AGE - 9, v[1]) for k, v in was.items()}); s.press("cancel"); s.open(ui.Home); home = s.top; ok(home["b_p0"].visible, "old lists are shown at once too"); fe.pump(20); ok([x for x in asks if x[0] == "catalog"], "and renewed behind them"); core.Addon.request, fe.ePicLoad.startDecode = load, decode
s.press("cancel"); core._pages.clear(); whole = core.Catalog.load; core.Catalog.load = lambda c, skip=0, genre=None, search=None: whole(c, 0, genre, search)[skip:skip + 5] if not search else whole(c, skip, genre, search)
s.open(ui.Home); home = s.top; fe.pump(20); full = [(x.title, len(x.metas), x.columns) for x in home.shelves[:3] if x.catalog]; ok(full and all(have >= room for _t, have, room in full), "rows are filled from small pages: %s" % full); home.row = next(i for i, x in enumerate(home.shelves) if x.catalog and "skip" in x.catalog.extras); home.draw(); s.press("green"); fe.pump(20); ok(isinstance(s.top, ui.Grid) and len(s.top.metas) >= 27, "so is the page with all titles: %d" % len(s.top.metas)); s.press("cancel"); core.Catalog.load = whole; core._pages.clear()
s.press("cancel"); s.open(ui.Home); home = s.top; fe.pump(20)
home.row = next(i for i, x in enumerate(home.shelves) if x.catalog); home.draw(); fe.pump(20); r = home.strips[0]; ok(home["a_right"].visible and home["a_right_fade"].visible and not home["a_left"].visible and r.beyond["right"] is home.shelf().metas[home.shelf().columns], "a slice of the next poster is at the edge"); shot("50-edge-right")
[s.press("right") for _ in range(home.shelf().columns + 2)]; fe.pump(20); ok(home["a_left"].visible and r.beyond["left"] is home.shelf().metas[home.shelf().first - 1], "after scrolling also at the left"); shot("51-edge-both"); x = home.shelf(); x.complete = True; [s.press("right") for _ in range(len(x.metas))]; fe.pump(5); ok(not home["a_right"].visible and not home["a_right_fade"].visible and home["a_left"].visible, "at the end of the row there is none"); [s.press("left") for _ in range(len(x.metas))]
import time as clock
settings.options.glide.value = True; clock.sleep(.3); g = home.cursor_glide; old = home["cursor"].pos; s.press("right"); ok(home.shelf().index == 1 and home["cursor"].pos == old and g.timer.active, "the selection changes at once, the frame follows"); clock.sleep(.03); g.timer.fire(); part = home["cursor"].pos; clock.sleep(.12); g.timer.fire(); ok(old[0] < part[0] < home["cursor"].pos[0] == g.goal[0] and not g.timer.active, "in steps: %s" % [old[0], part[0], home["cursor"].pos[0]])
s.press("right"); s.press("right"); ok(home["cursor"].pos == g.goal and not g.timer.active and home.shelf().index == 3, "a held key makes it jump"); settings.options.glide.value = False; [s.press("left") for _ in range(3)]
room, images.MAX_DECODED = images.MAX_DECODED, 61 * images.MB; images._decoded.clear(); s.press("cancel"); s.open(ui.Home); home = s.top; fe.pump(20); blanks, late = [], []; decode = fe.ePicLoad.startDecode
def missing(): return [m["name"] for r in home.strips for i, m in enumerate(r.shown) if isinstance(m, dict) and m.get("poster") and (images.core.image_url(m["poster"], home.size.pixels(r.wide)[0]),) + home.size.pixels(r.wide) not in images._decoded]
for key in ["down"] * 3 + ["up", "down"]: before = missing(); s.press(key); late.append(len(missing()) - len(before)); fe.pump(20)
ok(len(home.shelves) > 3 and max(late) <= 1, "the rows below are ready before they are seen: %s" % late); [s.press("right") for _ in range(home.shelf().columns)]; ok(len(missing()) <= 2, "and so are the titles at the right: %s" % missing()); fe.pump(20); ok(not home.images.coming and not home.images.waiting, "nothing is left over: %d" % len(home.images.coming)); images.MAX_DECODED = room
s.press("cancel"); images._idle.fire(); ok(not images._decoded, "the memory is given back later"); ok(fe.Nav.current == "TV", "the channel comes back at the end")
from CocoStremio import lang
plugin.main(s); fe.pump(20); home = s.top; 
film = [m for r in home.strips if not r.wide for m in r.shown if isinstance(m, dict) and m.get("type") == "movie" and not settings.store.watched(m)][-1]
settings.store.set_progress(film, film["id"], 99, 100); home.refresh_local(); fe.pump(3)
ok(any(home[r.name + "_w%d" % i].visible and settings.store.watched(m) for r in home.strips for i, m in enumerate(r.shown) if isinstance(m, dict)) and all(r.badged[i] == settings.store.watched(m) for r in home.strips for i, m in enumerate(r.shown) if isinstance(m, dict) and not r.wide), "watched posters have a badge, others not"); shot("18-watched")
group("language"); s.press("ok"); ok(isinstance(s.top, fe.ChoiceBox) and s.top.list[2] == ("Magyar", "hu"), "ok lists the values"); s.top.close(s.top.list[2]); s.press("cancel"); fe.pump(20)
ok(s.top is not home and isinstance(s.top, ui.Home) and s.top["menu_red"].text == "Keresés" and lang.current == "hu", "another language is used at once"); shot("19-home-hu")
ok(dict(settings.options.skip_13.choices)[""] == "Enigma2 szerint" and settings.spoken(300) == "5 perc", "the choices are translated too")
s.press("menu"); shot("20-settings-hu"); s.press("cancel"); s.press("ok"); fe.pump(20); shot("21-details-hu"); ok("1. évad" in s.top["season"].text and s.top["key_green"].text == "Lejátszás", "details in Hungarian"); s.press("cancel")
from CocoStremio import remoteadd
ok("Jelszó" in remoteadd._page(remoteadd.SIGN_IN_PAGE) and "{{" not in remoteadd._page(remoteadd.SIGN_IN_PAGE) + remoteadd._page(remoteadd.PAGE), "phone pages in Hungarian")
group("language"); s.press("left"); s.press("cancel"); fe.pump(10); ok(s.top["menu_red"].text == "Search", "and back to English"); s.press("cancel"); ok(not s.stack, "closed")
fe.Nav.current = fe.Nav.Channel("/media/film.ts"); before = len(fe.Nav.played); s.open(ui.Home); fe.pump(5); ok(fe.Nav.current == "/media/film.ts" and fe.Service.paused, "a recording only pauses"); s.press("cancel"); ok(not fe.Service.paused and len(fe.Nav.played) == before, "and continues where it was")
from fake_simkl import Simkl
from CocoStremio import simkl
s.open(ui.Home); fe.pump(20); home = s.top; s.press("menu"); shot("22-settings-tracking"); s.press("cancel"); group("simkl"); ok("no app ID" in s.top.text, "without an app ID Simkl explains itself"); s.top.close(); s.press("cancel")
m = Simkl(); simkl.BASE, simkl.CLIENT_ID = m.base, "test"
group("simkl"); fe.pump(5); c = s.top; ok(isinstance(c, ui.SimklSignIn) and c["code"].text == "BDWP-HQPK" and c["qr"].visible, "the Simkl screen shows a code and a QR code"); shot("23-simkl")
c.ask(); fe.pump(5); ok(s.top is c, "it waits for the approval"); c.ask(); fe.pump(10); ok("Simkl is connected" in s.top.text and not os.path.exists(c.picture), "and reports the connection"); s.top.close(); ok(s.top.entries["simkl"].state == "Connected", "the settings show it"); s.press("cancel")
show = {"id": "tt0944947", "type": "series", "name": "Game of Thrones"}; m.all = "2026-02-02T00:00:00Z"
stamp = __import__("time").strftime("%Y-%m-%dT%H:%M:%SZ", __import__("time").gmtime(__import__("time").time() + 5)); settings.store.library.pop("series|tt0944947", None)
m.items = {"shows": [{"status": "watching", "show": {"ids": {"imdb": "tt0944947"}}, "seasons": [{"number": 1, "episodes": [{"number": 1, "watched_at": stamp}]}]}]}
m.playback = [{"id": 1, "progress": 40, "paused_at": stamp, "show": {"ids": {"imdb": "tt0944947"}}, "episode": {"season": 1, "number": 2}}]
home.track("simkl"); fe.pump(20); s.top.close(); fe.pump(5); ok(home.shelves[0].title == "Continue watching" and home.shelves[0].metas[0]["id"] == "tt0944947", "what was started elsewhere is under Continue watching")
s.open(ui.Details, show); fe.pump(20); d = s.top; shot("24-details-tracked"); rows = [x[2] for x in d.lines.list[:2]]; print("   ", rows); ok(rows[0] == "Watched" and "40%" in rows[1] and d.lines.getSelectionIndex() == 1, "episodes show what happened elsewhere")
s.press("ok"); fe.pump(20); fe.Seek.pos, fe.Seek.dur = 0, 3000; s.press("ok"); ok("40%" in s.top.text, "offers to continue at a percentage"); s.top.close(True); p = s.top; fe.Seek.pos = 1; ticks(3); ok(abs(fe.Seek.pos - 1200) < 2, "and finds the place when the length is known")
ticks(20); s.press("cancel"); fe.pump(20); w = m.writes()[-1]; print("   ", w); ok(w[0] == "/scrobble/pause" and 39 <= w[1]["progress"] <= 42, "stopping tells Simkl the position"); s.press("cancel"); s.press("cancel")
home.open_simkl(); s.top.close(s.top.list[1]); fe.pump(10); ok("Signed out" in s.top.text and not settings.simkl_account.ready and any("revoke" in x[1] for x in m.calls), "signing out of Simkl"); s.top.close(); s.press("cancel")
report = __import__("CocoStremio.debug").debug.report(); ok("DEVICE" not in report and "BDWP" not in report and "AT1" not in report, "no Simkl code or token is logged")
print("failures:", ok.bad); sys.exit(bool(ok.bad))
